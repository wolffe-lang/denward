#!/usr/bin/env python3
"""Exercise the pinned vector download without contacting its host."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('fetch_age_vectors', ROOT / 'tools/fetch-age-vectors.py')
FETCH = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FETCH)
FIXTURE = b'example fixture bytes\n'
URL = 'https://raw.githubusercontent.com/example/vectors/commit/cases/sample'


def http_error(code):
    return urllib.error.HTTPError(URL, code, 'test response', {}, io.BytesIO())


class VectorFetch(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(temp)
        (root / 'tests/age').mkdir(parents=True)
        (root / 'tests/age/inventory.json').write_text(json.dumps({
            'repository': 'example/vectors', 'revision': 'commit', 'path': 'cases',
            'cases': [{'name': 'sample', 'sha256': hashlib.sha256(FIXTURE).hexdigest()}],
        }))
        self.enterContext(mock.patch.object(FETCH, 'ROOT', root))
        self.urlopen = self.enterContext(mock.patch.object(urllib.request, 'urlopen'))
        self.sleep = self.enterContext(mock.patch('time.sleep'))
        self.stdout = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.vector = root / '.work/age-vectors/sample'

    def test_transient_failures_retry_the_same_pinned_url(self):
        self.urlopen.side_effect = [http_error(429), http_error(503), io.BytesIO(FIXTURE)]
        FETCH.main()
        self.assertEqual(self.vector.read_bytes(), FIXTURE)
        self.assertEqual(self.stdout.getvalue(), 'PASS pinned-vector-data count=1\n')
        self.assertEqual([call.args[0].full_url for call in self.urlopen.call_args_list], [URL] * 3)
        self.assertEqual(self.sleep.call_args_list, [mock.call(1), mock.call(2)])

    def test_persistent_rate_limit_names_the_fixture_and_stops(self):
        self.urlopen.side_effect = [http_error(429) for _ in range(3)]
        with self.assertRaisesRegex(RuntimeError, 'sample.*HTTP 429'):
            FETCH.main()
        self.assertEqual(self.urlopen.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)
        self.assertFalse(self.vector.exists())
        self.assertEqual(self.stdout.getvalue(), '')

    def test_a_permanent_http_error_is_not_retried(self):
        self.urlopen.side_effect = http_error(404)
        with self.assertRaisesRegex(urllib.error.HTTPError, '404'):
            FETCH.main()
        self.urlopen.assert_called_once()
        self.sleep.assert_not_called()
        self.assertFalse(self.vector.exists())

    def test_a_retry_does_not_bypass_the_digest_check(self):
        self.urlopen.side_effect = [http_error(429), io.BytesIO(b'invalid')]
        with self.assertRaisesRegex(ValueError, 'vector digest mismatch'):
            FETCH.main()
        self.assertEqual(self.urlopen.call_count, 2)
        self.assertFalse(self.vector.exists())

    def test_a_retry_does_not_bypass_the_size_check(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'x' * 1048577
        self.urlopen.side_effect = [http_error(503), response]
        with self.assertRaisesRegex(ValueError, 'vector digest mismatch'):
            FETCH.main()
        response.__enter__.return_value.read.assert_called_once_with(1048577)
        self.assertFalse(self.vector.exists())

    def test_cached_bytes_still_need_the_pinned_digest(self):
        self.vector.parent.mkdir(parents=True)
        self.vector.write_bytes(b'invalid')
        with self.assertRaisesRegex(ValueError, 'vector digest mismatch'):
            FETCH.main()
        self.urlopen.assert_not_called()


if __name__ == '__main__':
    unittest.main()
