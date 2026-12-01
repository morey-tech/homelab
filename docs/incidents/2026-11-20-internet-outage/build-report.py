#!/usr/bin/env python3
"""Rebuild CSV, summary, charts and PDF from saved evidence without network access.

Requires matplotlib and reportlab. All paths are relative to this script.
"""
import csv
import json
import math
from bisect import bisect_right
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use('Agg')
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import CondPageBreak, Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parent
META = json.loads((ROOT / 'metadata.json').read_text())
TZ = ZoneInfo(META['display_timezone'])
TARGETS = ['cloudflare', 'google', 'quad9', 'pfsense']


def stamp(value):
    return datetime.fromisoformat(value).timestamp()


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z') if t is not None else ''


def local(t):
    return datetime.fromtimestamp(t, TZ)


START = stamp(META['raw_window_utc']['start_exclusive'])
END = stamp(META['raw_window_utc']['end_inclusive'])
DATA = {}
for group in ['ping', 'services', 'pfsense', 'modem', 'health']:
    payload = json.loads((ROOT / (group + '.json')).read_text())
    assert payload['status'] == 'success' and not payload.get('warnings'), group
    assert payload['data']['resultType'] == 'matrix', group
    DATA[group] = payload['data']['result']
    for s in DATA[group]:
        times = [t for t, _ in s['values']]
        assert times == sorted(set(times)), s['metric']
        assert all(START < t <= END for t in times), s['metric']


def select(group, metric, **labels):
    return [s for s in DATA[group] if s['metric']['__name__'] == metric
            and all(s['metric'].get(k) == v for k, v in labels.items())]


def points(group, metric, **labels):
    matches = select(group, metric, **labels)
    assert len(matches) == 1, (metric, labels, len(matches))
    return [(t, float(v)) for t, v in matches[0]['values']]


class Series:
    def __init__(self, values):
        self.values = values
        self.times = [t for t, _ in values]

    def latest(self, t, max_age=60):
        i = bisect_right(self.times, t) - 1
        if i < 0 or t - self.times[i] > max_age:
            return None, None
        s, v = self.values[i]
        return (s, v) if math.isfinite(v) else (s, None)


def rates(values, scale=1, health=None):
    result = []
    for (pt, pv), (t, v) in zip(values, values[1:]):
        valid = math.isfinite(v) and math.isfinite(pv) and v >= pv and 0 < t - pt <= 90
        if health is not None:
            valid = valid and health.latest(pt)[1] == 1 and health.latest(t)[1] == 1
        result.append((t, (v - pv) * scale / (t - pt) if valid else math.nan))
    return result


loss = {target: points('ping', 'internet:ping_loss:ratio1m', target=target) for target in TARGETS}
wan = {direction: rates(points('pfsense', metric, ifName='ix2'), 8 / 1e6)
       for direction, metric in [('download', 'ifHCInOctets'), ('upload', 'ifHCOutOctets')]}
modem_health = Series(points('modem', 'hitron_collection_success'))
modem_rates = {d: rates(points('modem', 'hitron_wan_packets_total', direction=d), health=modem_health)
               for d in ['receive', 'transmit']}
cpu = {}
for s in select('pfsense', 'hrProcessorLoad'):
    for t, v in s['values']:
        cpu[t] = max(cpu.get(t, 0), float(v))
service_groups = {kind: {s['metric']['target']: Series([(t, float(v)) for t, v in s['values']])
                        for s in select('services', 'probe_success', kind=kind)}
                  for kind in ['dns', 'https']}
assert len(service_groups['dns']) == 2 and len(service_groups['https']) == 10


def failed_services(t, kind):
    samples = [s.latest(t, 20) for s in service_groups[kind].values()]
    return sum(v == 0 for _, v in samples) if all(v is not None for _, v in samples) else None


series = {**{k + '_loss_pct': [(t, v * 100) for t, v in p] for k, p in loss.items()},
          **{k + '_mbps': p for k, p in wan.items()},
          **{'modem_' + k + '_pps': p for k, p in modem_rates.items()},
          'modem_collection_success': modem_health.values,
          'modem_lan_uptime_s': points('modem', 'hitron_interface_uptime_seconds', interface='lan'),
          'modem_wan_uptime_s': points('modem', 'hitron_interface_uptime_seconds', interface='wan'),
          'pfsense_snmp_uptime_s': points('pfsense', 'sysUpTime'),
          'cpu_max_pct': sorted(cpu.items()),
          'wan_link_status': points('pfsense', 'ifOperStatus', ifName='ix2'),
          'ping_scrape_success': points('health', 'up', job='internet_ping')}
for targets in service_groups.values():
    for target, s in targets.items():
        series[target + '_success'] = s.values
indexed = {name: Series(p) for name, p in series.items()}
first = loss['cloudflare'][0][0]
grid = [first + i * 60 for i in range(int((END - first) // 60) + 1)]
rows = []
for t in grid:
    window = next((w['id'] for w in META['dashboard_windows'] if stamp(w['from']) <= t <= stamp(w['to'])), 'context')
    row = {'timestamp_utc': iso(t), 'timestamp_est': local(t).isoformat(), 'window': window}
    for name, s in indexed.items():
        age = 0 if name.endswith('_loss_pct') else 20 if name.endswith('_success') and name not in ['modem_collection_success', 'ping_scrape_success'] else 60
        st, v = s.latest(t, age)
        if name.startswith('modem_') and name != 'modem_collection_success' and modem_health.latest(t)[1] != 1:
            st, v = None, None
        row[name] = v
        row[name + '_source_utc'] = iso(st)
    for kind in service_groups:
        row[kind + '_failed_targets'] = failed_services(t, kind)
    rows.append(row)
with (ROOT / 'minute-correlation.csv').open('w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)


def stats(values, start, end):
    p = [(t, v) for t, v in values if start <= t <= end and math.isfinite(v)]
    return {'observations': len(p), 'mean': sum(v for _, v in p) / len(p) if p else None,
            'min': min((v for _, v in p), default=None), 'max': max((v for _, v in p), default=None)}


summary = {'expected_recorded_minutes': len(grid), 'windows': {}, 'analysis_windows': {}}
for w in META['dashboard_windows']:
    start, end = stamp(w['from']), stamp(w['to'])
    entry = {name: stats(values, start, end) for name, values in series.items()}
    entry['expected_recorded_minutes'] = sum(start <= t <= end for t in grid)
    summary['windows'][w['id']] = entry
for name, window in META['analysis_windows'].items():
    start, end = window['start'], window['end']
    summary['analysis_windows'][name] = {'start_utc': start, 'end_utc': end,
        **{key: stats(series[key], stamp(start), stamp(end)) for key in ['download_mbps', 'upload_mbps', 'cpu_max_pct']}}
summary['full_export_loss'] = {target: stats(p, START, END) for target, p in loss.items()}
(ROOT / 'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False) + '\n')


plt.rcParams.update({'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False})
colors = ['#2672b5', '#e28b20', '#8858a7', '#268663']


def plot(ax, values, label, scale=1, gap=90, **kwargs):
    # NaN breaks prevent a false connecting line over missing observations.
    out = []
    for t, v in values:
        # Only the displayed window and edge samples determine the y-axis scale.
        if not start - 90 <= t <= end + 90:
            continue
        if out and t - out[-1][0] > gap:
            out.append((out[-1][0] + gap / 2, math.nan))
        out.append((t, v * scale))
    ax.plot([local(t) for t, _ in out], [v for _, v in out], label=label, **kwargs)


charts = []
for index, w in enumerate(META['chart_windows'], 1):
    start, end = stamp(w['from']), stamp(w['to'])
    fig, axes = plt.subplots(6, 1, figsize=(8.5, 11), sharex=True, layout='constrained')
    for (target, p), color in zip(loss.items(), colors):
        plot(axes[0], p, target, 100, color=color, linewidth=1.5)
    axes[0].set_ylabel('Ping loss (%)')
    axes[0].set_ylim(-4, 105)
    service_grid = [start + i * 15 for i in range(int((end - start) // 15) + 1)]
    for kind, color in [('dns', colors[0]), ('https', colors[1])]:
        p = [(t, failed_services(t, kind)) for t in service_grid]
        plot(axes[1], [(t, v if v is not None else math.nan) for t, v in p],
             f'{kind.upper()} (of {len(service_groups[kind])})', color=color, drawstyle='steps-post')
    axes[1].set_ylabel('Failed checks')
    axes[1].set_ylim(-0.4, 10.6)
    for (direction, p), color in zip(wan.items(), colors):
        plot(axes[2], p, direction, color=color)
    axes[2].set_ylabel('WAN Mbps')
    axes[2].set_yscale('symlog', linthresh=.01)
    for (direction, p), color in zip(modem_rates.items(), colors):
        plot(axes[3], p, direction, color=color)
    axes[3].set_ylabel('Modem packets/s')
    axes[3].set_yscale('symlog', linthresh=1)
    for interface, style in [('lan', '-'), ('wan', '--')]:
        plot(axes[4], series['modem_' + interface + '_uptime_s'], 'Modem ' + interface.upper(), 1 / 3600, linestyle=style)
    plot(axes[4], series['pfsense_snmp_uptime_s'], 'pfSense SNMP agent', 1 / 3600, color=colors[2])
    axes[4].set_ylabel('Uptime (hours)')
    plot(axes[5], modem_health.values, 'Modem API', color=colors[1], drawstyle='steps-post')
    plot(axes[5], series['ping_scrape_success'], 'Ping exporter scrape', color=colors[0], gap=20, drawstyle='steps-post')
    plot(axes[5], [(t, float(v == 1)) for t, v in series['wan_link_status']],
         'WAN Ethernet up', color=colors[3], drawstyle='steps-post')
    axes[5].set_ylabel('Health / link up')
    axes[5].set_yticks([0, 1])
    axes[5].set_ylim(-.08, 1.15)
    for ax in axes:
        shade = META['chart_shading']
        ax.axvspan(local(stamp(shade['outage_start'])), local(stamp(shade['outage_end'])), color='#d84c48', alpha=.12)
        ax.axvspan(local(stamp(shade['outage_end'])), local(stamp(shade['ping_tail_end'])), color='#e9ad35', alpha=.18)
        ax.grid(alpha=.2)
        ax.legend(loc='upper right', ncol=4 if ax == axes[0] else 3, fontsize=8)
        ax.set_xlim(local(start), local(end))
    if index == 2:
        reset = local(stamp(META['chart_shading']['approximate_modem_reset']))
        axes[4].axvline(reset, color='#555555', linestyle=':', linewidth=1)
        axes[4].text(reset, .45, '  Approx. modem reset\n  action unknown',
                     transform=axes[4].get_xaxis_transform(), fontsize=8)
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter('%m-%d\n%H:%M' if w['date_ticks'] else '%H:%M', tz=TZ))
    axes[-1].set_xlabel(w['axis_label'])
    caption = 'Red: approximate shared Internet interruption'
    caption += '\nAmber: services recovered; ping collector restart / recording warm-up'
    fig.suptitle(f"{w['title']} | 20 November 2026\n{caption}", fontsize=12)
    path = ROOT / w['output']
    fig.savefig(path, dpi=150)
    plt.close(fig)
    charts.append(path)

styles = getSampleStyleSheet()
styles['BodyText'].fontSize = 9
styles['BodyText'].leading = 12
styles['Heading2'].fontSize = 11
styles['Heading2'].spaceBefore = 8
story = []
for i, block in enumerate((ROOT / 'analysis.txt').read_text().strip().split('\n\n')):
    if i == 0:
        story.append(Paragraph(escape(block), styles['Title']))
        continue
    heading, body = block.split('\n', 1)
    if heading == 'Local network and modem evidence':
        story.append(CondPageBreak(650))
    story.append(Paragraph(escape(heading), styles['Heading2']))
    for paragraph in body.split('\n'):
        story.append(Paragraph(escape(paragraph), styles['BodyText']))
        story.append(Spacer(1, 3))
for path in charts:
    story.extend([PageBreak(), Image(str(path), width=511, height=511 * 11 / 8.5)])


def footer(canvas, doc):
    canvas.setFont('Helvetica', 8)
    canvas.drawString(42, 25, 'TekSavvy incident | 20 November 2026 | EST unless marked UTC')
    canvas.drawRightString(A4[0] - 42, 25, str(doc.page))


SimpleDocTemplate(str(ROOT / 'outage-correlation.pdf'), pagesize=A4, rightMargin=42,
                  leftMargin=42, topMargin=36, bottomMargin=42,
                  title='TekSavvy Internet outage on 20 November 2026').build(
                      story, onFirstPage=footer, onLaterPages=footer)
print(f'Generated {len(rows)} CSV rows, summary, {len(charts)} charts and PDF.')
