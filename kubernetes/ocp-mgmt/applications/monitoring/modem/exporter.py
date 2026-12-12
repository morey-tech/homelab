"""Read-only Hitron CODA bridge telemetry. Scrapes only read the last poll."""
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
import re
import threading
import time
import urllib.parse
import urllib.request

import events

SPECTRUM = 'getSpectrumRtData.asp?callback=hitron'
MAX_BYTES = 256 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Modem:
    def __init__(self, base):
        self.base = base.rstrip('/')
        parsed = urllib.parse.urlsplit(self.base)
        if (parsed.scheme != 'http' or not parsed.hostname or parsed.username is not None
                or parsed.query or parsed.fragment or parsed.path):
            raise ValueError('Invalid modem base URL')
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def read(self, path):
        with self.opener.open(self.base + '/data/' + path, timeout=5) as response:
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError('Oversize response')
        if path == SPECTRUM:
            # Only strip the exact JSONP envelope requested by this client.
            raw = raw.strip().removesuffix(b';')
            if not raw.startswith(b'hitron(') or not raw.endswith(b')'):
                raise ValueError('Invalid spectrum response')
            raw = raw[7:-1]
        return json.loads(raw)


def integer(value):
    if not re.fullmatch(r'[0-9]{1,20}', str(value).strip()):
        raise ValueError('Invalid unsigned integer')
    return int(value)


def number(value):
    if isinstance(value, bool) or not math.isfinite(float(value)):
        raise ValueError('Invalid measurement')
    return float(value)


def token(value):
    value = value.strip()
    if not re.fullmatch(r'[A-Za-z0-9_.+ /()-]{1,48}', value):
        raise ValueError('Invalid device label')
    return value


def binary(value, yes, no):
    value = value.strip().lower()
    if value not in (yes, no):
        raise ValueError('Unknown flag')
    return int(value == yes)


def access_permitted(value):
    if value.strip().lower() in ('not permitted', 'disabled', 'blocked'):
        return 0
    return binary(value, 'permitted', 'denied')


def duration(value):
    # Firmware uses 00h:22m:06s for uptime and D: 00 H: 01 M: 00 S: 00 for the lease.
    match = re.fullmatch(r'(?:(\d+)\s*d(?:ays?)?[\s,:]+)?(\d+)h:(\d+)m:(\d+)s', value.strip(), re.I)
    if not match:
        match = re.fullmatch(r'D:\s*(\d+) H:\s*(\d+) M:\s*(\d+) S:\s*(\d+)', value.strip())
    if not match:
        raise ValueError('Unknown duration')
    days, hours, minutes, seconds = map(int, match.groups('0'))
    if minutes > 59 or seconds > 59:
        raise ValueError('Invalid duration')
    return ((days * 24 + hours) * 60 + minutes) * 60 + seconds


class Metrics:
    """Group samples by family and reject duplicate series before publishing a page."""
    def __init__(self):
        self.families = {}

    def add(self, name, help_text, value, **labels):
        name = 'hitron_' + name
        suffix = ','.join(f'{key}="{val}"' for key, val in sorted(labels.items()))
        series = name + ('{' + suffix + '}' if labels else '')
        _, samples = self.families.setdefault(name, (help_text, {}))
        if series in samples:
            raise ValueError('Duplicate series')
        samples[series] = value

    def render(self):
        lines = []
        for name, (help_text, samples) in self.families.items():
            kind = 'counter' if name.endswith('_total') else 'gauge'
            lines.extend([f'# HELP {name} {help_text}', f'# TYPE {name} {kind}'])
            lines.extend(f'{series} {value}' for series, value in samples.items())
        return ''.join(line + '\n' for line in lines)


def provisioning(rows, add):
    row, = rows
    for stage in ('hwInit', 'findDownstream', 'ranging', 'dhcp', 'timeOfday', 'downloadCfg', 'registration'):
        state = token(row[stage])
        add('provisioning_success', 'Provisioning step reports Success.', int(state == 'Success'), stage=stage)
        add('provisioning_info', 'Device provisioning status.', 1, stage=stage, state=state)
    add('access_permitted', 'Provisioning network access permitted.', access_permitted(row['networkAccess']))
    for key, name in [('trafficStatus', 'traffic_enabled'), ('eaeStatus', 'eae_enabled')]:
        add(name, f'Modem {key} flag.', binary(row[key], 'enable', 'disable'))
    bpi = row['bpiStatus'].lower().replace(' ', '')
    add('bpi_authorized', 'BPI reports authorized.', int('auth:authorized' in bpi))
    add('tek_operational', 'TEK reports operational.', int('tek:operational' in bpi))


def wan(rows, add):
    row, = rows
    permitted = access_permitted(row['NetworkAccess'])
    add('docsis_access_permitted', 'DOCSIS WAN access permitted.', permitted)
    if permitted:
        add('docsis_lease_duration_seconds', 'Cable modem IP lease duration.', duration(row['CmIpLeaseDuration']))


def channels(rows, add, direction):
    add(direction + '_channels', 'Channel rows returned by the modem.', len(rows))
    for row in rows:
        labels = {'port': integer(row['portId']), 'channel': integer(row['channelId'])}
        add(direction + '_frequency_hertz', 'Channel center frequency.', integer(row['frequency']), **labels)
        add(direction + '_power_dbmv', 'Channel power in dBmV.', number(row['signalStrength']), **labels)
        if direction == 'downstream':
            modes = ('16QAM', '64QAM', '256QAM', '1024QAM', '32QAM', '128QAM', 'QPSK')
            code = integer(row['modulation'])
            add('downstream_info', 'Downstream modulation.', 1, **labels,
                modulation=modes[code] if code < len(modes) else 'unknown')
            add('downstream_snr_db', 'Downstream signal to noise ratio in dB.', number(row['snr']), **labels)
            fec(row, add, direction, labels)
        else:
            add('upstream_info', 'Upstream modulation and mode.', 1, **labels,
                modulation=token(row['modtype']), mode=token(row['scdmaMode']))
            add('upstream_bandwidth_hertz', 'Upstream channel bandwidth.', integer(row['bandwidth']), **labels)


def fec(row, add, prefix, labels):
    for field, metric in [('dsoctets', 'octets'), ('correcteds', 'corrected'), ('uncorrect', 'uncorrectable')]:
        add(f'{prefix}_{metric}_total', f'Device {field} counter.', integer(row[field]), **labels)


def ofdm(rows, add):
    add('ofdm_receivers', 'Downstream OFDM receiver rows.', len(rows))
    for row in rows:
        receiver = integer(row['receive'])
        for field in ('plc', 'ncp', 'mdc1'):
            add('ofdm_locked', 'OFDM lock reported by the receiver.',
                binary(row[field + 'lock'], 'yes', 'no'), receiver=receiver, component=field)
        if row['plclock'].strip().lower() == 'no':
            continue
        add('ofdm_info', 'Downstream FFT type.', 1, receiver=receiver, fft=token(row['ffttype']))
        add('ofdm_frequency_hertz', 'Subcarrier zero frequency.', integer(row['Subcarr0freqFreq']), receiver=receiver)
        add('ofdm_power_dbmv', 'PLC power in dBmV.', number(row['plcpower']), receiver=receiver)
        add('ofdm_snr_db', 'OFDM signal to noise ratio in dB.', number(row['SNR']), receiver=receiver)
        fec(row, add, 'ofdm', {'receiver': receiver})


def ofdma(rows, add):
    add('ofdma_channels', 'Upstream OFDMA channel rows including disabled slots.', len(rows))
    for row in rows:
        index = integer(row['uschindex'])
        state = token(row['state'])
        add('ofdma_info', 'OFDMA channel state and FFT size.', 1, index=index, state=state, fft=token(row['fftVal']))
        add('ofdma_operating', 'OFDMA channel reports OPERATE.', int(state == 'OPERATE'), index=index)
        if state == 'DISABLED':
            continue
        add('ofdma_frequency_hertz', 'Subcarrier zero frequency.', integer(row['frequency']), index=index)
        for field, metric in [('digAtten', 'linear_digital_attenuation'), ('digAttenBo', 'digital_attenuation'),
                              ('channelBw', 'bandwidth'), ('repPower', 'reported_power'),
                              ('repPower1_6', 'reported_power_1_6')]:
            add('ofdma_' + metric, f'OFDMA {field} as displayed by firmware.', number(row[field]), index=index)


def ethernet(rows, add):
    if not rows:
        raise ValueError('Missing Ethernet ports')
    for port, row in enumerate(rows, 1):
        up = binary(row['LinkStatus'], 'up', 'down')
        add('ethernet_up', 'LAN Ethernet carrier present.', up, port=port)
        if up:
            speed = re.fullmatch(r'([\d.]+)\s*([MG])bps', row['LinkSpeed'].strip(), re.I)
            if not speed:
                raise ValueError('Unknown Ethernet speed')
            add('ethernet_speed_bytes_per_second', 'Negotiated LAN speed in bytes per second.',
                number(speed[1]) * (1e9 if speed[2].upper() == 'G' else 1e6) / 8, port=port)
            add('ethernet_full_duplex', 'LAN negotiated full duplex.',
                binary(row['LinkDuplex'], 'full', 'half'), port=port)


def spectrum(payload, clock, add):
    # Compare the last frame with the device's own clock, including midnight rollover.
    frame = payload['rtdata'][-1]

    def seconds(value):
        t = datetime.strptime(value, '%H:%M:%S')
        return t.hour * 3600 + t.minute * 60 + t.second

    # The clock request immediately precedes the monitor request.
    age = (seconds(clock.split()[-1]) - seconds(frame['t']) + 43200) % 86400 - 43200
    if not -15 <= age < 150 or not frame['ps'] or len(frame['ps']) > 64:
        raise ValueError('Stale or empty spectrum')
    add('spectrum_frame_age_seconds', 'Age relative to the modem clock at collection.', max(age, 0))
    for point in frame['ps']:
        freq = integer(point['f'])
        add('spectrum_power_dbmv', 'Latest monitor power in dBmV.', number(point['p']), frequency_mhz=freq)
        add('spectrum_mer_db', 'Latest modulation error ratio in dB.', number(point['m']), frequency_mhz=freq)


SOURCES = {
    'system': 'getSysInfo.asp',
    'spectrum': SPECTRUM,
    'provisioning': 'getCMInit.asp',
    'wan': 'getCmDocsisWan.asp',
    'ethernet': 'getLinkStatus.asp',
    'events': 'status_log.asp',
    'downstream': 'dsinfo.asp',
    'upstream': 'usinfo.asp',
    'ofdm': 'dsofdminfo.asp',
    'ofdma': 'usofdminfo.asp',
}


class Collector:
    def __init__(self, modem):
        self.modem = modem
        self.log = events.EventLog()
        self.lock = threading.Lock()
        self.pages = {}
        self.source_times = {}
        self.last_success = 0
        self.last_finished = time.monotonic()
        self.errors = 0
        self.duration = 0

    def poll(self):
        start = time.monotonic()
        pages = {}
        times = {}
        clock = None
        for source, path in SOURCES.items():
            metrics = Metrics()
            try:
                data = self.modem.read(path)
                if source == 'spectrum':
                    spectrum(data, clock, metrics.add)
                else:
                    if not isinstance(data, list) or len(data) > 512:
                        raise ValueError('Invalid status table')
                    if source == 'system':
                        row, = data
                        clock = row['systemTime']
                        metrics.add('system_uptime_seconds', 'Firmware system uptime.', duration(row['systemUptime']))
                        model = self.modem.read('system_model.asp')
                        metrics.add('info', 'Model, hardware revision and firmware.', 1,
                                    model=token(model['modelName']), hardware=token(row['hwVersion']),
                                    firmware=token(row['swVersion']))
                    elif source in ('downstream', 'upstream'):
                        channels(data, metrics.add, source)
                    elif source == 'events':
                        self.log.collect(data, metrics.add)
                    else:
                        parser = {'provisioning': provisioning, 'ethernet': ethernet,
                                  'wan': wan, 'ofdm': ofdm, 'ofdma': ofdma}[source]
                        parser(data, metrics.add)
                pages[source] = metrics.render()
                times[source] = time.time()
            except Exception as error:
                # A single inaccessible table must not hide the other diagnostics.
                # Never log exception strings, response bodies or device identifiers.
                print(json.dumps(dict(source='hitron_poll', page=source,
                                      error=type(error).__name__)), flush=True)
        with self.lock:
            self.pages = pages
            self.source_times.update(times)
            if len(pages) == len(SOURCES):
                self.last_success = time.time()
            else:
                self.errors += 1
            self.last_finished = time.monotonic()
            self.duration = self.last_finished - start

    def render(self):
        with self.lock:
            pages = {k: v for k, v in self.pages.items() if time.time() - self.source_times[k] < 150}
            if time.monotonic() - self.last_finished >= 150:
                pages = {}
            health = Metrics()
            health.add('collection_success', 'All sources succeeded and are fresh.', int(len(pages) == len(SOURCES)))
            health.add('last_success_timestamp_seconds', 'Last complete poll in Unix seconds or zero.', self.last_success)
            health.add('collection_duration_seconds', 'Duration of the last completed poll.', self.duration)
            health.add('collection_errors_total', 'Polls with one or more failed sources.', self.errors)
            for source in SOURCES:
                health.add('source_success', 'Latest source poll succeeded and is fresh.',
                           int(source in pages), source=source)
                health.add('source_last_success_timestamp_seconds', 'Last valid source poll in Unix seconds or zero.',
                           self.source_times.get(source, 0), source=source)
            return health.render() + ''.join(pages.values())

    def healthy(self):
        with self.lock:
            return time.monotonic() - self.last_finished < 180


def handler(collector):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/metrics':
                body = collector.render().encode()
                code, content_type = 200, 'text/plain; version=0.0.4; charset=utf-8'
            elif self.path == '/healthz':
                code = 200 if collector.healthy() else 503
                body, content_type = b'collector\n', 'text/plain'
            else:
                code, body, content_type = 404, b'not found\n', 'text/plain'
            self.send_response(code)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    return Handler


def main():
    collector = Collector(Modem(os.environ.get('MODEM_URL', 'http://192.168.100.1')))

    def poll_forever():
        while True:
            start = time.monotonic()
            collector.poll()
            time.sleep(max(1, 60 - (time.monotonic() - start)))

    threading.Thread(target=poll_forever, daemon=True).start()
    ThreadingHTTPServer(('0.0.0.0', 9780), handler(collector)).serve_forever()


if __name__ == '__main__':
    main()
