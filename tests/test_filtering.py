import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock

from adoff import adb, adaway, hosts


class FilteringTest(unittest.TestCase):
    def test_merge(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            primary, mobile = root / 'primary', root / 'mobile'
            primary.write_text('ADS.example.com\nallow.example.com\n')
            mobile.write_text('127.0.0.1 ads.example.com splash.example.com # ad\n'
                              '1.2.3.4 skip.example.com\n::1 localhost\n')
            (root / 'allowlist.txt').write_text('allow.example.com\n')
            with patch.multiple(hosts, DATA_DIR=root, BUILD_DIR=root, OUTPUT_FILE=root / 'out',
                                EXTRA_DOMAINS=root / 'absent'), patch.object(
                                    hosts, 'download_source', side_effect=[primary, mobile]):
                path, count = hosts.build(extended=True)
                self.assertEqual(count, 2)
                self.assertIn('0.0.0.0 splash.example.com', path.read_text())

    @patch.object(adaway, 'is_installed', return_value=True)
    @patch.object(adb, 'has_tun', return_value=True)
    @patch.object(adb, 'resolves', return_value=False)
    def test_offline(self, lookup, *_):
        result = adaway.verify(Path('adb'), 'serial')
        self.assertFalse(result['control'])
        self.assertEqual(result['blocked'], 0)
        lookup.assert_called_once()

    @patch.object(adb, 'run')
    def test_ping(self, run):
        for addr in ['0.0.0.0', '127.0.0.1', '::1', '::', '192.0.2.1']:
            run.return_value = Mock(stdout=f'PING ad.example.com ({addr})', stderr='')
            self.assertEqual(adb.resolves(Path('adb'), 'serial', 'ad.example.com'), addr == '192.0.2.1')
        run.return_value = Mock(stdout='', stderr='device offline')
        with self.assertRaises(adb.AdbError):
            adb.resolves(Path('adb'), 'serial', 'ad.example.com')
