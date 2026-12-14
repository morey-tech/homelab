# Hitron CODA bridge modem

The [Internet Quality dashboard](https://grafana.apps.ocp-mgmt.rh-lab.morey.tech/d/internet-quality) combines pfSense traffic and connectivity checks with measurements from the [bridge modem](http://192.168.100.1/index.html#status_system/m/1/s/0). Use Grafana Explore with the **Infrastructure** data source and `{job="modem",instance="hitron"}`.

## Collection

The [exporter](exporter.py) checks which pages are due every minute. It makes one unauthenticated HTTP GET at a time, waiting 1.5 seconds after each response before starting the next request. It uses the Python standard library, a five-second timeout per request and a 256 KiB response limit. It disables proxies and redirects. The modem needs no username, password, cookie or admin account.

The [polling schedule](polling.py) is shared with the dashboard generator. A healthy hour uses 433 requests with all 11 sources enabled. Alloy can scrape the same cached reading several times. Use `hitron_source_last_success_timestamp_seconds` to tell when each page was actually read.

| Sources | Normal interval | Maximum reading age |
|---|---:|---:|
| System uptime, provisioning, event log, DOCSIS WAN and Ethernet | 1 minute | 150 seconds |
| Downstream, upstream, OFDM and OFDMA channels | 2 minutes | 210 seconds |
| Spectrum | 5 minutes | 390 seconds |
| Model, hardware and firmware | 1 hour | 3,690 seconds |

### Temporary downstream OFDM test

Twice, the modem returned invalid JSON from `dsofdminfo.asp` just before its web server began refusing connections. To investigate [issue #233](https://github.com/morey-tech/homelab/issues/233#issuecomment-7705255128), the [Deployment](../modem-exporter.yaml) sets `POLL_DOWNSTREAM_OFDM` to `"false"`. This skips only that page, leaving 10 sources and 403 requests per healthy hour. Upstream OFDMA and the standard downstream and upstream channels still update every two minutes.

For 24–48 hours after Argo CD rolls out the change, compare system page freshness and request failures with the public connectivity probes. Expect 10 `hitron_source_success` series including `ofdma`, with no `ofdm` series or new downstream OFDM readings. Historical data remains visible in Grafana. To resume polling after review, set the flag to `"true"` or remove it through GitOps.

### Modem pages and metrics

Alloy independently scrapes the cached result from `modem-exporter.monitoring.svc:9780/metrics` every minute and forwards samples to infrastructure Prometheus. Refreshing Grafana never contacts the modem. The [Deployment and NetworkPolicy](../modem-exporter.yaml) allow only Alloy ingress to port 9780 and modem egress to `192.168.100.1:80`. The exporter runs as one restricted pod with a read-only root filesystem and no service account token.

| Modem page | Read under `/data/` | Captured data |
|---|---|---|
| [System](http://192.168.100.1/index.html#status_system/m/1/s/0) | `getSysInfo.asp`, `system_model.asp` | System uptime in seconds and model, hardware and firmware in `hitron_info` |
| [Provisioning](http://192.168.100.1/index.html#status_process/m/1/s/1) | `getCMInit.asp` | Boot stages, ranging, DHCP, time, configuration, registration, access, traffic, EAE, BPI and TEK |
| [DOCSIS WAN](http://192.168.100.1/index.html#status_docsis/m/1/s/2) | `getCmDocsisWan.asp` | Access and lease duration |
| Downstream and upstream | `dsinfo.asp`, `usinfo.asp` | Channel counts, frequency, modulation, power, downstream SNR, octets and FEC counters, upstream bandwidth and mode |
| OFDM downstream | `dsofdminfo.asp` | Receiver count, FFT type, subcarrier zero frequency, PLC / NCP / MDC1 locks, PLC power, SNR, octets and FEC counters |
| OFDMA upstream | `usofdminfo.asp` | Channel state, FFT size, frequency, bandwidth, attenuation and reported powers. Disabled slots retain state only |
| [Event log](http://192.168.100.1/index.html#status_log/m/1/s/3) | `status_log.asp` | Buffer size, entries by numeric code and priority, newly observed events by priority and structured pod logs |
| [Ethernet link](http://192.168.100.1/index.html#link_status/m/1/s/5) | `getLinkStatus.asp` | Carrier, negotiated speed and duplex by LAN port |
| [Real-time spectrum](http://192.168.100.1/index.html#advanced_spectrum/m/1/s/6) | `getSpectrumRtData.asp?callback=hitron` | Latest frame age, power and modulation error ratio (MER) per frequency in MHz |

On December 12, 2026, the replacement identified itself as **CODA**, hardware **1A**, firmware **7.3.5.3.1b6**. The system page returns `TODO` for packet counters and reports a single system uptime. The dashboard uses pfSense `ix2` for throughput. Historical incident reports retain their original interface uptime and packet metrics. DOCSIS octets and FEC counters belong to individual channels and can reset. OFDMA values without documented units retain the firmware scale.

The real-time monitor's Start button schedules browser reads. The same data is available without a browser through a JSONP GET. The exporter checks the wrapper and decodes only JSON. At each spectrum read it checks the newest frame against the modem clock across midnight and rejects frames 150 seconds old or older. It does not trigger spectrum scans, constellation captures, counter resets or event clearing.

## Troubleshooting an outage

`up{job="modem"}` tracks Alloy's scrape of the exporter. `hitron_collection_success` is 1 when all enabled sources have fresh readings. A modem management failure can occur while Internet access continues. Compare the public probes with the local gateway before classifying an interruption.

- A connection refusal, timeout, transport failure, HTTP 429 or HTTP 503 ends the poll immediately. Only readings obtained during that poll survive. The exporter retries after 1, 2, 4, 8 and then 15 minutes until it can complete a sweep. The first request checks the system page. Recovery refreshes all pages.
- A malformed response or another HTTP error drops that page and backs off retries for it independently. Other pages keep their schedules. Spectrum and model reads need system data from the same poll.
- `hitron_collection_errors_total` counts polls with failures. `hitron_request_errors_total` counts individual failures by reason. A single poll can record multiple errors. Structured `hitron_poll` log entries include the page, error category, retry delay and HTTP status when available.
- `hitron_poll_backoff_seconds` shows the current modem-wide retry interval. During a quiet minute the worker still updates its heartbeat and retains the previous poll duration and error counts. A stalled worker stops serving readings after 150 seconds and fails `/healthz` after 180 seconds.

```promql
increase(hitron_request_errors_total{job="modem"}[30m])
```

```promql
hitron_poll_backoff_seconds{job="modem"}
```

```promql
hitron_source_success{job="modem"} == 0
```

```promql
time() - (hitron_source_last_success_timestamp_seconds{job="modem"} > 0)
```

```promql
hitron_provisioning_info{job="modem"}
```

```promql
increase(hitron_downstream_uncorrectable_total{job="modem"}[5m])
```

Compare a drop in channel count, loss of lock or changes in signal and errors with public ping, direct DNS, HTTPS and local gateway observations. A missing poll leaves a gap. An Ethernet link can remain up through a DOCSIS interruption. A disabled OFDMA slot can be normal.

### Event details

[Event handling](events.py) writes JSON to standard output. Save available records promptly during an incident. The following example extracts only modem events from the last six hours using the OpenShift CLI and jq.

```bash
oc -n monitoring logs deployment/modem-exporter --since=6h \
  | jq -Rc 'fromjson? | select(.source == "hitron_docsis")' > modem-events.jsonl
```

- `observed_utc` records when the exporter saw an event. `modem_time` preserves the device clock, which can start in 1970. Events can predate the modem swap.
- The first successful snapshot after each exporter start has `baseline=true`. The new-event counters exclude it. Subsequent snapshots compare the modem time, code, priority and redacted message with the last successful poll. Changing row numbers do not create events. `occurrences` preserves repeated identical entries within a snapshot.
- The exporter removes the modem identifier trailer, configuration filenames and common address formats. Messages stay out of metric labels. Review exported records before sharing. Events that rotate out of the device buffer between successful polls can be missed.
- Prometheus retains numeric history under its [existing retention policy](../README.md#services-and-storage). Message text is subject to OpenShift pod log rotation and pod replacement. There is no separate archive in this deployment. For centralized retention, select the `monitoring` namespace and `app=modem-exporter` in an [OpenShift Logging ClusterLogForwarder](https://docs.redhat.com/en/documentation/red_hat_openshift_logging/6.4/html-single/configuring_logging/configuring_logging) once a log destination is available.

## Validation and rollout

From the repository root, with Python 3.12+, PyYAML, Kustomize and promtool on PATH, run the local tests.

```bash
python3 kubernetes/ocp-mgmt/applications/monitoring/scripts/test-modem-exporter.py
python3 kubernetes/ocp-mgmt/applications/monitoring/scripts/test-internet.py
kustomize build kubernetes/ocp-mgmt/applications/monitoring
```

The tests use synthetic responses, a simulated clock and a loopback HTTP server. They check request spacing, hourly counts, failure isolation, retry delays, recovery, spectrum decoding, event redaction, cache expiry, rendered wiring and dashboard queries. After review, push and Argo CD reconciliation, verify the rollout and live samples.

```bash
oc -n monitoring rollout status deployment/modem-exporter
oc -n monitoring rollout status deployment/alloy
oc -n monitoring rollout status deployment/grafana
oc -n monitoring get externalsecret,secret --field-selector metadata.name=modem-login-v1
oc -n monitoring port-forward service/prometheus 19090:9090
```

Check that the old credential resources are gone. In another terminal, wait for one complete poll and scrape, then check source health and live measurements.

```bash
curl -fsSG http://127.0.0.1:19090/api/v1/query --data-urlencode 'query=hitron_source_success{job="modem"}'
curl -fsSG http://127.0.0.1:19090/api/v1/query --data-urlencode 'query=hitron_spectrum_mer_db{job="modem"}'
curl -fsSG http://127.0.0.1:19090/api/v1/query --data-urlencode 'query=hitron_event_log_size{job="modem"}'
curl -fsSG http://127.0.0.1:19090/api/v1/query --data-urlencode 'query=hitron_poll_backoff_seconds{job="modem"}'
```

Verify event output and the [dashboard](../internet/README.md) alongside live channel and link status. Future outage reports should preserve the event records with the incident window and note any collector restart.
