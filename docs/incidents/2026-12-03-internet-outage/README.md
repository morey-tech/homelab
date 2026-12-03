# TekSavvy Internet outage on 3 December 2026

An Internet interruption lasted approximately **21 minutes**, from around **16:29:40 to 16:50:30 EST on December 3, 2026** (**21:29:40–21:50:30 UTC**). Multiple public destinations failed together while the monitored local pfSense gateway remained reachable. **The operator confirms no modem power cycle, pfSense restart or other network change; the connection recovered without intervention.**

Use the [PDF report](outage-correlation.pdf) as the attachment to the existing TekSavvy correspondence. It follows the November 30 report's structure: summary and timeline on page one, local network/modem evidence and the support investigation request on page two, and a full-page correlation chart on page three.

## Timeline

All times are on December 3. Local times use Eastern Standard Time, UTC−05:00.

| Observation | EST | UTC | Interpretation |
|---|---|---|---|
| Public ping replies first fall | 16:29:34–16:29:49 | 21:29:34–21:29:49 | All three public targets lose replies; the next interval has zero public replies |
| DNS/HTTPS checks enter sustained failure | 16:29:49–16:30:01 | 21:29:49–21:30:01 | Both DNS checks and all ten HTTPS destinations fail |
| Public ping recordings show 100% loss | 16:30:53–16:49:53 | 21:30:53–21:49:53 | 20 consecutive one-minute observations at each public target |
| Modem API collection fails | 16:48:29–16:50:29 observations | 21:48:29–21:50:29 | Three failed observations; exporter scrapes remain successful |
| Public ping replies return | 16:50:19–16:50:34 | 21:50:19–21:50:34 | First recovered interval; the next has 15 replies for 15 requests at all public targets |
| Both DNS checks recovered | By 16:50:32 | By 21:50:32 | Direct public DNS responds again |
| Modem telemetry returns | 16:51:29 | 21:51:29 | Uptime continues across the collection gap without resetting |
| Last HTTPS target first recovers | 16:51:34 | 21:51:34 | Target-specific HTTPS recovery follows public ping/DNS recovery |
| Guarded public ping loss is 0% | 16:51:53 | 21:51:53 | Recording-window delay follows raw reply recovery |
| Isolated Google HTTPS failure | 16:56:20 | 21:56:20 | Successful at adjacent observations; no corresponding shared outage |

The first degraded and first recovered 15-second ping intervals bound the interruption at **20 minutes 30 seconds to 21 minutes**, rounded to 21 minutes. These are sample-based estimates. The slower recovery of individual HTTPS checks and the isolated later Google HTTPS failure do not extend the shared outage estimate.

## Evidence and interpretation

The gateway has 0% loss at all 65 one-minute observations, with no missing recordings. All monitoring scrapes succeed. The WAN Ethernet interface stays up at a reported 1000 Mbps, and sampled input/output errors and discards are zero. During the core interruption, download averages 0.00268 Mbps and upload 0.1681 Mbps; maximum per-core CPU load is 3%. These measurements do not support sustained local WAN saturation.

The Hitron CODA5610Q reports Bridge mode and firmware 7.2.4.5.3b7. Modem LAN/WAN uptime advances by 240 seconds across the four minutes between successful observations at 16:47:29 and 16:51:29. Neither modem packet counters nor pfSense WAN byte counters reset. pfSense SNMP uptime also continues, and the ping collector process start timestamp remains unchanged. This is consistent with the operator's report of no intervention.

The evidence supports a shared problem beyond the monitored pod-to-gateway path. It does not identify whether the fault was in firewall forwarding, the modem, cable access or the ISP network. The brief modem management collection failure near recovery does not establish causation. Provider-side DOCSIS and access-network history are needed to explain the interruption and spontaneous recovery.

## Dashboard and saved evidence

The [original Grafana window](https://grafana.apps.ocp-mgmt.rh-lab.morey.tech/d/internet-quality/internet-quality?from=2026-12-03T21:20:43.857Z&to=2026-12-03T22:00:15.556Z&timezone=browser&refresh=30s) spans **21:20:43.857–22:00:15.556 UTC** (**16:20:43–17:00:15 EST**). The chart matches this range and explicitly labels EST; Grafana uses the browser's timezone. Raw Prometheus evidence covers **21:10–22:15 UTC** (**16:10–17:15 EST**) for baseline and recovery.

| File | Purpose |
|---|---|
| [outage-correlation.pdf](outage-correlation.pdf) | Analysis and correlation chart for the support follow-up |
| [analysis.txt](analysis.txt) | Detailed timeline, operator confirmation, findings and interpretation limits |
| [outage-correlation.png](outage-correlation.png) | Six-panel chart of the exact supplied dashboard window |
| [minute-correlation.csv](minute-correlation.csv) | Complete minute grid with UTC/EST and per-field source timestamps; unknown values remain blank |
| [summary.json](summary.json) | Derived dashboard, baseline and core-outage statistics |
| [ping.json](ping.json), [services.json](services.json), [pfsense.json](pfsense.json), [modem.json](modem.json), [health.json](health.json) | Original stored-sample Prometheus responses |
| [queries.json](queries.json), [metadata.json](metadata.json) | Exact selectors, collection bounds, measured boundaries, operator confirmation and method |
| [build-report.py](build-report.py) | Offline CSV, summary, chart and PDF generator |

## Rebuild the artifacts

From the repository root, using Python 3.12 or newer:

```bash
python3 -m venv /tmp/incident-report-venv
PIP_CACHE_DIR=/tmp/incident-pip-cache /tmp/incident-report-venv/bin/pip install matplotlib==3.11.2 reportlab==5.1.3
XDG_CACHE_HOME=/tmp/incident-cache MPLCONFIGDIR=/tmp/incident-matplotlib \
  /tmp/incident-report-venv/bin/python \
  docs/incidents/2026-12-03-internet-outage/build-report.py
```

Only dependency installation requires network access. Generation uses the saved evidence and narrative. It validates successful matrix responses, unique ordered timestamps, export bounds and service target counts. Rates exclude counter decreases and gaps over 90 seconds; modem rates also require successful collection at both endpoints. The narrative in `analysis.txt` is maintained separately.

Validation checked all 65 CSV rows against the raw loss samples, source-time alignment, service failure counts, onset/recovery boundaries, WAN rates and summary statistics, modem collection gaps, uptime continuity and scrape health. The original exports are preserved byte for byte. JSON parsing, Python syntax, local links, PNG integrity and the three-page PDF passed checks; the chart and all PDF pages were visually reviewed. The layout revision preserves the raw evidence, CSV and summary byte for byte. Provider-side fault attribution remains a request for TekSavvy. No GitOps deployment checks apply to these documentation-only changes.

To repeat the read-only export while the history remains retained:

```bash
oc -n monitoring port-forward service/prometheus 19090:9090
```

In another terminal, query each selector from `queries.json` through `/api/v1/query`, appending `[3900000ms]`, with `time=2026-12-03T22:15:00Z`. This instant range-vector query preserves stored sample timestamps without filling gaps through instant-selector lookback. The start boundary is exclusive and the end inclusive. Preserve the original responses when comparing later exports.

## Related incidents

- [November 30 incident report](../2026-11-30-internet-outages/README.md)
- [November 20 incident report](../2026-11-20-internet-outage/README.md)
- [October 18 evidence and interpretation](../2026-10-18-internet-outage/metadata.json)
- [October 19 analysis](../2026-10-19-internet-outage/analysis.txt)
- [Internet monitoring semantics](../../../kubernetes/ocp-mgmt/applications/monitoring/internet/README.md)
- [Hitron modem telemetry](../../../kubernetes/ocp-mgmt/applications/monitoring/modem/README.md)

No cluster, firewall or modem configuration changes were made to prepare this report. These documentation and evidence artifacts do not require a GitOps deployment.
