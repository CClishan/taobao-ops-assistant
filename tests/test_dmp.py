import csv
import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from openpyxl import load_workbook

import damopan_cli
from tb.core.export import flatten, rows_from, write_tables
from tb.platforms.dmp import cli, recipes


class DmpTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ, TB_STATE_ROOT=str(self.root / 'state'), TB_MACHINE_ROOT=str(self.root / 'machine'))
        env.start()
        self.addCleanup(env.stop)

    def test_chrome_curl_discards_credentials_and_keeps_utf8(self):
        request = (
            "curl 'https://dmp.taobao.com/api_2/analysis/insight/feature?date=2026-12-01' \\\n"
            " -H 'content-type: application/json' -H 'Cookie: sid=fixture-cookie' -b 'foo=fixture-cookie' "
            " --header='Authorization: fixture-cookie' --data-raw '{\"筛选\":{\"城市\":\"上海\"}}' --compressed"
        )
        method, url, headers, data = cli.parse_curl(request)
        self.assertEqual(method, 'POST')
        self.assertTrue(url.endswith('?date=2026-12-01'))
        self.assertEqual(headers, {'content-type': 'application/json'})
        self.assertEqual(data, {'筛选': {'城市': '上海'}})
        for invalid in ('curl', "curl '/api_2/report' --data-binary @private", "curl '/api_2/report' '/api_2/report2'"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                cli.parse_curl(invalid)

    def test_rows_flatten_and_table_exports_with_chinese(self):
        payload = {'data': {'list': [{'城市': '上海', '指标': {'访客': 8}, '标签': ['会员']},
                                     {'城市': '=1+1', '指标': {'访客': 5}}]}}
        rows = rows_from(payload, 'data.list')
        self.assertEqual(rows, rows_from(payload, None))
        self.assertEqual(rows_from({'data': [{'rows': ['华东']}]}, 'data.0.rows'), [{'value': '华东'}])
        self.assertEqual(flatten(rows[0]), {'城市': '上海', '指标.访客': 8, '标签': '["会员"]'})
        with self.assertRaisesRegex(ValueError, '找不到列表'):
            rows_from(payload, 'data.not_here')

        csv_path, xlsx_path = self.root / '报表.csv', self.root / '报表.xlsx'
        write_tables(rows, SimpleNamespace(csv=csv_path, xlsx=xlsx_path))
        self.assertTrue(csv_path.read_bytes().startswith(b'\xef\xbb\xbf'))
        with csv_path.open(encoding='utf-8-sig', newline='') as source:
            self.assertEqual(list(csv.reader(source)), [['城市', '指标.访客', '标签'], ['上海', '8', '["会员"]'], ["'=1+1", '5', '']])
        book = load_workbook(xlsx_path)
        try:
            self.assertEqual(list(book.active.values), [('城市', '指标.访客', '标签'), ('上海', 8, '["会员"]'), ('=1+1', 5, None)])
            self.assertEqual(book.active['A3'].data_type, 's')
        finally:
            book.close()

    def test_recipe_create_read_update_delete_and_filter_headers(self):
        self.assertEqual(recipes.list_recipes(), {})
        path = '/api_2/analysis/insight/feature'
        headers = {'Cookie': 'fixture-cookie', 'X-XSRF-TOKEN': 'fixture-xsrf', 'Accept': 'application/json'}
        recipes.save('例行人群', 'POST', path, headers, {'range': {}}, 'data.rows', '第一版')
        self.assertEqual(recipes.get_recipe('例行人群')['headers'], {'accept': 'application/json'})
        self.assertEqual(recipes.list_recipes()['例行人群']['rows'], 'data.rows')
        document = self.root / 'machine/dmp-recipes.json'
        self.assertNotIn('fixture-', document.read_text(encoding='utf-8'))
        recipes.save('例行人群', 'GET', '/api_2/report', note='改成日报')
        self.assertEqual(recipes.get_recipe('例行人群')['note'], '改成日报')
        recipes.delete_recipe('例行人群')
        self.assertEqual(recipes.list_recipes(), {})
        with self.assertRaisesRegex(ValueError, '找不到模板'):
            recipes.get_recipe('例行人群')

    def test_apply_params_does_not_change_original_query_or_nested_body(self):
        path = '/api_2/report?startDate=2026-12-01&startDate=2026-12-02&empty='
        body = {'startDate': '2026-12-01', 'filter': {'ranges': [{'endDate': '2026-12-02'}], 'page': 1}}
        changed, changed_body = recipes.apply_params(path, body, ['startDate=2026-12-05', 'filter.ranges.0.endDate=2026-12-06', 'filter.page=2'])
        self.assertEqual(parse_qs(urlsplit(changed).query, keep_blank_values=True), {'startDate': ['2026-12-05'] * 2, 'empty': ['']})
        self.assertEqual(changed_body, {'startDate': '2026-12-05', 'filter': {'ranges': [{'endDate': '2026-12-06'}], 'page': 2}})
        self.assertEqual(body['filter']['ranges'][0]['endDate'], '2026-12-02')
        with self.assertRaisesRegex(ValueError, '找不到'):
            recipes.apply_params(path, body, ['unknown=1'])

    def test_legacy_damopan_cli_keeps_from_curl_and_self_check(self):
        damopan_cli.self_check()
        source = io.StringIO("curl 'https://dmp.taobao.com/example/report' -H 'Cookie: fixture-cookie' --data-raw '{\"date\":1}'")
        target = self.root / 'legacy.json'
        with patch('sys.argv', ['damopan_cli.py', 'from-curl', '--out', str(target)]), patch('sys.stdin', source), \
                patch.object(damopan_cli, 'api_call', return_value={'list': [{'城市': '上海'}]}) as query:
            damopan_cli.main()
        self.assertEqual(json.loads(target.read_text(encoding='utf-8')), {'list': [{'城市': '上海'}]})
        self.assertEqual(query.call_args.kwargs['body'], {'date': 1})
        self.assertNotIn('fixture-cookie', repr(query.call_args))
