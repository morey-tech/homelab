"""Emit redacted DOCSIS events to the OpenShift container log."""
from collections import Counter
from datetime import datetime, timezone
import json
import re

PRIORITIES = ('emergency', 'alert', 'critical', 'error', 'warning', 'notice', 'info', 'debug', 'unknown')


def event(row):
    stamp = row['time'].strip()
    # The modem can boot with an unset clock. Keep device time as supplied.
    if not re.fullmatch(r'\d{2}/\d{2}/\d{2,4} \d{2}:\d{2}:\d{2}|Time Not Established', stamp, re.I):
        stamp = 'unknown'
    code = str(row['type']).strip()
    if not re.fullmatch(r'[0-9]{1,10}', code):
        raise ValueError('invalid event code')
    priority = row['priority'].strip().lower()
    if priority not in PRIORITIES:
        priority = 'unknown'
    # Drop the identifier trailer, provisioning filenames and embedded addresses.
    text = ' '.join(row['event'][:1024].split())
    text = re.split(r'\b(?:CM(?:TS)?-MAC|serial(?: number)?|S/N)\s*[=:]', text, 1, flags=re.I)[0]
    text = re.sub(r'(?i)\bconfig file\b.*', 'config file', text)
    text = re.sub(r'(?i)(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}|(?:\d{1,3}\.){3}\d{1,3}'
                  r'|[0-9a-f:]*::[0-9a-f:]*|(?:[0-9a-f]{1,4}:){3,}[0-9a-f:]+'
                  r'|\b(?:[0-9a-f]{4}\.){2}[0-9a-f]{4}\b|\b[0-9a-f]{12,}\b', '[redacted]', text)
    return stamp, code, priority, text.rstrip('; ')[:512]


class EventLog:
    def __init__(self):
        self.previous = None
        self.totals = Counter()

    def collect(self, rows, add):
        # Indices change as the ring rotates. Count identical same-second events
        # separately and compare with the last successful poll, even after gaps.
        current = Counter(event(row) for row in rows)
        baseline = self.previous is None
        observed = datetime.now(timezone.utc).isoformat(timespec='seconds')
        for (stamp, code, priority, message), count in (current - (self.previous or Counter())).items():
            print(json.dumps(dict(source='hitron_docsis', observed_utc=observed, baseline=baseline,
                                  modem_time=stamp, code=code, priority=priority, message=message,
                                  occurrences=count)), flush=True)
            if not baseline:
                self.totals[priority] += count
        self.previous = current
        for priority in PRIORITIES:
            add('events_observed_total', 'Events newly observed since exporter baseline.',
                self.totals[priority], priority=priority)
        counts = Counter(entry[1:3] for entry in current.elements())
        add('event_log_size', 'Number of rows in the modem event buffer.', len(rows))
        for (code, priority), count in counts.items():
            add('event_log_entries', 'Entries currently in the modem event buffer.', count,
                code=code, priority=priority)
