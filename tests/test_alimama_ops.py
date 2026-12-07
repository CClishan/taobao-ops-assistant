import json
import os
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from tb.platforms.alimama import cli, operations as ops, report_html

PERIOD = {'start_date': '2026-12-05', 'end_date': '2026-12-06', 'window': 7}


def report(rows, **fields):
    return {'data': {'list': rows, 'count': len(rows), **fields}}


def unit(adgroup, item, title, status=1):
    return {'adgroupId': adgroup, 'campaignId': 81, 'campaignName': '双十二商品计划', 'onlineStatus': status,
            'material': {'materialId': item, 'title': title}}


class AlimamaOpsTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ, TB_STATE_ROOT=str(self.root / 'state'), TB_MACHINE_ROOT=str(self.root / 'machine'))
        env.start()
        self.addCleanup(env.stop)

    def test_fields_schema_and_required_metrics(self):
        fields = json.loads(cli.FIELDS_PATH.read_text(encoding='utf-8'))
        required = set(cli.REPORT_METRICS) | {'naturalPayAmt', 'orgNaturalPv', 'ecpm'}
        self.assertTrue(required.issubset(fields), required - fields.keys())
        for name, entry in fields.items():
            with self.subTest(name=name):
                self.assertEqual(set(entry), {'cn', 'scope', 'fmt', 'status', 'note'})
                self.assertIsInstance(entry['cn'], str)
                self.assertTrue(entry['cn'])
                self.assertIsInstance(entry['scope'], list)
                self.assertTrue(all(isinstance(scope, str) and scope for scope in entry['scope']))
                self.assertIn(entry['fmt'], (*cli.FIELD_FMT_MAP, 'none'))
                self.assertIn(entry['status'], ('verified', 'candidate', 'rejected'))
                self.assertIsInstance(entry['note'], str)

    def test_daily_brief_aggregates_totals_and_reports_partial_days(self):
        plans = [
            {'campaignId': 1, 'promotionName': '高成交', 'charge': '100', 'alipayInshopAmt': 400, 'adPv': 100, 'click': 10, 'alipayInshopNum': 2},
            {'campaignId': 2, 'promotionName': '低投产', 'charge': 50, 'alipayInshopAmt': 20, 'adPv': 50, 'click': 3, 'alipayInshopNum': 1},
        ]
        first_day = {'thedate': '20261205', 'charge': 20, 'alipayInshopAmt': 60}
        second_day = {'thedate': '2026-12-06', 'charge': 10, 'alipayInshopAmt': 20}
        with patch.object(cli, '_api_call', return_value={'data': {'availableBalance': '623.20'}}), \
                patch.object(cli, 'fetch_charge_summary', return_value={'data': {'totalCharge': 150, 'searchCharge': 100}}), \
                patch.object(cli, 'fetch_report', return_value=report(plans)) as fetch, \
                patch.object(cli, 'fetch_scene_daily', side_effect=[report([first_day, second_day]), report([first_day, second_day]), report([first_day])]):
            data = ops.daily_brief(PERIOD, trend_days=2)
        self.assertEqual(data['period'], PERIOD)
        self.assertEqual(data['kpis']['charge'], 150)
        self.assertEqual(data['kpis']['alipayInshopAmt'], 420)
        self.assertEqual(data['kpis']['roi'], 2.8)
        self.assertAlmostEqual(data['kpis']['ctr'], 13 / 150)
        self.assertEqual(data['kpis']['balance'], 623.20)
        self.assertAlmostEqual(data['scenes'][0]['share'], 2 / 3)
        self.assertEqual([row['name'] for row in data['top_campaigns']], ['高成交'])
        self.assertEqual([row['name'] for row in data['bottom_campaigns']], ['低投产'])
        self.assertEqual([(row['charge'], row['roi'], row['partial']) for row in data['trend']], [(60, 3, False), (20, 2, True)])
        self.assertTrue(data['warnings'])
        self.assertEqual(fetch.call_args.kwargs['effect_window'], 7)

    def test_waste_excludes_low_spend_converting_and_paused_rows(self):
        plans = [
            {'campaignId': 1, 'promotionName': '亏损', 'charge': 80, 'roi': 0.6},
            {'campaignId': 2, 'promotionName': '低花费', 'charge': 29, 'roi': 0},
            {'campaignId': 3, 'promotionName': '保本线', 'charge': 100, 'roi': 1},
        ]
        words = [
            {'word': '烧钱词', 'charge': 45, 'alipayInshopNum': 0, 'alipayInshopAmt': 0},
            {'word': '有成交', 'charge': 80, 'alipayInshopNum': 2},
            {'word': '等补数', 'charge': 200},
        ]
        adgroups = [[unit(11, 301, ''), unit(12, 302, '商品已下架'), unit(13, 303, '', 0), unit(14, 304, '在售')], [], []]
        with patch.object(cli, 'fetch_report', side_effect=[report(plans), report(words)]), \
                patch.object(cli, 'fetch_all_adgroups', side_effect=adgroups) as fetch:
            data = ops.waste_check(PERIOD)
        self.assertEqual([row['name'] for row in data['low_roi_campaigns']], ['亏损'])
        self.assertEqual([row['name'] for row in data['zero_conversion_keywords']], ['烧钱词'])
        self.assertEqual([row['adgroupId'] for row in data['zombie_units']], [11, 12])
        self.assertFalse(data['coverage']['zero_conversion_keywords'])
        self.assertEqual(len(data['actions']), 3)
        self.assertEqual(fetch.call_count, 3)
        self.assertTrue(all(call.kwargs['status_list'] == ['start'] for call in fetch.call_args_list))

    def test_item_check_keeps_matching_units_and_history(self):
        adgroups = [[unit(21, 301, '商品'), unit(22, 555, '其他商品')], [unit(23, 301, '商品', 0)], []]
        row = {'itemId': '301', 'charge': 30, 'alipayInshopAmt': 90, 'click': 7, 'cartInshopNum': 3}
        with patch.object(cli, 'fetch_all_adgroups', side_effect=adgroups), patch.object(cli, 'fetch_report', return_value=report([row])) as fetch:
            data = ops.item_check('301', PERIOD)
        self.assertEqual([(u['adgroupId'], u['on']) for u in data['units']], [(21, True), (23, False)])
        self.assertEqual(data['metrics']['roi'], 3)
        self.assertEqual(data['metrics']['cartInshopNum'], 3)
        self.assertEqual(fetch.call_args.kwargs['item_search'], '301')
        with patch.object(cli, 'fetch_all_adgroups', return_value=[]), \
                patch.object(cli, 'fetch_report', return_value=report([{**row, 'itemId': '999'}])), \
                self.assertRaisesRegex(ValueError, '其他宝贝'):
            ops.item_check('301', PERIOD)

    def test_report_html_normal_and_mask_flags(self):
        brief, analysis = self.root / 'brief.json', self.root / 'analysis.json'
        brief.write_text(json.dumps({'kind': 'daily-brief', 'period': PERIOD, 'shop_name': '保密店铺',
                                    'kpis': {'charge': 54321.87, 'roi': 2.3},
                                    'trend': [{'date': '2026-12-06', 'charge': 54321.87, 'roi': 2.3}],
                                    'top_campaigns': [{'name': '<script src="https://example.com/x">秘密计划</script>',
                                                       'campaignId': 9876543, 'charge': 54321.87, 'roi': 2.3}]}), encoding='utf-8')
        analysis.write_text(json.dumps({'summary': '只给内部看的诊断'}), encoding='utf-8')
        for masked in (False, True):
            with self.subTest(masked=masked):
                target = self.root / f'report-{masked}.html'
                report_html.cmd_html(SimpleNamespace(input=[str(brief)], analysis=str(analysis), out=str(target), mask=masked))
                html = target.read_text(encoding='utf-8')
                self.assertTrue(html.startswith('<!doctype html>'))
                self.assertIn('2.30', html)
                self.assertIsNone(re.search(r'<(?:script|link|img)\b[^>]*(?:src|href)=[\'"]https?://|@import', html, re.I))
                for raw in ('保密店铺', '秘密计划', '9876543', '54,321.87', '只给内部看的诊断'):
                    (self.assertNotIn if masked else self.assertIn)(raw, html)
                if masked:
                    self.assertIn('计划 01', html)
