import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kadius_clock import wifi

PROC_HEADER = ('Inter-| sta-| Quality | Discarded packets | Missed | WE\n'
               ' face | tatus | link level noise | nwid crypt frag | beacon | 22\n')


def proc_line(name, link, level):
    return PROC_HEADER + f'{name}: 0000   {link}  {level}  -256.  0 0 0 0 0 0 0\n'


class WifiTests(unittest.TestCase):
    def setUp(self):
        self._fresh()

    def _fresh(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.sysnet = Path(self.temp.name) / 'sys'
        self.proc = Path(self.temp.name) / 'wireless'
        self.sysnet.mkdir()

    def interface(self, name, carrier=None, operstate=None, wireless=True):
        base = self.sysnet / name
        base.mkdir()
        if wireless:
            (base / 'wireless').mkdir()
        for key, value in (('carrier', carrier), ('operstate', operstate)):
            if value is not None:
                (base / key).write_text(value + '\n')

    def read(self, proc_text=None):
        if proc_text is not None:
            self.proc.write_text(proc_text)
        with patch.object(wifi, 'SYS_NET', self.sysnet), patch.object(wifi, 'PROC_WIRELESS', self.proc):
            return wifi.read_wifi()

    def test_absent_sysfs_or_no_wireless_interface_is_unknown(self):
        self.assertEqual(self.read(), {'state': 'unknown', 'signal': None})
        with patch.object(wifi, 'SYS_NET', Path(self.temp.name) / 'missing'):
            self.assertEqual(wifi.read_wifi(), {'state': 'unknown', 'signal': None})

    def test_link_state_matrix_prefers_carrier_over_operstate(self):
        for carrier, operstate, expected in (
                ('1', 'up', 'connected'), (None, 'up', 'connected'),
                ('0', 'up', 'disconnected'), ('0', 'down', 'disconnected'),
                (None, 'dormant', 'disconnected'), (None, 'notpresent', 'disconnected'),
                (None, 'lowerlayerdown', 'disconnected'),
                (None, 'unknown', 'unknown'), (None, None, 'unknown')):
            with self.subTest(carrier=carrier, operstate=operstate):
                self._fresh()
                self.interface('wlan0', carrier=carrier, operstate=operstate)
                self.assertEqual(self.read()['state'], expected)

    def test_connected_reads_rssi_as_percent(self):
        self.interface('wlan0', carrier='1', operstate='up')
        self.assertEqual(self.read(proc_line('wlan0', '70.', '-60.')),
                         {'state': 'connected', 'signal': 80})

    def test_disconnected_never_reports_stale_signal(self):
        self.interface('wlan0', carrier='0', operstate='down')
        self.assertEqual(self.read(proc_line('wlan0', '70.', '-80.')),
                         {'state': 'disconnected', 'signal': None})

    def test_connected_without_measurement_is_signal_none(self):
        self.interface('wlan0', carrier='1', operstate='up')
        self.assertEqual(self.read(), {'state': 'connected', 'signal': None})
        self.assertEqual(self.read('nonsense\n'), {'state': 'connected', 'signal': None})

    def test_signal_mapping_bounds_and_link_fallback(self):
        self.interface('wlan0', carrier='1', operstate='up')
        for link, level, expected in (('70.', '-50.', 100), ('70.', '-100.', 0),
                                      ('70.', '-75.', 50), ('70.', '-30.', 100),
                                      ('70.', '-256.', 70), ('-1.', '-256.', None),
                                      ('bad', 'bad', None)):
            with self.subTest(link=link, level=level):
                self.assertEqual(self.read(proc_line('wlan0', link, level))['signal'], expected)

    def test_prefers_the_interface_that_has_a_live_link(self):
        self.interface('wlan0', operstate='down')
        self.interface('wlan1', carrier='1', operstate='up')
        text = proc_line('wlan0', '40.', '-90.') + proc_line('wlan1', '60.', '-55.')
        self.assertEqual(self.read(text), {'state': 'connected', 'signal': 90})

    def test_real_paths_never_raise_and_keep_the_contract(self):
        result = wifi.read_wifi()
        self.assertEqual(set(result), {'state', 'signal'})
        self.assertIn(result['state'], ('connected', 'disconnected', 'unknown'))
        self.assertTrue(result['signal'] is None or 0 <= result['signal'] <= 100)


if __name__ == '__main__':
    unittest.main()
