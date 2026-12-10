import gzip
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'outputs'))
import campus_core as core  # noqa: E402


class FakeResponse(io.BytesIO):
    status = 200

    def __init__(self, body, headers):
        super().__init__(body)
        self.headers = headers

    def geturl(self):
        return core.DORM_BASE + '/a59.js'

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeHeaders(dict):
    def get_content_charset(self):
        return None


class PortalDetectionTests(unittest.TestCase):
    def test_gzip_script_is_decompressed(self):
        body = gzip.compress(b"var jsVersion='4.1.3';")
        client = core.HttpClient()
        response = FakeResponse(body, FakeHeaders({'Content-Encoding': 'gzip'}))
        with mock.patch.object(client.opener, 'open', return_value=response):
            text, _ = client.get(core.DORM_BASE + '/a59.js')
        self.assertEqual(core.js_string(text, 'jsVersion'), '4.1.3')

    def test_area_from_campus_address(self):
        self.assertEqual(core.detect_area(['172.30.37.221']), 'dorm')
        self.assertEqual(core.detect_area(['172.28.95.68']), 'teaching')
        self.assertEqual(core.detect_area(['', 'bad', '8.8.8.8']), '')


if __name__ == '__main__':
    unittest.main()
