import contextlib
import io
import json
import os
import re
import subprocess
import unittest
import zipfile
from datetime import date, datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import quote

from tb.core import extension, guides, runlog
from tb.core.export import write_json, write_tables
from tb.platforms.alimama import cli as alimama_cli, operations as ops
from tb.platforms.dmp import cli as dmp_cli, recipes
from tb.platforms.sycm import cli as sycm_cli
from tb.web import server as web

SESSION = 'fixture-private-session'
CURL = ("curl 'https://dmp.taobao.com/api_2/analysis/insight/feature?startDate=2026-12-01' "
        f"-H 'Cookie: cookie2={SESSION}' --data-raw '{{\"filter\":{{\"date\":\"2026-12-01\"}}}}'")


class WebServerTest(unittest.TestCase):
    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.home = self.root / 'home'
        self.home.mkdir()
        self.reports = self.root / 'state' / 'reports'
        self.start_patch(patch.dict(os.environ, TB_STATE_ROOT=str(self.reports.parent), TB_MACHINE_ROOT=str(self.root / 'machine')))
        self.start_patch(patch.object(Path, 'home', return_value=self.home))
        self.start_patch(patch.object(web.mcp_install, 'codex_path', return_value=self.home / '.codex' / 'config.toml'))
        self.start_patch(patch.object(web.modules, 'CHOICE_FILE', self.root / 'modules.json'))
        self.real_run = web._run
        self.mock_run = self.start_patch(patch.object(web, '_run', side_effect=self.fake_run))
        self.dmp_data = {'data': {'list': [{'城市': '<上海>', '指标': {'访客': i}} for i in range(23)]}}
        self.sycm_home = {'data': {
            '2026-11-28': {'payAmt': {'value': 108}, 'netPaymentAmount': 102, 'uv': 40, 'rfdSucAmt': 6},
            '2026-11-29': {'payAmt': {'value': 140}, 'netPaymentAmount': '132', 'uv': {'value': 50}, 'payRate': 0.10},
        }}
        self.sycm_alarm = {'statistics': {'data': {'qualityIssueItemCnt': 0, 'stockoutItemCnt': 2, 'highPriceItemCnt': 1}},
                           'stockout': {'data': [{'itemId': '123'}]}}
        self.sycm_alarm_code = 0
        self.sycm_item_errors = [{'part': '流量来源', 'message': '该报表权限不足'}]
        self.server = web.WebServer()
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02})
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())

    def request(self, method, path, data=None, *, token=True, headers=None):
        headers = dict(headers or {})
        if data is not None:
            headers['Content-Type'] = 'application/json'
            data = json.dumps(data, ensure_ascii=False).encode('utf-8')
        if method != 'GET' and token is not False:
            headers['X-Local-Token'] = self.server.token if token is True else token
        with contextlib.closing(HTTPConnection('127.0.0.1', self.server.server_port, timeout=20)) as client:
            client.request(method, path, data, headers)
            response = client.getresponse()
            return response.status, dict(response.getheaders()), response.read()

    def payload(self, method, path, data=None):
        status, _, body = self.request(method, path, data)
        self.assertEqual(status, 200, body.decode('utf-8'))
        return json.loads(body)

    def fake_run(self, *args, **kwargs):
        ok = subprocess.CompletedProcess(args, 0, '', '')
        if args == ('mcp', '--check'):
            return ok
        if args == ('sycm', 'doctor'):
            return subprocess.CompletedProcess(args, 0, '✓ 读到 18 个 taobao 域 cookie\n✓ _tb_token_ = <present>\n'
                                               f'✓ sale-shop-list probe = ok (count=10)\nCookie: {SESSION}', '')
        if args == ('alimama', 'doctor'):
            return subprocess.CompletedProcess(args, 0, f'✓ 通过浏览器插件取数\n✓ checkAccess 通过\nCookie: {SESSION}', '')
        if args == ('dmp', 'doctor'):
            return subprocess.CompletedProcess(args, 2, '取数方式：Chrome Cookie 直连', f'未登录 Cookie: {SESSION}')
        if args[:2] == ('log', 'export'):
            with zipfile.ZipFile(Path(args[3]) / '店铺数据工具-日志.zip', 'w') as zf:
                zf.writestr('环境.json', '{}')
            return ok
        if args[0] == 'sycm':
            options = sycm_cli.build_parser().parse_args(args[1:])
            path = Path(options.out)
            if args[1] == 'home-table':
                self.assertTrue(options.raw)
                data = self.sycm_home
            elif args[1] == 'problem-alarm':
                self.assertTrue(options.raw)
                if self.sycm_alarm_code:
                    return subprocess.CompletedProcess(args, self.sycm_alarm_code, '', f'未登录 Cookie: {SESSION}')
                data = self.sycm_alarm
            else:
                self.assertEqual(args[1], 'item-report')
                self.assertIsNone(options.analysis)
                self.assertIsNone(options.compete)
                self.assertEqual(kwargs['cwd'], path)
                self.assertGreater(kwargs['timeout'], web.TIMEOUT)
                item_id = options.item_id or '98123'
                data = {'meta': {'item_id': item_id, 'end': options.end, 'days': options.days}, 'errors': self.sycm_item_errors}
                path /= f'item-{item_id}-{options.end}-{options.days}d.data.json'
            with contextlib.redirect_stderr(io.StringIO()):
                write_json(path, data)
            return ok
        if args[0] == 'dmp':
            options = dmp_cli.build_parser().parse_args(args[1:])
            if args[1] == 'from-curl':
                _, _, headers, _ = dmp_cli.parse_curl(kwargs['text'])
                self.assertNotIn('cookie', headers)
                rows = None
            else:
                self.assertEqual(args[1:3], ('recipe', 'run'))
                recipe = recipes.get_recipe(options.name)
                path, body = recipes.apply_params(recipe['path'], recipe['body'], options.param)
                self.assertTrue(path.endswith('?startDate=2026-12-02'))
                self.assertEqual(body['filter']['date'], '2026-12-02')
                rows = recipe['rows']
            with contextlib.redirect_stderr(io.StringIO()):
                dmp_cli._output(self.dmp_data, options, rows)
            return ok
        self.assertEqual(args[0], 'alimama')
        options = alimama_cli.build_parser().parse_args(args[1:])
        if args[1] == 'report-html':
            self.assertTrue(options.input)
            return self.real_run(*args, **kwargs)
        period = ops.period(options, 1)
        data = {'kind': args[1], 'period': period, 'warnings': []}
        if args[1] == 'daily-brief':
            data.update(kpis={'charge': 100, 'roi': 2.5}, top_campaigns=[{'campaignId': 98765, 'name': '不外发的计划'}])
        elif args[1] == 'waste-check':
            data.update({key: [] for key in ops.CATEGORY_LABELS})
            data.update(coverage={key: True for key in ops.CATEGORY_LABELS}, actions=[])
            if options.xlsx:
                write_tables([{'类型': '低投产', '花费': 80}], options)
        else:
            self.assertEqual(args[1], 'item-check')
            data.update(itemId=options.item, units=[], metrics={'charge': 42})
        with contextlib.redirect_stderr(io.StringIO()):
            write_json(options.out, data)
        return ok

    def test_index_injects_per_start_token_and_has_no_external_resources(self):
        status, headers, data = self.request('GET', '/')
        self.assertEqual(status, 200)
        html = data.decode('utf-8')
        self.assertIn(f'window.__LOCAL_TOKEN__ = "{self.server.token}"', html)
        self.assertNotIn('__LOCAL_TOKEN_VALUE__', html)
        self.assertRegex(self.server.token, r'^[A-Za-z0-9_-]{32}$')
        self.assertIn("default-src 'none'", headers['Content-Security-Policy'])
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertIsNone(re.search(r'<(?:script|link|img)\b[^>]*(?:src|href)=[\'"](?:https?:)?//|@import', html, re.I))
        self.assertEqual(self.server.server_address[0], '127.0.0.1')
        with web.WebServer() as other:
            self.assertNotEqual(other.token, self.server.token)

    def test_host_and_csrf_before_dispatch(self):
        for host in ('evil.example.com', '127.0.0.1:1', 'localhost:1'):
            self.assertEqual(self.request('GET', '/api/status', headers={'Host': host})[0], 403)
        for host in ('127.0.0.1', 'localhost', f'localhost:{self.server.server_port}'):
            self.assertEqual(self.request('GET', '/api/prompts', headers={'Host': host})[0], 200)
        for method in ('POST', 'PUT', 'DELETE'):
            for token in (False, 'wrong-token', '不符'.encode('utf-8').decode('latin-1')):
                with self.subTest(method=method, token=token):
                    self.assertEqual(self.request(method, '/api/doctor', {'platform': 'all'}, token=token)[0], 403)
        for path in ('/api/sycm/overview', '/api/sycm/item-report'):
            self.assertEqual(self.request('POST', path, {}, token=False)[0], 403)
        self.mock_run.assert_not_called()

    def test_status_and_prompts_hide_private_settings(self):
        config = web.mcp_install.codex_path(self.home)
        config.parent.mkdir()
        config.write_text(f'[mcp_servers.shopdata]\ncommand="{SESSION}"\n', encoding='utf-8')
        installed = extension.Installed('Chrome', 'Default', str(self.home / SESSION), True, '1.0.0')
        with patch.object(web.extension, 'find_installed', return_value=[installed]):
            data = self.payload('GET', '/api/status')
        self.assertNotIn(SESSION, json.dumps(data))
        self.assertEqual(data['platforms'], ['sycm', 'alimama', 'dmp'])
        self.assertTrue(data['extension']['path'].endswith('extension/unpacked'))
        self.assertTrue(data['extension']['usable'])
        self.assertEqual(data['dmp_recipe_count'], 0)
        self.assertEqual(Path(data['guides_dir']), self.root / 'machine' / '分析要求')
        self.assertEqual(Path(data['reports_dir']), self.reports)
        self.assertEqual(len(data['mcp']), 4)
        self.assertTrue(next(client for client in data['mcp'] if client['client'] == 'codex')['configured'])
        prompts = self.payload('GET', '/api/prompts')['prompts']
        self.assertEqual(len(prompts), 15)
        self.assertTrue({'店铺经营', '三平台联动'}.issubset(card['category'] for card in prompts))
        self.assertTrue(all(all(card[key] for key in ('category', 'title', 'scenario', 'prompt')) for card in prompts))

    def test_doctor_and_mcp_install_use_existing_commands(self):
        result = self.payload('POST', '/api/doctor', {'platform': 'all'})
        self.assertEqual([(row['platform'], row['ok'], row['method']) for row in result['results']],
                         [('sycm', True, 'cookies'), ('alimama', True, 'extension'), ('dmp', False, 'cookies')])
        self.assertIn('生意参谋登录', result['results'][0]['detail'])
        self.assertIn('店铺接口探测正常', result['results'][0]['detail'])
        self.assertNotIn(SESSION, json.dumps(result))
        config = web.mcp_install.codex_path(self.home)
        config.parent.mkdir()
        config.write_text('[mcp_servers.keep]\ncommand = "keep"\n', encoding='utf-8')
        result = self.payload('POST', '/api/mcp/install', {'clients': ['codex']})
        self.assertEqual(result['results'][0]['ok'], True)
        self.assertIn('完全退出并重启', result['note'])
        self.assertIn('[mcp_servers.keep]', config.read_text(encoding='utf-8'))
        self.assertTrue(web.mcp_install.configured('codex', self.home))

    def test_doctor_selects_sycm_and_recognizes_extension(self):
        result = subprocess.CompletedProcess((), 0, '✓ 通过浏览器插件取数\n✓ _tb_token_ = <present>\n✓ sale-shop-list probe = ok', '')
        with patch.object(web, '_run', return_value=result) as run:
            data = self.payload('POST', '/api/doctor', {'platform': 'sycm'})
        run.assert_called_once_with('sycm', 'doctor', timeout=120)
        self.assertEqual([(row['platform'], row['method']) for row in data['results']], [('sycm', 'extension')])
        self.assertEqual(self.request('POST', '/api/doctor', {'platform': 'other'})[0], 400)

    def test_guides_read_write_and_traversal_guard(self):
        name, content = '团队 周报.md', '# 周报\n按照退款后口径计算。\n'
        contents = {'filename': name, 'content': content}
        self.payload('POST', '/api/guides', contents)
        self.assertEqual(self.payload('GET', '/api/guides')['files'], [name])
        self.assertEqual(self.payload('GET', '/api/guides/' + quote(name)), {**contents, 'builtin': False})
        builtin = self.payload('GET', '/api/guides/alimama-daily-review.md')
        self.assertTrue(builtin['builtin'])
        self.assertIn('万相台运营日检', builtin['content'])
        for name in ('../bad.md', 'dir/bad.md', 'dir\\bad.md', 'bad.txt', 'bad.md:stream', 'NUL.md'):
            with self.subTest(name=name):
                self.assertEqual(self.request('POST', '/api/guides', {'filename': name, 'content': 'x'})[0], 400)
        for route in ('/reports/../secret.txt', '/reports/%2e%2e%2fsecret.json', '/reports/..%5csecret.json',
                      '/api/guides/../../etc/passwd', '/api/guides/..%2Fsecret.md', '/api/guides/%FF.md'):
            self.assertIn(self.request('GET', route)[0], (400, 403, 404))

    def test_report_and_guide_symlinks_cannot_escape(self):
        private = self.root / 'private.md'
        private.write_text(SESSION, encoding='utf-8')
        folder = guides.company_folder(create=True)
        self.reports.mkdir(parents=True)
        try:
            (folder / 'linked.md').symlink_to(private)
            (self.reports / 'linked.json').symlink_to(private)
        except OSError:
            self.skipTest('当前系统账号不能创建符号链接')
        for route in ('/api/guides/linked.md', '/reports/linked.json'):
            self.assertEqual(self.request('GET', route)[0], 403)
        self.assertEqual(self.request('POST', '/api/guides', {'filename': 'linked.md', 'content': '覆盖'})[0], 403)
        self.assertEqual(private.read_text(encoding='utf-8'), SESSION)

    def test_alimama_workflows_generate_preview_and_downloads(self):
        period = {'date': '2026-12-01', 'end_date': '2026-12-06', 'window': 7}
        brief = self.payload('POST', '/api/alimama/brief', {**period, 'mask': True, 'include_waste': True, 'trend_days': 7})
        self.assertTrue(brief['masked'])
        self.assertEqual(brief['kpis']['roi'], 2.5)
        self.assertIn('脱敏战报', brief['prompt'])
        self.assertIn('waste_json', brief['downloads'])
        status, headers, html = self.request('GET', brief['preview_url'])
        self.assertEqual(status, 200)
        self.assertIn('text/html', headers['Content-Type'])
        self.assertIn('sandbox allow-scripts', headers['Content-Security-Policy'])
        self.assertNotIn('不外发的计划', html.decode('utf-8'))
        self.assertEqual(self.payload('GET', brief['downloads']['json'])['period']['window'], 7)
        waste = self.payload('POST', '/api/alimama/waste', period)
        self.assertEqual(waste['groups']['zombie_units']['count'], 0)
        status, headers, xlsx = self.request('GET', waste['downloads']['xlsx'])
        self.assertEqual(status, 200)
        self.assertIn('spreadsheetml', headers['Content-Type'])
        self.assertIn('attachment;', headers['Content-Disposition'])
        self.assertTrue(xlsx.startswith(b'PK'))
        item = self.payload('POST', '/api/alimama/item-check', {**period, 'item': '123'})
        self.assertEqual((item['itemId'], item['metrics']['charge']), ('123', 42))
        self.assertTrue(all(path.is_file() for path in self.reports.iterdir()))

    def test_sycm_overview_summarizes_period_and_downloads_alarms(self):
        result = self.payload('POST', '/api/sycm/overview', {'date': '2026-11-28', 'end_date': '2026-11-29'})
        self.assertEqual(result['period'], {'start_date': '2026-11-28', 'end_date': '2026-11-29'})
        self.assertEqual(result['summary'], {'payAmt': 248, 'netPaymentAmount': 234, 'average_uv': 45, 'rfdSucAmt': None, 'payRate': 0.10})
        self.assertEqual(result['alarms']['qualityIssueItemCnt'], 0)
        self.assertEqual(result['alarm_count'], 3)
        self.assertTrue(any('退款金额' in reason for reason in result['missing']))
        self.assertIn('周复盘', result['prompt'])
        self.assertEqual(self.payload('GET', result['downloads']['json']), self.sycm_home)
        self.assertEqual(self.payload('GET', result['downloads']['alarm_json']), self.sycm_alarm)

    def test_sycm_overview_defaults_and_optional_alarm_failure(self):
        today = date.today()
        skipped = self.payload('POST', '/api/sycm/overview', {'include_alarm': False})
        self.assertEqual(skipped['period'], {'start_date': str(today - timedelta(days=6)), 'end_date': str(today - timedelta(days=1))})
        self.assertIsNone(skipped['alarm_count'])
        self.assertEqual(set(skipped['downloads']), {'json'})
        self.assertEqual(self.mock_run.call_count, 1)

        self.sycm_alarm_code = 2
        partial = self.payload('POST', '/api/sycm/overview', {'date': '2026-11-28', 'end_date': '2026-11-29'})
        self.assertIsNone(partial['alarms'])
        self.assertEqual(partial['summary']['payAmt'], 248)
        self.assertEqual(set(partial['downloads']), {'json'})
        self.assertTrue(any('问题预警未取得' in note for note in partial['missing']))
        self.assertNotIn(SESSION, json.dumps(partial))

    def test_sycm_item_report_publishes_unique_data_file_by_id_or_search(self):
        route = '/api/sycm/item-report'
        params = {'item_id': '98123', 'days': 15, 'end': '2026-11-30'}
        first = self.payload('POST', route, params)
        self.assertEqual(first['item_id'], '98123')
        self.assertTrue(first['filename'].endswith('item-98123-2026-11-30-15d.data.json'))
        self.assertEqual(Path(first['data_path']), self.reports / first['filename'])
        self.assertEqual(first['missing_count'], 1)
        self.assertIn(first['data_path'], first['prompt'])
        for word in ('单品诊断报告', '.analysis.json', '执行跟踪表', '--mask'):
            self.assertIn(word, first['prompt'])
        self.assertEqual(self.payload('GET', first['downloads']['json'])['meta']['days'], 15)
        # 类似选项的搜索词也只作为搜索参数传给取数命令。
        second = self.payload('POST', route, {'search': '--analysis=关键词'})
        self.assertEqual(second['item_id'], '98123')
        self.assertIn('--search=--analysis=关键词', self.mock_run.call_args.args)
        self.assertNotEqual(first['downloads'], second['downloads'])
        search_data = self.payload('GET', second['downloads']['json'])
        self.assertEqual(search_data['meta']['days'], 7)
        self.assertEqual(search_data['meta']['end'], str(date.today() - timedelta(days=1)))
        self.assertEqual(sorted(p.name for p in self.reports.iterdir()), sorted((first['filename'], second['filename'])))

    def test_dmp_run_preview_download_save_rerun_and_delete(self):
        name = '人群/例行 & 周报'
        route = '/api/dmp/recipes/' + quote(name, safe='')
        data = self.payload('POST', '/api/dmp/from-curl', {'curl': CURL, 'rows': 'data.list', 'save_name': name, 'note': '每周跑'})
        self.assertEqual(data['saved_name'], name)
        self.assertEqual(data['row_count'], 23)
        self.assertEqual(len(data['rows']), 20)
        self.assertEqual(data['rows'][0], {'城市': '<上海>', '指标.访客': 0})
        status, headers, csv = self.request('GET', data['downloads']['csv'])
        self.assertEqual(status, 200)
        self.assertIn('text/csv', headers['Content-Type'])
        self.assertTrue(csv.startswith(b'\xef\xbb\xbf'))
        self.assertEqual(self.payload('GET', '/api/dmp/recipes')['recipes'], [{'name': name, 'note': '每周跑'}])
        self.assertNotIn(SESSION, json.dumps(recipes.get_recipe(name)))
        rerun = self.payload('POST', route + '/run', {'params': ['startDate=2026-12-02', 'filter.date=2026-12-02']})
        self.assertEqual(rerun['rows'], data['rows'])
        self.assertNotEqual(rerun['downloads']['xlsx'], data['downloads']['xlsx'])
        self.assertEqual(self.request('DELETE', route, token=False)[0], 403)
        self.assertTrue(self.payload('DELETE', route)['deleted'])
        self.assertEqual(self.request('DELETE', route)[0], 404)
        self.assertEqual(self.payload('GET', '/api/dmp/recipes')['recipes'], [])

    def test_invalid_inputs_stop_before_running_and_private_data_is_removed(self):
        for method, path, data in (
            ('POST', '/api/alimama/item-check', {'item': '--help'}),
            ('POST', '/api/alimama/brief', {'date': '2026-12-01', 'end_date': '2026-11-01'}),
            ('POST', '/api/dmp/from-curl', {'curl': "curl 'https://example.com/api/report'"}),
            ('POST', '/api/dmp/from-curl', {'curl': f"curl '/api_2/report?cookie2={SESSION}'"}),
        ):
            self.assertEqual(self.request(method, path, data)[0], 400)
        self.mock_run.assert_not_called()
        self.dmp_data['data']['list'][0]['cookie2'] = SESSION
        status, _, body = self.request('POST', '/api/dmp/from-curl', {'curl': CURL, 'save_name': '不可保存'})
        self.assertEqual(status, 502)
        self.assertNotIn(SESSION.encode(), body)
        self.assertEqual(list(self.reports.iterdir()), [])
        self.assertEqual(recipes.list_recipes(), {})

    def test_invalid_sycm_inputs_never_start_collection(self):
        for route, values in (
            ('overview', {'date': '20261129'}),
            ('overview', {'date': '2026-11-31'}),
            ('overview', {'date': '2026-11-29', 'end_date': '2026-11-28'}),
            ('overview', {'include_alarm': 'true'}),
            ('item-report', {}),
            ('item-report', {'item_id': '123', 'search': '同款'}),
            ('item-report', {'item_id': '../123'}),
            ('item-report', {'item_id': '123', 'days': 14}),
            ('item-report', {'item_id': '123', 'days': True}),
            ('item-report', {'item_id': '123', 'end': '2026/11/30'}),
            ('item-report', {'item_id': '123', 'end': str(date.today())}),
            ('item-report', {'search': f'token={SESSION}'}),
        ):
            with self.subTest(route=route, values=values):
                self.assertEqual(self.request('POST', f'/api/sycm/{route}', values)[0], 400)
        self.mock_run.assert_not_called()
        self.assertFalse(self.reports.exists())

    def test_sycm_private_artifacts_never_get_published(self):
        period = {'date': '2026-11-28', 'end_date': '2026-11-29'}
        self.sycm_home['data']['2026-11-28']['_tb_token_'] = SESSION
        status, _, body = self.request('POST', '/api/sycm/overview', period)
        self.assertEqual(status, 502)
        self.assertNotIn(SESSION.encode(), body)
        del self.sycm_home['data']['2026-11-28']['_tb_token_']

        self.sycm_alarm['stockout']['data'][0]['token'] = SESSION
        status, _, body = self.request('POST', '/api/sycm/overview', period)
        self.assertEqual(status, 502)
        self.assertNotIn(SESSION.encode(), body)

        self.sycm_item_errors[0]['message'] = f'平台返回 {{"authorization": "{SESSION}"}}'
        status, _, body = self.request('POST', '/api/sycm/item-report', {'item_id': '123'})
        self.assertEqual(status, 502)
        self.assertNotIn(SESSION.encode(), body)
        self.assertEqual(list(self.reports.iterdir()), [])

    def test_logs_are_sanitized_and_zip_is_put_on_desktop(self):
        row = {'run': '1234abcd', 't': datetime.now().isoformat(timespec='seconds')}
        runlog.folder().mkdir(parents=True)
        history = [{**row, 'kind': 'start', 'argv': ['alimama', 'doctor', SESSION]},
                   {**row, 'kind': 'error', 'message': SESSION},
                   {**row, 'kind': 'end', 'code': 1, 'requests': 1}]
        (runlog.folder() / f'{datetime.now():%Y-%m-%d}.jsonl').write_text(
            '\n'.join(json.dumps(item) for item in history), encoding='utf-8')
        data = self.payload('GET', '/api/logs')
        self.assertEqual(data['runs'][0]['argv'], ['alimama', 'doctor'])
        self.assertNotIn(SESSION, json.dumps(data))
        desktop = self.home / 'Desktop'
        with patch.object(runlog, '_desktop', return_value=desktop):
            path = Path(self.payload('POST', '/api/logs/export', {})['path'])
        self.assertEqual(path.parent, desktop)
        self.assertTrue(zipfile.is_zipfile(path))
        self.assertEqual(list(desktop.iterdir()), [path])
