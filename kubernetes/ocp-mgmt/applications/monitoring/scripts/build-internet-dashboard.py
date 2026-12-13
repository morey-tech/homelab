#!/usr/bin/env python3
"""Build Internet Quality using the infrastructure store and guarded rules."""
import copy
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'modem'))
from polling import max_age

DS = {'type': 'prometheus', 'uid': 'infrastructure'}


def build():
    panels = []

    def panel(title, expressions, unit, description, *, height=7, kind='timeseries', maximum=None):
        index = len(panels)
        defaults = {'unit': unit, 'min': 0, 'noValue': 'Unknown',
                    'custom': {'drawStyle': 'line', 'lineWidth': 1, 'fillOpacity': 0,
                               'spanNulls': False, 'showPoints': 'never'}}
        if maximum is not None:
            defaults['max'] = maximum
        result = {'id': index + 1, 'title': title, 'type': kind, 'datasource': DS,
                  'description': description,
                  'gridPos': {'x': 12 * (index % 2), 'y': 7 * (index // 2), 'w': 12, 'h': height},
                  'fieldConfig': {'defaults': defaults, 'overrides': []},
                  'targets': [{'refId': chr(65 + n), 'expr': expr, 'legendFormat': legend,
                               'datasource': DS, 'range': True, 'instant': False, 'interval': '1m'}
                              for n, (expr, legend) in enumerate(expressions)],
                  'options': {'legend': {'displayMode': 'table', 'placement': 'bottom',
                                         'calcs': ['lastNotNull', 'max']},
                              'tooltip': {'mode': 'multi', 'sort': 'desc'}}}
        panels.append(result)
        return result

    loss = 'internet:ping_loss:ratio1m'
    service = 'internet:service_success:ratio1m'
    panel('Packet loss — one minute', [(f'100 * {loss}', '{{target}}')], 'percent',
          'Estimated ICMP round-trip loss from sent/received counter rates. One ping/s per target. '
          'Local socket errors, stopped sending, restarts and missing scrapes are unknown. '
          'Late replies can cross window boundaries; loss is clamped to 0–100%.', maximum=100)
    panel('Packet loss — five minutes', [('100 * internet:ping_loss:ratio5m', '{{target}}')], 'percent',
          'Mean of five complete one-minute observations; a missing minute creates a gap.', maximum=100)
    for quantile in ['p50', 'p95']:
        panel(f'Round-trip latency — {quantile}',
              [(f'internet:ping_rtt_seconds:{quantile}_5m', '{{target}}')], 's',
              'Histogram estimate over five minutes, for replies received only. Lost packets have no latency. '
              'The local pfSense baseline includes the pod and cluster network path.')
    panel('DNS / HTTPS success — one minute', [(f'100 * {service}', '{{target}}')], 'percent',
          'Four probes/minute. A valid failed probe is 0%; failed collection is unknown. '
          'HTTPS also depends on cluster DNS, TLS and the remote application.', maximum=100)
    panel('DNS / HTTPS duration', [(
          'probe_duration_seconds{job="internet_services"} '
          'and (up{job="internet_services"} == 1) '
          'and (time() - timestamp(probe_duration_seconds{job="internet_services"}) < 30)', '{{target}}')], 's',
          'Whole probe duration including failed-probe timeouts. This is not ICMP round-trip latency.')
    panel('Loss by minute', [(f'({loss} >= bool 0.05) + ({loss} >= bool 0.99)', '{{target}}')], 'short',
          '0: below 5% loss; 1: at least 5%; 2: at least 99%. Gaps are unknown, not healthy.', kind='state-timeline', maximum=2)
    state = panels[-1]
    state['fieldConfig']['defaults']['mappings'] = [{'type': 'value', 'options': {
        '0': {'text': '<5% loss', 'color': 'green'}, '1': {'text': 'Degraded ≥5%', 'color': 'orange'},
        '2': {'text': 'Unreachable ≥99%', 'color': 'red'}}}]
    state['options'] = {'mergeValues': True, 'showValue': 'never', 'rowHeight': 0.8,
                        'legend': {'displayMode': 'list', 'placement': 'bottom'}, 'tooltip': {'mode': 'single'}}
    panel('Valid measurement coverage — rolling 24 hours', [
        (f'100 * count_over_time({loss}[24h]) / 1440', '{{target}} ping'),
        (f'100 * count_over_time({service}[24h]) / 1440', '{{target}}'),
    ], 'percent', 'Valid one-minute observations divided by 1440 expected minutes. '
       'Starts below 100% during the first day. A missing series is unknown. '
       'Interpret every daily statistic alongside coverage.', maximum=100)
    panel('Mean loss — rolling 24 hours', [(f'100 * avg_over_time({loss}[24h])', '{{target}}')], 'percent',
          'Mean one-minute packet loss over observed minutes only; does not impute missing data.', maximum=100)
    panel('DNS / HTTPS success — rolling 24 hours', [(f'100 * avg_over_time({service}[24h])', '{{target}}')], 'percent',
          'Successful scheduled probes during observed minutes only; compare with measurement coverage.', maximum=100)

    # Reuse the existing tested interface query, narrowed to the documented WAN.
    spec = importlib.util.spec_from_file_location('pfsense', ROOT / 'scripts/build-pfsense-dashboard.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.PHYSICAL = "ix2"
    source = module.build()
    for direction, title in [('transmit', 'WAN upload'), ('receive', 'WAN download')]:
        original = next(p for p in source['panels'] if p['title'] == f'Physical interface {direction}')
        p = panel(title, [], 'bps', 'Existing pfSense ix2 WAN counters, five-minute average. '
                  'Compare with loss and latency to identify possible link saturation.')
        p['targets'] = copy.deepcopy(original['targets'])

    p = panel('DNS / HTTPS reachability by target', [
        (f'({service} == bool 1) + ({service} > bool 0)', '{{target}}'),
    ], 'short', 'Compare concurrent failures across targets and with the LAN/ping baseline. '
       '0: all probes failed; 1: some failed; 2: all succeeded. Missing collection remains a gap. '
       'Targets sharing a provider are not independent votes: Google/YouTube, Amazon/AWS, '
       'Quay/Red Hat, and the two Plex endpoints may share infrastructure. '
       'Registry authentication challenges and expected AWS API errors count as reachable.',
       kind='state-timeline', maximum=2)
    p['gridPos'].update(w=24, h=12)
    p['fieldConfig']['defaults']['mappings'] = [{'type': 'value', 'options': {
        '0': {'text': 'Probe failed', 'color': 'red'}, '1': {'text': 'Intermittent', 'color': 'orange'},
        '2': {'text': 'Reachable', 'color': 'green'}}}]
    p['options'] = {'mergeValues': True, 'showValue': 'never', 'rowHeight': 0.8,
                    'legend': {'displayMode': 'list', 'placement': 'bottom'}, 'tooltip': {'mode': 'single'}}

    # Keep panel 13 for the full-width service timeline. Match power to WAN direction.
    service_timeline = p

    def fresh(metric, job='modem', instance='hitron', extra=''):
        selector = f'{metric}{{job="{job}",instance="{instance}"{extra}}}'
        return f'({selector} and (time() - timestamp({selector}) < 90))'

    modem_up = fresh('up')
    pf_up = fresh('up', 'pfsense', 'pfsense')

    def scraped(expr):
        return f'({expr}) and on(job, instance) ({modem_up} == 1)'

    def observed(source, metric, *, increase=False):
        # Each page can fail independently, especially during an outage.
        selector = f',source="{source}"'
        success = fresh('hitron_source_success', extra=selector)
        last = fresh('hitron_source_last_success_timestamp_seconds', extra=selector)
        current = fresh('hitron_' + metric)
        if increase:
            current = (f'increase(hitron_{metric}{{job="modem",instance="hitron"}}[5m]) '
                       f'and {current}')
        return scraped(f'({current}) and on(job, instance) ({success} == 1) '
                       f'and on(job, instance) (time() - {last} < {max_age(source)})')

    def modem_panel(title, expressions, unit, description, *, signed=False, **kwargs):
        p = panel(title, expressions, unit, description, **kwargs)
        index = len(panels) - 14
        p['gridPos'].update(x=12 * (index % 2), y=42 + 7 * (index // 2))
        if signed:
            del p['fieldConfig']['defaults']['min']
        p['options']['legend']['calcs'] = ['last', 'max']
        return p

    def status(title, expressions, description, off, on):
        p = modem_panel(title, expressions, 'short', description, kind='state-timeline', maximum=1)
        p['fieldConfig']['defaults']['mappings'] = [{'type': 'value', 'options': {
            '0': {'text': off, 'color': 'orange'}, '1': {'text': on, 'color': 'green'}}}]
        p['options'] = {'mergeValues': True, 'showValue': 'never', 'rowHeight': 0.8,
                        'legend': {'displayMode': 'list', 'placement': 'bottom'},
                        'tooltip': {'mode': 'single'}}

    modem_panel('Upstream power', [(observed('upstream', 'upstream_power_dbmv'), 'US {{channel}}')],
                'suffix:dBmV', 'Transmit power on each ATDMA channel. OFDMA reports separate values.', signed=True)
    modem_panel('Downstream power', [
        (observed('downstream', 'downstream_power_dbmv'), 'DS {{channel}}'),
        (observed('ofdm', 'ofdm_power_dbmv'), 'OFDM {{receiver}} PLC'),
    ], 'suffix:dBmV', 'Receive power by downstream channel and OFDM PLC.', signed=True)
    modem_panel('Modem / pfSense uptime', [
        (observed('system', 'system_uptime_seconds'), 'Hitron system uptime'),
        (f'{fresh("sysUpTime", "pfsense", "pfsense")} and on(job, instance) ({pf_up} == 1)',
         'pfSense SNMP agent uptime'),
    ], 's', 'Compare system uptime on the modem with SNMP agent uptime on pfSense. '
       'Restarting the SNMP agent can reset its uptime independently of the firewall.')
    status('Modem / pfSense collection health', [
        (pf_up, 'pfSense SNMP scrape'), (modem_up, 'Modem exporter scrape'),
        (scraped(fresh('hitron_collection_success')), 'All sources fresh'),
        (scraped(fresh('hitron_source_success')), 'Page · {{source}}'),
    ], 'The exporter stays up during retry delays. Page readings expire on their own schedules. '
       'Compare management failures with public ping, DNS and HTTPS.',
       'Failed', 'Successful')
    modem_panel('Modem API collection duration', [
        (scraped(fresh('hitron_collection_duration_seconds')), 'Poll duration'),
    ], 's', 'Duration of the last poll including the 1.5-second gaps between requests.')
    recent = fresh('hitron_last_success_timestamp_seconds')
    modem_panel('Modem last successful collection age', [
        (scraped(f'time() - ({recent} > 0)'), 'Last poll with all sources fresh'),
        (scraped(fresh('hitron_poll_backoff_seconds')), 'Modem retry interval'),
    ], 's', 'Age increases while any source fails. The retry interval is zero during normal polling '
       'and reaches 15 minutes during sustained connection failures.')
    modem_panel('Modem collection errors', [
        (scraped('increase(hitron_collection_errors_total{job="modem",instance="hitron"}[5m]) '
                 f'and {fresh("hitron_collection_errors_total")}'), 'Failed polls / 5m'),
        (scraped('increase(hitron_request_errors_total{job="modem",instance="hitron"}[5m]) '
                 f'and {fresh("hitron_request_errors_total")}'), '{{reason}} / 5m'),
    ], 'short', 'Estimated failed polls and failed requests by reason over five minutes. '
       'A poll can include multiple errors. Quiet minutes during backoff add no failures.')
    info = modem_panel('Modem model and firmware', [(observed('model', 'info'),
                        '{{model}} · HW {{hardware}} · FW {{firmware}}')], 'short',
                       'Model, hardware revision and software version refreshed hourly.', kind='stat')
    info['targets'][0].update(instant=True, range=False)
    info['options'] = {'reduceOptions': {'calcs': ['last'], 'fields': '', 'values': False},
                       'textMode': 'name', 'colorMode': 'none', 'graphMode': 'none'}

    status('DOCSIS provisioning', [
        (observed('provisioning', 'provisioning_success'), '{{stage}}'),
        (observed('provisioning', 'traffic_enabled'), 'Traffic enabled'),
        (observed('wan', 'docsis_access_permitted'), 'Network access permitted'),
        (observed('provisioning', 'bpi_authorized'), 'BPI authorized'),
        (observed('provisioning', 'tek_operational'), 'TEK operational'),
    ], 'Boot, registration and access stages. Check hitron_provisioning_info for reported states.',
       'Incomplete', 'Ready')
    status('OFDM locks and OFDMA operation', [
        (observed('ofdm', 'ofdm_locked'), 'DS {{receiver}} · {{component}}'),
        (observed('ofdma', 'ofdma_operating'), 'US {{index}} · operating'),
    ], 'An unused OFDMA slot can remain disabled on a healthy connection.', 'Inactive', 'Active')
    modem_panel('OFDMA reported power', [
        (observed('ofdma', 'ofdma_reported_power'), 'Index {{index}} · rep power'),
        (observed('ofdma', 'ofdma_reported_power_1_6'), 'Index {{index}} · rep power1_6'),
    ], 'short', 'Firmware values for enabled channels. The device does not label these units.', signed=True)
    modem_panel('Downstream signal to noise ratio', [
        (observed('downstream', 'downstream_snr_db'), 'DS {{channel}}'),
        (observed('ofdm', 'ofdm_snr_db'), 'OFDM {{receiver}}'),
    ], 'dB', 'SNR by downstream channel and OFDM receiver.', signed=True)
    for counter in ['corrected', 'uncorrectable']:
        modem_panel(f'Downstream {counter} errors', [
            (observed('downstream', f'downstream_{counter}_total', increase=True), 'DS {{channel}}'),
            (observed('ofdm', f'ofdm_{counter}_total', increase=True), 'OFDM {{receiver}}'),
        ], 'short', 'Estimated FEC counter increase over five minutes from two-minute channel readings. '
           'Compare changes within each channel.')
    for metric, title, unit in [('power_dbmv', 'Spectrum power', 'suffix:dBmV'),
                                ('mer_db', 'Spectrum modulation error ratio', 'dB')]:
        modem_panel(title, [(observed('spectrum', 'spectrum_' + metric), '{{frequency_mhz}} MHz')],
                    unit, 'Latest monitor frame sampled every five minutes. Frequencies are in MHz.', signed=True)
    modem_panel('New DOCSIS events', [
        (observed('events', 'events_observed_total', increase=True), '{{priority}}'),
    ], 'short', 'Estimated increases over five minutes by priority. Excludes the initial log on each exporter start.')
    modem_panel('DOCSIS event log contents', [
        (observed('events', 'event_log_entries'), '{{priority}} · {{code}}'),
    ], 'short', 'Number of matching entries in the modem buffer. Entries can predate installation.')
    status('Modem Ethernet link', [
        (observed('ethernet', 'ethernet_up'), 'Port {{port}} · link'),
        (observed('ethernet', 'ethernet_full_duplex'), 'Port {{port}} · full duplex'),
    ], 'Physical Ethernet connection between the modem and router.', 'No', 'Yes')
    modem_panel('Modem Ethernet speed', [
        ('8 * (' + observed('ethernet', 'ethernet_speed_bytes_per_second') + ')', 'Port {{port}}'),
    ], 'bps', 'Negotiated Ethernet speed. Use the pfSense WAN graphs for traffic.')
    service_timeline['gridPos']['y'] = max(p['gridPos']['y'] + p['gridPos']['h'] for p in panels)
    panels.sort(key=lambda p: (p['gridPos']['y'], p['gridPos']['x']))

    return {'uid': 'internet-quality', 'title': 'Internet Quality', 'schemaVersion': 39,
            'version': 1, 'editable': False, 'tags': ['homelab', 'infrastructure', 'internet'],
            'description': 'IPv4 quality from ocp-mgmt. Local baseline, independent external targets, '
                           'DNS/HTTPS checks, pfSense WAN traffic and Hitron modem telemetry. Unknown monitoring intervals remain gaps.',
            'timezone': 'utc', 'refresh': '30s', 'time': {'from': 'now-6h', 'to': 'now'},
            'graphTooltip': 1, 'panels': panels, 'templating': {'list': []},
            'links': [{'title': 'Homelab dashboards', 'type': 'dashboards', 'tags': ['homelab'],
                       'asDropdown': True, 'includeVars': False, 'keepTime': True}]}


if __name__ == '__main__':
    (ROOT / 'dashboards/internet.json').write_text(json.dumps(build(), indent=2) + '\n')
