# TekSavvy Internet interruptions on 30 November 2026

Two interruptions affected multiple public destinations while the monitored local pfSense gateway remained reachable. This folder contains a report prepared on December 1 for TekSavvy support, including the operator's power-cycle attempt during the second interruption.

**Start with the [PDF report](outage-correlation.pdf) and [support-message draft](support-message.txt).** The draft is ready to copy into a support case; it has not been sent.

## Incident times

All local times below are **November 30, 2026, Eastern Standard Time (UTC−05:00)**. Although initially described as December 1 outages, the supplied absolute Grafana ranges fall on November 30 in Eastern time. Only the second window crosses midnight in UTC. The folder follows the local incident date used by the October reports.

| Event | Approximate sustained interruption in EST | UTC | Approximate duration |
|---|---|---|---|
| First | 14:23–14:41 | November 30 19:23–19:41 | 17 minutes, plus brief degradation beginning around 14:22:34–14:22:49 EST |
| Second | 17:56–19:06 | November 30 22:56–December 1 00:06 | 70 minutes |

The combined sustained interruption estimate is about **87 minutes**, with uncertainty from scrape intervals and different recovery indicators. These are estimates of connectivity interruption, not the lengths of the selected dashboard windows.

Cloudflare, Google and Quad9 ping targets failed together, alongside two public DNS checks and ten HTTPS checks. The gateway has 0% loss in all 389 available one-minute observations across the 390-minute evidence interval; the collector restart leaves one minute unknown. Traffic during both interruptions was very low. The evidence supports a shared problem beyond the monitored LAN gateway path, but does not isolate the firewall's forwarding path, modem, cable network or ISP network as the cause.

## Recovery actions and monitoring behavior

The operator reports attempting a power cycle during the second outage, late in the 18:00 EST hour. Modem collection was unavailable from the 17:57:29 through 19:05:29 observations. Its first recovered uptime value suggests a reset around **18:42 EST**, consistent with that attempt; cached collection and the telemetry gap prevent an exact time. Service remained unavailable until approximately 19:06. The pfSense SNMP agent uptime also reset near recovery, but that alone does not prove a firewall reboot.

All twelve DNS/HTTPS checks were successful again by **19:05:54 EST** and stayed successful through the export's end. Public ping sessions continued reporting no replies until the collector restarted at **19:08:25**; the guarded one-minute rule returned to 0% loss at **19:09:53**. This tail is consistent with the stale-ping problem documented on October 18 and is **excluded from the ISP outage estimate**. The retained evidence does not establish the restart trigger.

## Original dashboard windows

| Window | Original Grafana link | Eastern time |
|---|---|---|
| First | [November 30 19:11:06.018–19:54:07.086 UTC](https://grafana.apps.ocp-mgmt.rh-lab.morey.tech/d/internet-quality/internet-quality?from=2026-11-30T19:11:06.018Z&to=2026-11-30T19:54:07.086Z&timezone=browser&refresh=30s) | 14:11:06–14:54:07 EST |
| Second | [November 30 22:00:49.704–December 1 01:07:52.536 UTC](https://grafana.apps.ocp-mgmt.rh-lab.morey.tech/d/internet-quality/internet-quality?from=2026-11-30T22:00:49.704Z&to=2026-12-01T01:07:52.536Z&timezone=browser&refresh=30s) | 17:00:49–20:07:52 EST |

Grafana uses the viewer's browser timezone; the exported charts explicitly use EST. Evidence was queried read-only from the dashboard's infrastructure Prometheus. The continuous raw interval is November 30 18:55 UTC through December 1 01:25 UTC, providing baseline and recovery around both windows.

## Evidence files

| File | Purpose |
|---|---|
| [outage-correlation.pdf](outage-correlation.pdf) | Analysis and both correlation charts for attachment to the support case |
| [support-message.txt](support-message.txt) | Copyable support-case draft with times, observations and investigation requests |
| [analysis.txt](analysis.txt) | Detailed timeline, operator observation, interpretation and measurement limits |
| [First chart](outage-1-correlation.png), [second chart](outage-2-correlation.png) | Ping loss, failed services, firewall traffic, modem traffic, uptime and collection health |
| [minute-correlation.csv](minute-correlation.csv) | Complete one-minute grid, UTC/EST timestamps and per-field source timestamps; unknowns remain blank |
| [summary.json](summary.json) | Derived observation counts and statistics for each dashboard window and core outage |
| [ping.json](ping.json), [services.json](services.json), [pfsense.json](pfsense.json), [modem.json](modem.json), [health.json](health.json) | Original stored-sample Prometheus responses |
| [queries.json](queries.json), [metadata.json](metadata.json) | Exact selectors, collection time, time bounds, operator observations and interpretation rules |
| [collector-status.json](collector-status.json), [collector-previous.log](collector-previous.log) | Selected pod status fields and previous process log; no confirmed restart trigger |
| [build-report.py](build-report.py) | Offline generator for CSV, summary, charts and PDF |

## Rebuild the derived artifacts

From the repository root, using Python 3.12 or newer:

```bash
python3 -m venv /tmp/incident-report-venv
/tmp/incident-report-venv/bin/pip install matplotlib==3.11.2 reportlab==5.1.3
XDG_CACHE_HOME=/tmp/incident-cache MPLCONFIGDIR=/tmp/incident-matplotlib \
  /tmp/incident-report-venv/bin/python \
  docs/incidents/2026-11-30-internet-outages/build-report.py
```

Package installation requires network access; generation uses only the saved local evidence. The generator checks successful matrix responses, unique ordered sample timestamps, export bounds and service-target counts. It excludes counter resets and gaps over 90 seconds from rates, keeps missing observations blank, and does not connect chart lines across data gaps. Modem rates require successful collection at both endpoints. The narrative is maintained in `analysis.txt`; generation does not rewrite it.

Validation confirmed all 390 CSV rows against the saved loss observations, the single restart gap, UTC/EST and source-time alignment, derived WAN rates, modem collection gaps and sustained service recovery. JSON parsing, local README links, Python syntax, both PNGs and the four-page PDF passed checks; both charts were visually reviewed. DOCSIS diagnostics and attribution remain requests for TekSavvy; no GitOps deployment checks apply to these documentation-only changes.

To repeat an original read-only export while the historical data remains retained, start the existing Prometheus service port-forward:

```bash
oc -n monitoring port-forward service/prometheus 19090:9090
```

In another terminal, query each selector in `queries.json` through `/api/v1/query`, appending `[23400000ms]`, with `time=2026-12-01T01:25:00Z`. This instant range-vector query preserves original sample timestamps; it does not fill missing observations through instant-selector lookback. Preserve the original responses in this folder when comparing a later export.

## Related incidents and monitoring

- [October 18 evidence and interpretation](../2026-10-18-internet-outage/metadata.json)
- [October 19 incident analysis](../2026-10-19-internet-outage/analysis.txt)
- [Internet monitoring and measurement semantics](../../../kubernetes/ocp-mgmt/applications/monitoring/internet/README.md)
- [Hitron modem telemetry and limitations](../../../kubernetes/ocp-mgmt/applications/monitoring/modem/README.md)

No cluster, firewall or modem configuration changes were made to prepare this report. No deployment is required for these documentation and evidence artifacts.
