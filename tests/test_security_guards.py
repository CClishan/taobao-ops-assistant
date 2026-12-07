import os
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tb.core.client import Client
from tb.core.errors import TbError, WriteBlocked
from tb.platforms.alimama.platform import ALIMAMA
from tb.platforms.dmp.platform import DMP, GET_PREFIXES, validate_request
from tb.platforms.sycm.platform import SYCM

ROOT = Path(__file__).resolve().parents[1]


def site_rules(launch):
    source = (ROOT / 'extension/unpacked/background.js').read_text(encoding='utf-8')
    site = re.search(r'^  "' + re.escape(launch) + r'": \{(.*?)^  },', source, re.M | re.S)
    return re.sub(r'^\s*//[^\n]*', '', site[1], flags=re.M)


def rule_array(site, key):
    source = re.search(r'\b' + key + r': \[(.*?)\],', site, re.S)[1]
    rules = re.findall(r'"[^"]+"|/(?:\\.|[^/\\\n])+/', source)
    return [rule[1:-1] if rule.startswith('"') else re.compile(rule[1:-1].replace(r'\/', '/'), re.ASCII) for rule in rules]


class SecurityGuardsTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, TB_STATE_ROOT=folder.name, TB_MACHINE_ROOT=folder.name)
        env.start()
        self.addCleanup(env.stop)

    def test_clients_stop_write_paths_before_the_session(self):
        for platform, host, path in ((ALIMAMA, 'main', '/adgroup/updatePart.json'),
                                     (DMP, 'main', '/api_2/analysis/insight/delete.json'),
                                     (SYCM, 'root', '/cc/item/delete.json')):
            with self.subTest(platform=platform.name):
                session = Mock()
                client = Client(platform, cookies={}, session=session)
                self.assertIsNotNone(platform.write_re.search(path))
                with self.assertRaises(WriteBlocked if platform.allow_post else TbError):
                    client.post(host, path)
                with self.assertRaises(WriteBlocked):
                    client.get(host, path)
                session.post.assert_not_called()
                session.get.assert_not_called()

    def test_dmp_request_allowed_hosts_and_methods(self):
        self.assertEqual(validate_request('GET', 'https://dmp.taobao.com/api_2/report?q=1'), ('main', '/api_2/report?q=1'))
        self.assertEqual(validate_request('POST', 'https://dmp.advgateway.taobao.com/api/report'), ('gateway', '/api/report'))
        for method, url in (
            ('DELETE', '/api_2/report'), ('PUT', '/api_2/report'), ('PATCH', '/api_2/report'),
            ('POST', 'https://example.com/api_2/report'), ('GET', 'http://dmp.taobao.com/api_2/report'),
            ('POST', 'https://dmp.taobao.com.example.com/api_2/report'), ('GET', '//example.com/api_2/report'),
            ('GET', '/api_2/%75pdateItem'), ('POST', '/api_2/../report'),
        ):
            with self.subTest(method=method, url=url), self.assertRaises(WriteBlocked):
                validate_request(method, url)

    def test_extension_alimama_posts_match_python_exactly(self):
        self.assertCountEqual(rule_array(site_rules(ALIMAMA.launch_url), 'POSTS'), ALIMAMA.bridge_posts)

    def test_extension_sycm_allowed_and_write_rules_match_python(self):
        site = site_rules(SYCM.launch_url)
        allowed = rule_array(site, 'ALLOWED')
        self.assertEqual([rule.pattern for rule in allowed], ['^' + re.escape(SYCM.hosts['root'] + '/')])
        self.assertTrue(all(allowed[0].match(host + '/report.json') for host in SYCM.hosts.values()))
        self.assertIsNone(allowed[0].match('https://sycm.taobao.com.example.com/report.json'))
        write = re.search(r'^\s*WRITE: /(.*)/([a-z]*),$', site, re.M)
        self.assertIsNotNone(write)
        self.assertEqual(write[1], SYCM.write_re.pattern)
        self.assertEqual(write[2], 'i' if SYCM.write_re.flags & re.I else '')
        self.assertNotIn('POSTS:', site)
        self.assertFalse(SYCM.allow_post)

    def test_extension_dmp_get_and_post_rules_match_python(self):
        site = site_rules(DMP.launch_url)
        allowed = rule_array(site, 'ALLOWED')
        prefixes = [DMP.hosts[host] + prefix for host, suffixes in GET_PREFIXES.items() for prefix in suffixes]
        self.assertCountEqual([rule.pattern for rule in allowed], ['^' + re.escape(prefix) for prefix in prefixes])
        for prefix in prefixes:
            self.assertTrue(any(rule.match(prefix + 'example') for rule in allowed))
        self.assertFalse(any(rule.match('https://example.com/api_2/report') for rule in allowed))

        posts = rule_array(site, 'POSTS')
        literal = [rule for rule in posts if isinstance(rule, str)]
        self.assertCountEqual(literal, [rule for rule in DMP.bridge_posts if isinstance(rule, str)])
        patterns = [rule.pattern for rule in posts if isinstance(rule, re.Pattern)]
        expected = ['^' + rule.pattern.replace('[0-9]', r'\d') + '$' for rule in DMP.bridge_posts if isinstance(rule, re.Pattern)]
        self.assertCountEqual(patterns, expected)
        self.assertIn('STRICT: true', site)
        for path in (*literal, '/api_2/analysis/tag/123', '/api_2/analysis/tag/x123', '/api_2/analysis/tag/123/other'):
            allowed_post = any(rule == path if isinstance(rule, str) else rule.fullmatch(path) for rule in posts)
            self.assertEqual(allowed_post, DMP.bridge_post_allowed(path), path)
