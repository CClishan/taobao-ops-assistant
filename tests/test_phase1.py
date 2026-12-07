import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tb.core.client import Client
from tb.core.errors import ApiFailed, RiskStopped, TbError, WriteBlocked
from tb.platforms.alimama import operations as ops
from tb.platforms.dmp import cli, recipes
from tb.platforms.dmp.platform import DMP, validate_request


class DmpTest(unittest.TestCase):
    def test_chrome_bash_quoting_preserves_unicode_and_apostrophes(self):
        command = r'''curl 'https://dmp.taobao.com/report/query' --data-raw $'{"word":"\xe4\xb8\xad\'文"}' '''
        method, _, _, body = cli.parse_curl(command)
        self.assertEqual(method, 'POST')
        self.assertEqual(body, {'word': "中'文"})

    def test_recipe_never_saves_cookie_and_applies_dates(self):
        command = ("curl 'https://dmp.taobao.com/report/query?date=2026-12-01' "
                   "-H 'cOoKiE: ignored' -b 'sid=ignored' --data-raw '{\"filter\":{\"date\":\"2026-12-01\"}}'")
        with tempfile.TemporaryDirectory() as folder, patch('tb.platforms.dmp.recipes.machine_root', return_value=Path(folder)):
            recipes.save('日报', *cli.parse_curl(command), rows='data.list')
            self.assertNotIn('ignored', (Path(folder) / 'dmp-recipes.json').read_text())
            record = recipes.get_recipe('日报')
            path, body = recipes.apply_params(record['path'], record['body'], ['date=2026-12-06', 'filter.date=2026-12-06'])
            self.assertTrue(path.endswith('?date=2026-12-06'))
            self.assertEqual(body, {'filter': {'date': '2026-12-06'}})
            recipes.delete_recipe('日报')
            self.assertFalse(recipes.list_recipes())

    def test_write_and_other_domains_are_rejected(self):
        for path in ('https://example.com/query', '/api_2/%75pdateItem.json', '/api_2/create', '/api_2/..;/query'):
            with self.subTest(path=path), self.assertRaises(WriteBlocked):
                validate_request('POST', path)

    def test_post_registry_only_applies_to_extension(self):
        response = SimpleNamespace(status_code=200, text='{"list":[{"ok":1}]}')
        session = SimpleNamespace(post=lambda *args, **kwargs: response, read_only=False)
        client = Client(DMP, cookies={}, session=session)
        self.assertEqual(cli._query('POST', '/report/custom', body={'query': 1}, client=client), {'list': [{'ok': 1}]})
        self.assertFalse(session.allow_redirects)
        session.read_only = True
        with self.assertRaisesRegex(TbError, '插件未登记'):
            cli._query('POST', '/report/custom', body={'query': 1}, client=client)


class OperationsTest(unittest.TestCase):
    def test_waste_uses_explicit_metrics_and_material_title(self):
        def report(rpt_type, **kwargs):
            rows = ([{'promotionName': '低投产', 'charge': '30', 'roi': '0.8'}, {'charge': '90'}]
                    if rpt_type == 'campaign' else
                    [{'word': '零单', 'charge': 30, 'alipayInshopNum': 0}, {'word': '待补数', 'charge': 90}])
            return {'data': {'list': rows, 'count': len(rows)}}

        adgroups = [[{'adgroupId': 7, 'adgroupName': '广告名', 'onlineStatus': 1, 'material': {'materialId': 9}}],
                    ApiFailed('平台超时'), []]
        with patch.object(ops.api, 'fetch_report', side_effect=report), patch.object(ops.api, 'fetch_all_adgroups', side_effect=adgroups):
            data = ops.waste_check({'start_date': '2026-12-01', 'end_date': '2026-12-06', 'window': 15})
        self.assertEqual([row['name'] for row in data['low_roi_campaigns']], ['低投产'])
        self.assertEqual([row['name'] for row in data['zero_conversion_keywords']], ['零单'])
        self.assertEqual([row['adgroupId'] for row in data['zombie_units']], [7])
        self.assertFalse(data['coverage']['zombie_units'])

    def test_risk_stops_the_whole_operation(self):
        with patch.object(ops.api, '_api_call', side_effect=RiskStopped('验证码')):
            with self.assertRaises(RiskStopped):
                ops.daily_brief({'start_date': '2026-12-06', 'end_date': '2026-12-06', 'window': 15})


if __name__ == '__main__':
    unittest.main()
