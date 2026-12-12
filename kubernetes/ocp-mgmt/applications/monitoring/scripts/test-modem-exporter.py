#!/usr/bin/env python3
"""Exercise the bridge exporter against a local HTTP server and synthetic responses."""
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import subprocess
import sys
import threading
import unittest
import urllib.error
from unittest.mock import Mock

import yaml

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'modem'))
import exporter


def pages():
    return {
        'getSysInfo.asp': [dict(hwVersion='1A', swVersion='7.3.5.3.1b6', systemUptime='00h:22m:06s',
                                systemTime='Sat Dec 12, 2026, 00:00:03', WRecPkt='TODO',
                                serialNumber='PRIVATE', rfMac='PRIVATE', wanIp='PRIVATE')],
        'system_model.asp': {'modelName': 'CODA'},
        'getCMInit.asp': [dict(hwInit='Success', findDownstream='Success', ranging='Success',
                               dhcp='Success', timeOfday='Success', downloadCfg='Success',
                               registration='Success', eaeStatus='Disable', networkAccess='Permitted',
                               bpiStatus='AUTH:authorized, TEK:operational', trafficStatus='Enable')],
        'getCmDocsisWan.asp': [dict(NetworkAccess='Permitted', CmIpLeaseDuration='D: 00 H: 01 M: 00 S: 00',
                                    Configname='PRIVATE', CmIpAddress='PRIVATE')],
        'dsinfo.asp': [dict(portId='1', channelId='8', frequency='615000000', modulation='2',
                            signalStrength='-3.50', snr='38.983', dsoctets='567899',
                            correcteds='7', uncorrect='26')],
        'usinfo.asp': [dict(portId='2', channelId='5', frequency='21100000', bandwidth='3200000',
                            modtype='64QAM', scdmaMode='ATDMA', signalStrength='42.010')],
        'dsofdminfo.asp': [dict(receive='0', ffttype='4K', Subcarr0freqFreq=' 275600000',
                                plclock='YES', ncplock='YES', mdc1lock='NO', plcpower='8.5', SNR='41',
                                dsoctets='1234567', correcteds='12345', uncorrect='3')],
        'usofdminfo.asp': [dict(uschindex='0', state='   OPERATE', frequency='42000000', digAtten=' 0.1295',
                                digAttenBo=' 8.7329', channelBw=' 39.2000', repPower=' 52.1417',
                                repPower1_6=' 38.25', fftVal='2K'),
                           dict(uschindex='1', state=' DISABLED', fftVal='2K', repPower='0')],
        'getLinkStatus.asp': [dict(LinkStatus='Up', LinkSpeed='1000Mbps', LinkDuplex='Full')],
        'status_log.asp': [dict(index=1, time='01/01/70 00:01:09', type='90000006', priority='notice',
                                event='CM Reboot Reason : POWER_ON;CM-MAC=PRIVATE;CMTS-MAC=PRIVATE;')],
        'getSpectrumRtData.asp?callback=hitron': {'rtdata': [
            dict(t='23:59:45', ps=[dict(f=615, p=-2, m=37)]),
            dict(t='23:59:59', ps=[dict(f=615, p=-3, m=38.61)])]},
    }


class Polls(unittest.TestCase):
    def setUp(self):
        self.data = pages()
        self.modem = Mock()
        self.modem.read.side_effect = self.data.__getitem__
        self.collector = exporter.Collector(self.modem)

    def poll(self):
        with redirect_stdout(io.StringIO()) as out:
            self.collector.poll()
        self.logs = [json.loads(line) for line in out.getvalue().splitlines()]
        return self.collector.render()

    def test_poll_and_cache(self):
        text = self.poll()
        for line in [
            'hitron_collection_success 1', 'hitron_system_uptime_seconds 1326',
            'hitron_docsis_lease_duration_seconds 3600', 'hitron_info{firmware="7.3.5.3.1b6",hardware="1A",model="CODA"} 1',
            'hitron_provisioning_success{stage="registration"} 1', 'hitron_bpi_authorized 1',
            'hitron_ethernet_speed_bytes_per_second{port="1"} 125000000.0',
            'hitron_downstream_power_dbmv{channel="8",port="1"} -3.5',
            'hitron_downstream_uncorrectable_total{channel="8",port="1"} 26',
            'hitron_upstream_power_dbmv{channel="5",port="2"} 42.01',
            'hitron_ofdm_locked{component="mdc1",receiver="0"} 0',
            'hitron_ofdma_operating{index="1"} 0', 'hitron_ofdma_reported_power{index="0"} 52.1417',
            'hitron_spectrum_frame_age_seconds 4', 'hitron_spectrum_mer_db{frequency_mhz="615"} 38.61',
        ]:
            self.assertIn(line, text.splitlines())
        for forbidden in ['PRIVATE', 'TODO', 'hitron_wan_packets', 'hitron_login', 'hitron_interface_uptime',
                          'hitron_ofdma_reported_power{index="1"}', 'POWER_ON']:
            self.assertNotIn(forbidden, text)
        self.assertEqual(self.collector.render(), text)
        self.assertCountEqual([c.args[0] for c in self.modem.read.call_args_list], self.data.keys())
        self.assertEqual(exporter.duration('1 day 03h:02m:01s'), 97321)

    def test_partial_failure_recovery_and_worker_expiry(self):
        self.poll()
        old = self.collector.last_success
        self.data['dsinfo.asp'] *= 2  # Duplicate series would invalidate the entire Prometheus scrape.
        self.data[exporter.SPECTRUM]['rtdata'][-1]['t'] = '23:50:00'
        text = self.poll()
        self.assertIn('hitron_collection_success 0', text)
        self.assertIn('hitron_source_success{source="spectrum"} 0', text)
        self.assertNotIn('hitron_downstream_power', text)
        self.assertNotIn('hitron_spectrum_mer', text)
        self.assertIn('hitron_upstream_power', text)
        self.assertEqual(self.collector.last_success, old)
        self.data.update(pages())
        self.assertIn('hitron_collection_success 1', self.poll())
        self.modem.read.side_effect = TimeoutError('PRIVATE')
        self.assertNotIn('hitron_upstream_power', self.poll())
        self.assertNotIn('PRIVATE', str(self.logs))
        self.assertTrue(self.collector.healthy())
        self.modem.read.side_effect = self.data.__getitem__
        self.poll()
        self.collector.last_finished -= 151
        self.assertNotIn('hitron_system_uptime', self.collector.render())
        self.assertTrue(self.collector.healthy())
        self.collector.last_finished -= 30
        self.assertFalse(self.collector.healthy())

    def test_down_and_empty_are_measurements(self):
        self.data['getLinkStatus.asp'] = [dict(LinkStatus='Down')]
        self.data['getCMInit.asp'][0]['registration'] = 'In Progress'
        self.data['getCmDocsisWan.asp'] = [dict(NetworkAccess='Not Permitted')]
        self.data['dsofdminfo.asp'] = [dict(receive='0', plclock='NO', ncplock='NO', mdc1lock='NO')]
        self.data['dsinfo.asp'] = []
        self.data['status_log.asp'] = []
        text = self.poll()
        self.assertIn('hitron_collection_success 1', text)
        self.assertIn('hitron_ethernet_up{port="1"} 0', text)
        self.assertNotIn('hitron_ethernet_speed', text)
        self.assertIn('hitron_provisioning_success{stage="registration"} 0', text)
        self.assertIn('hitron_downstream_channels 0', text)
        self.assertIn('hitron_docsis_access_permitted 0', text)
        self.assertIn('hitron_ofdm_locked{component="plc",receiver="0"} 0', text)
        self.assertNotIn('hitron_ofdm_snr_db', text)
        self.assertIn('hitron_event_log_size 0', text)

    def test_log_rotation_repeats_baseline_and_redaction(self):
        rows = self.data['status_log.asp']
        self.assertIn('hitron_events_observed_total{priority="notice"} 0', self.poll())
        self.assertTrue(self.logs[0]['baseline'])
        self.assertEqual(self.logs[0]['modem_time'], '01/01/70 00:01:09')
        self.assertEqual(self.logs[0]['message'], 'CM Reboot Reason : POWER_ON')
        rows[0]['index'] = 3
        self.data['status_log.asp'] = 'PRIVATE'
        self.assertIn('hitron_source_success{source="events"} 0', self.poll())
        self.data['status_log.asp'] = rows
        new = dict(index=1, time='12/12/26 20:10:00', type='84000500', priority='critical',
                   event='Sync lost 00:11:22:aa:bb:cc 192.0.2.1 2001:db8::1 via config file PRIVATE.cm')
        rows[:0] = [new, dict(new, index=2)]
        text = self.poll()
        self.assertEqual(len(self.logs), 1)
        self.assertFalse(self.logs[0]['baseline'])
        self.assertEqual(self.logs[0]['occurrences'], 2)
        for private in ['PRIVATE', '00:11:22', '192.0.2', '2001:db8']:
            self.assertNotIn(private, str(self.logs))
        self.assertIn('hitron_events_observed_total{priority="critical"} 2', text)
        self.assertIn('hitron_event_log_entries{code="84000500",priority="critical"} 2', text)
        rows.pop()
        self.poll()
        self.assertEqual(self.logs, [])

    def test_malformed_readings(self):
        for field, value in [('correcteds', -1), ('uncorrect', '0.1'), ('snr', True), ('signalStrength', 'NaN')]:
            with self.subTest(field=field):
                self.data['dsinfo.asp'] = [dict(pages()['dsinfo.asp'][0], **{field: value})]
                self.assertNotIn('hitron_downstream_power_dbmv', self.poll())


class Transport(unittest.TestCase):
    def test_read_only_http_and_strict_jsonp(self):
        responses = {'/data/' + key: json.dumps(row) for key, row in pages().items()}
        rt = '/data/' + exporter.SPECTRUM
        responses[rt] = 'hitron(' + responses[rt] + ')\n'
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append((self.path, self.headers.get('Authorization'), self.headers.get('Cookie')))
                if self.path == '/data/redirect':
                    self.send_response(302)
                    self.send_header('Location', '/data/redirected')
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header('Set-Cookie', 'session=unused; Path=/')
                self.end_headers()
                self.wfile.write(responses.get(self.path, 'invalid').encode())

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                modem = exporter.Modem(f'http://127.0.0.1:{server.server_port}')
                collector = exporter.Collector(modem)
                with redirect_stdout(io.StringIO()):
                    collector.poll()
                self.assertIn('hitron_collection_success 1', collector.render())
                self.assertCountEqual(requests, [(path, None, None) for path in responses])
                with self.assertRaises(urllib.error.HTTPError):
                    modem.read('redirect')
                self.assertEqual(requests[-1][0], '/data/redirect')
                for raw in ('other({})', 'hitron({});other({})', '<html>Error</html>', 'x' * 262145):
                    responses[rt] = raw
                    with self.subTest(raw=raw[:30]), self.assertRaises(ValueError):
                        modem.read(exporter.SPECTRUM)
            finally:
                server.shutdown()
                worker.join()

    def test_rendered_wiring(self):
        rendered = subprocess.check_output(['kustomize', 'build', str(ROOT)], text=True)
        self.assertNotIn('modem-login-v1', rendered)
        docs = list(yaml.safe_load_all(rendered))
        dep = next(x for x in docs if x['kind'] == 'Deployment' and x['metadata']['name'] == 'modem-exporter')
        pod = dep['spec']['template']['spec']
        self.assertFalse(pod['automountServiceAccountToken'])
        self.assertTrue(pod['containers'][0]['securityContext']['readOnlyRootFilesystem'])
        self.assertFalse(any('secret' in v for v in pod['volumes']))
        cmname = next(v for v in pod['volumes'] if v['name'] == 'config')['configMap']['name']
        cm = next(x for x in docs if x['kind'] == 'ConfigMap' and x['metadata']['name'] == cmname)
        for script in ['exporter.py', 'events.py']:
            self.assertEqual(cm['data'][script], (ROOT / 'modem' / script).read_text())


if __name__ == '__main__':
    unittest.main()
