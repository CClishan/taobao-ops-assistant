import asyncio
import contextlib
import io
import json
import os
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from tb import mcp_install, mcp_server
from tb.core import guides, modules, runlog


class McpAndGuidesTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ, TB_STATE_ROOT=str(self.root / 'state'), TB_MACHINE_ROOT=str(self.root / 'machine'))
        env.start()
        self.addCleanup(env.stop)

    def test_modules_and_mcp_build(self):
        with patch.object(modules, 'CHOICE_FILE', self.root / 'modules.json'):
            self.assertEqual(modules.enabled(), ['sycm', 'alimama', 'dmp'])
            self.assertEqual(modules.disabled(), [])
            service = mcp_server.build()
            self.assertEqual(service.name, 'shopdata')
            self.assertIn('只读', service.instructions)
            self.assertIn('sycm item-report', service.instructions)
            found = {tool.name: tool.description for tool in asyncio.run(service.list_tools())}
        self.assertEqual(set(found), {'doctor', 'commands', 'run', 'account', 'modules', 'log', 'guide'})
        self.assertIn('生意参谋', found['run'])

    def test_topics_and_company_overrides(self):
        expected = {'常见问题', '日体检', '周复盘', '测款专项', '退货归因', '广告 ROI', '客服质检',
                    '单品诊断报告：AI 分析指南', '万相台运营日检', '万相台浪费排查', '达摩盘 × 万相台联合复盘'}
        self.assertTrue(expected.issubset(guides.topics()), expected.difference(guides.topics()))
        self.assertIn('## 通用规则', guides.show('周复盘'))
        self.assertIn('生成步骤', guides.show('单品诊断报告'))
        folder = guides.company_folder(create=True)
        self.assertEqual(folder, self.root / 'machine' / '分析要求')
        self.assertTrue((folder / guides.NOTE_FILE).is_file())
        (folder / '周报.md').write_text('# 周报\n对照退款后的成交。\n', encoding='utf-8')
        (folder / '日检.md').write_text('# 万相台运营日检\n仅看店铺指定计划。\n', encoding='utf-8')
        (folder / '店铺日检.md').write_text('# 日体检\n对照店铺昨日目标。\n', encoding='utf-8')
        self.assertIn('周报', guides.topics())
        self.assertIn('退款', guides.show('周报'))
        self.assertIn('指定计划', guides.show('万相台运营日检'))
        self.assertIn('万相台运营日检（通用版）', guides.topics())
        self.assertIn('昨日目标', guides.show('日体检'))
        self.assertIn('日体检（通用版）', guides.topics())

    def test_mcp_config_detection_covers_all_four_clients(self):
        with patch.object(mcp_install, 'codex_path', return_value=self.root / 'codex.toml'):
            self.assertFalse(mcp_install.configured('codex', self.root))
            mcp_install.codex_install(self.root, 'shopdata', self.root / 'tb.sh')
            self.assertTrue(mcp_install.configured('codex', self.root))
        for client in ('cursor', 'claude-desktop'):
            path = mcp_install.json_paths(client, self.root)[0]
            with patch.object(mcp_install, 'json_paths', return_value=[self.root / path.name]):
                self.assertFalse(mcp_install.configured(client, self.root))
                mcp_install.json_install(self.root / path.name, 'shopdata', 'python', ['-m', 'tb', 'mcp'])
                self.assertTrue(mcp_install.configured(client, self.root))
        (self.root / '.claude.json').write_text('{"mcpServers":{"shopdata":{"args":[]}}}', encoding='utf-8')
        self.assertTrue(mcp_install.configured('claude-code', self.root))

    def test_web_log_archive_removes_historical_credentials(self):
        row = {'run': '0123abcd', 't': datetime.now().isoformat(timespec='seconds')}
        fixture = 'fixture-session-value'
        history = [{**row, 'kind': 'start', 'argv': ['sycm', 'item-report', '--search', fixture]},
                   {**row, 'kind': 'req', 'params': {'csrfId': fixture}, 'status': 200},
                   {**row, 'kind': 'shop', 'login': fixture},
                   {**row, 'kind': 'end', 'code': 0, 'requests': 1}]
        runlog.folder().mkdir(parents=True)
        (runlog.folder() / f'{datetime.now():%Y-%m-%d}.jsonl').write_text(
            '\n'.join(json.dumps(item) for item in history), encoding='utf-8')
        with patch.dict(os.environ, {runlog.WEB_LOG_ENV: '1'}), \
                patch.object(runlog, '_plugin_journal', return_value=({'journal': [{'status': 200, 'cookie': fixture, 'error': fixture}]}, '')), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(runlog.cmd_export(SimpleNamespace(out=str(self.root), days=7)), 0)
        archive, = self.root.glob('*.zip')
        with zipfile.ZipFile(archive) as zf:
            saved = '\n'.join(zf.read(name).decode('utf-8') for name in zf.namelist())
        self.assertIn('item-report', saved)
        self.assertNotIn(fixture, saved)
        self.assertNotIn('csrfId', saved)
