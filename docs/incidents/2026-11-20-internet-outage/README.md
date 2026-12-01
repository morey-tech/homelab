# TekSavvy Internet outage on 20 November 2026

An Internet interruption lasted approximately **5 hours 11 minutes**, from **02:01 to 07:12 EST on November 20, 2026** (**07:01–12:12 UTC**). Multiple public destinations failed together while the monitored local pfSense gateway remained reachable. This incident is separate from the November 30 outages.

**Start with the [PDF report](outage-correlation.pdf).** It includes an overview of the full dashboard window and a detailed view of recovery.

## Timeline

All local times below are Eastern Standard Time, UTC−05:00, on November 20.

| Observation | EST | UTC | Interpretation |
|---|---|---|---|
| Public ping replies first fall | 02:01:04–02:01:19 | 07:01:04–07:01:19 | Simultaneous degradation at Cloudflare, Google and Quad9; the next 15-second interval has zero replies |
| DNS/HTTPS checks enter sustained failure | Around 02:01 | Around 07:01 | Failure affects public DNS and diverse application destinations |
| Modem API collection fails | 02:03:29–07:11:29 observations | 07:03:29–12:11:29 | 309 consecutive failed observations; exporter scrapes remain successful |
| Operator power-cycles the modem | Shortly after 07:00 | Shortly after 12:00 | Recalled after waking and noticing the outage; exact time not recalled |
| WAN Ethernet link sampled down | 07:07:49 | 12:07:49 | Up at the adjacent observations one minute either side; occurs long after initial onset |
| Approximate modem counter reset | Around 07:08 | Around 12:08 | Inferred from recovered uptime; consistent with the reported power cycle |
| All DNS/HTTPS checks recovered | By 07:12:07 | By 12:12:07 | Defines approximate service recovery; checks remain successful through the export's end |
| Modem telemetry returns | 07:12:29 | 12:12:29 | Uptime and packet counters have reset |
| pfSense SNMP uptime reset observed | 07:12:49 | 12:12:49 | SNMP-agent reset alone does not prove a firewall reboot |
| Ping collector process restarts | 07:14:25 | 12:14:25 | Old public ping sessions had remained unresponsive after DNS/HTTPS recovery |
| Guarded ping loss returns to 0% | 07:15:53 | 12:15:53 | The intervening ping-only tail is excluded from the outage duration |

The operator **power-cycled the modem shortly after 07:00 EST**, after waking and noticing that the Internet was down. The exact action time is not recalled. The WAN link drop at 07:07:49 and inferred modem reset around 07:08 are consistent with this recollection. Service recovered around 07:12 afterward; the sequence does not establish the original fault or prove that the power cycle alone restored service.

## Evidence and interpretation

Cloudflare, Google and Quad9 fail together, alongside two public DNS checks and ten HTTPS checks. The gateway has 0% loss in all 594 available one-minute observations across the 595-minute raw interval; one recording is missing during the collector restart. Local WAN traffic is low at onset and during the interruption. This supports a shared problem beyond the monitored LAN gateway path, without identifying whether the fault was in firewall forwarding, the modem, cable access or the ISP network.

The original public ping sessions continued reporting no replies after all service checks recovered. The later process restart restored ping observations. This resembles the stale-session behavior documented on October 18; its exact cause and the restart trigger are not established here. The estimate uses service recovery around 07:12 and excludes the later ping-only tail.

The Hitron CODA5610Q reports Bridge mode and firmware 7.2.4.5.3b7. Its first recovered poll completed around 07:12:11 with 237 seconds of interface uptime, suggesting a counter origin around 07:08:15. This supports the operator's recollection of a power cycle shortly after 07:00, but cached scrape timing and firmware uptime semantics prevent treating it as the exact action time. Provider-side registration and DOCSIS history are needed to establish the recovery sequence and cause.

## Dashboard and evidence scope

The [original Grafana window](https://grafana.apps.ocp-mgmt.rh-lab.morey.tech/d/internet-quality/internet-quality?from=2026-11-20T04:54:28.019Z&to=2026-11-20T14:18:42.713Z&timezone=browser&refresh=30s) covers **November 20 04:54:28.019–14:18:42.713 UTC**, or **November 19 23:54:28–November 20 09:18:42 EST**. The interruption itself occurs on November 20. Grafana displays browser-local time; the exported charts explicitly use EST and label the overnight date transition.

Read-only Prometheus queries preserve November 20 **04:40–14:35 UTC**, adding baseline and recovery around the selected window. The overview chart matches the supplied range. The recovery detail chart shows **07:00–07:22 EST** from the same dataset.

| File | Purpose |
|---|---|
| [outage-correlation.pdf](outage-correlation.pdf) | Detailed analysis and both charts for attachment to a support case |
| [analysis.txt](analysis.txt) | Timeline, network/modem findings, operator recollection and interpretation limits |
| [outage-correlation.png](outage-correlation.png) | Overview of the exact linked dashboard window |
| [recovery-detail.png](recovery-detail.png) | Detailed recovery sequence, including modem collection, WAN link and collector restart |
| [minute-correlation.csv](minute-correlation.csv) | Complete one-minute grid, UTC/EST timestamps and per-field source timestamps; unknowns remain blank |
| [summary.json](summary.json) | Derived dashboard, pre-outage and core-outage statistics |
| [ping.json](ping.json), [services.json](services.json), [pfsense.json](pfsense.json), [modem.json](modem.json), [health.json](health.json) | Original stored-sample Prometheus responses, including collector process start times |
| [queries.json](queries.json), [metadata.json](metadata.json) | Exact selectors, bounds, collection time, chart ranges, operator recollection and interpretation |
| [build-report.py](build-report.py) | Offline CSV, summary, chart and PDF generator |

## Rebuild the artifacts

From the repository root, using Python 3.12 or newer:

```bash
python3 -m venv /tmp/incident-report-venv
/tmp/incident-report-venv/bin/pip install matplotlib==3.11.2 reportlab==5.1.3
XDG_CACHE_HOME=/tmp/incident-cache MPLCONFIGDIR=/tmp/incident-matplotlib \
  /tmp/incident-report-venv/bin/python \
  docs/incidents/2026-11-20-internet-outage/build-report.py
```

Only dependency installation requires network access. Generation uses the saved evidence and narrative in this folder. It validates successful matrix responses, unique ordered timestamps, export bounds and configured service counts. Counter decreases and gaps over 90 seconds produce unknown rates; modem rates also require successful collection at both endpoints. Missing samples remain blank in the CSV and create chart gaps. The narrative is maintained in `analysis.txt` and is not rewritten by generation.

Validation confirmed all 595 CSV rows against the saved loss observations, 594 valid loss samples per target, the single restart gap, source-time alignment, WAN rates, modem gaps, sustained service recovery and the one sampled WAN link drop. JSON parsing, Python syntax, local links, both PNGs and the four-page PDF passed checks; both charts were visually reviewed. Provider-side DOCSIS diagnostics and fault attribution remain requests for TekSavvy. No GitOps deployment checks apply to these documentation-only changes.

To repeat the read-only Prometheus query while the history remains retained:

```bash
oc -n monitoring port-forward service/prometheus 19090:9090
```

In another terminal, query each selector from `queries.json` through `/api/v1/query`, appending `[35700000ms]`, with `time=2026-11-20T14:35:00Z`. This instant range-vector query preserves stored timestamps without filling gaps through instant-selector lookback. Preserve these original responses when comparing subsequent exports.

## Related incidents

- [October 18 evidence and interpretation](../2026-10-18-internet-outage/metadata.json)
- [October 19 analysis](../2026-10-19-internet-outage/analysis.txt)
- [November 30 incident report](../2026-11-30-internet-outages/README.md)
- [Internet monitoring semantics](../../../kubernetes/ocp-mgmt/applications/monitoring/internet/README.md)
- [Hitron modem telemetry](../../../kubernetes/ocp-mgmt/applications/monitoring/modem/README.md)

No cluster, firewall or modem configuration changes were made to prepare this report. These documentation and evidence artifacts do not require a GitOps deployment.
