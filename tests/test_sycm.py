import json
import re
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tb.core.client import Client
from tb.core.errors import AccountChanged, ApiFailed, PluginChanged, ShopChanged
from tb.platforms.sycm import cli, session
from tb.platforms.sycm.platform import SYCM
from tb.platforms.sycm.report import collect, render


class SycmTest(unittest.TestCase):
    def test_read_only_guard(self):
        for path in ('/cc/item/add', '/cc/item.update', '/cc/item/delete', '/cc/Update.json'):
            self.assertIsNotNone(SYCM.write_re.search(path), path)
        for path in ('/cc/item/sale/overview.json', '/portal/coreIndex/new/overview/v3.json',
                     '/csp/api/refund/item/reason/list/v2.json', '/cc/item/addCart/list.json'):
            self.assertIsNone(SYCM.write_re.search(path), path)

    def test_payload_must_succeed(self):
        for payload in ({'success': False}, {'success': False, 'code': 0}, {'success': True, 'code': 1003}, {'code': '500'}, []):
            with self.subTest(payload=payload), self.assertRaises(ApiFailed):
                session.check_payload(None, payload, None, '首页')
        for code in (None, 0, 200, '0', '200'):
            session.check_payload(None, {'success': True, 'code': code}, None, '首页')

    def test_shop_id_and_mixed_service_rows(self):
        self.assertEqual(session.shop_of({'content': {'data': {'self': {'userId': {'value': '123'}}}}}), '123')
        url = SYCM.hosts['api'] + '/ww/consultation/detail/list'
        rows = {'data': {'userId': '123', 'dataSource': [{'sellerId': 123.0}, {'sellerId': {'value': '123'}}]}}
        self.assertEqual(session.shop_of(rows, url), '123')
        rows['data']['dataSource'].append({'sellerId': '456'})
        self.assertEqual(session.shop_of(rows, url + '?page=1'), '多家店：123、456')
        self.assertIsNone(session.shop_of({'data': {'list': [{'sellerId': '456'}]}}, '/cc/item/list.json'))
        client = Client(SYCM, cookies={'unb': '123'}, session=Mock())
        with patch.object(client, '_send_once', return_value=rows), self.assertRaises(ShopChanged):
            client.send(url, {}, '接待明细')
        self.assertNotIn('shop', client.state)

    def test_item_report_stops_on_identity_changes(self):
        for error in (AccountChanged, PluginChanged, ShopChanged):
            gaps = []
            with self.subTest(error=error), self.assertRaises(error):
                collect._try(gaps, '单品流量', Mock(side_effect=error('身份校验失败')))
            self.assertEqual(gaps, [])

    def test_fields_dictionary_is_loaded(self):
        fields = json.loads(cli.FIELDS_PATH.read_text(encoding='utf-8'))
        self.assertEqual(cli.FIELDS_DICT, fields)
        self.assertIn('支付金额', fields['payAmt']['cn'])
        self.assertIn('访客', fields['uv']['cn'])

    def test_item_report_renders_seven_pages_and_masked_metrics(self):
        end = date(2026, 11, 30)
        item_id, title = '918273645001', '内部测试款完整商品标题'
        daily = [collect.derive({'d': str(end - timedelta(days=13 - i)), 'uv': 143, 'amt': 1273.6,
                                 'byr': 10, 'itm': 12, 'cv': 0.07, 'cartByr': 20}) for i in range(14)]
        data = {
            'meta': {'item_id': item_id, 'title': title, 'days': 7, 'end': str(end), 'generated': '2026-12-01 10:00',
                     'periods': {name: [str(a), str(b)] for name, (a, b) in collect.windows(end, 7).items()}},
            'daily': daily, 'flow': {}, 'bench': [{'id': item_id, 'title': title, 'uv': 1001}],
            'halves': {'对比周期': collect.sum_days(daily[:7]), '分析周期': collect.sum_days(daily[7:])},
        }
        data['facts'] = collect.facts(data)
        analysis = {
            'title': f'{title}诊断', 'verdict': f'先复核宝贝 {item_id} 的流量。',
            'wounds': [{'title': '访客偏少', 'points': ['先核对搜索引导访客。']}],
            'causes': [{'title': '流量待核', 'evidence': '缺搜索引导数据', 'actions': ['补齐流量来源']}],
            'plan': {'days': 45, 'phases': [{'from': 1, 'to': 45, 'targets': {'uv': 1.2, 'cv': 0.075, 'aov': 1.0}}],
                     'actions': [{'phase': 1, 'what': '核对搜索来源'}]},
        }
        with TemporaryDirectory() as folder:
            data_path = Path(folder) / 'fixture.data.json'
            analysis_path = Path(folder) / 'fixture.analysis.json'
            data_path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
            analysis_path.write_text(json.dumps(analysis, ensure_ascii=False), encoding='utf-8')
            for mask in (False, True):
                with self.subTest(mask=mask):
                    path = render.write_html(str(analysis_path), mask=mask)
                    html = path.read_text(encoding='utf-8')
                    self.assertTrue(html.lower().startswith('<!doctype html>'))
                    self.assertTrue(path.with_suffix('.xlsx').is_file())
                    self.assertCountEqual(re.findall(r'id="p-([a-z]+)"', html),
                                          ['overview', 'trend', 'bench', 'cause', 'plan', 'sim', 'gap'])
                    payload = json.loads(re.search(r'const DATA = (.*);</script>', html)[1])
                    self.assertEqual(payload['masked'], mask)
                    self.assertEqual(payload['daily'][0]['cv'], 0.07)
                    self.assertEqual(payload['daily'][0]['amt'], 100 if mask else 1273.6)
                    if mask:
                        self.assertIn('强脱敏版', html)
                        self.assertEqual(payload['meta']['item_id'], '商品A')
                        self.assertNotIn(item_id, html)
                        self.assertNotIn(title, html)
                    else:
                        self.assertIn(item_id, html)
                        self.assertIn(title, html)
