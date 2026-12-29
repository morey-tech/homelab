# Management cluster alerts

This component enables user-workload monitoring, configures Discord delivery, grants Grafana read access, and adds homelab health alerts. Argo CD deploys it through `openshift-monitoring-system`.

`homelab-health` uses the supported `monitoring.openshift.io/v1` **AlertingRule** API in `openshift-monitoring`. Cluster Monitoring Operator creates the corresponding PrometheusRule for platform Prometheus. This is necessary because the kubelet, kube-state-metrics and LVMS metrics used here are collected by platform monitoring. Do not edit the generated PrometheusRule.

## Coverage

Application rules cover namespaces outside `openshift-*`, `kube-*` and `default`; the existing platform rules cover those excluded namespaces. All new alert names start with `Homelab`.

| Alert | Severity | Trigger and delay |
|-------|----------|-------------------|
| `HomelabPodCrashLooping` | Warning | Regular or init container in CrashLoopBackOff within each trailing five-minute window, sustained for 10 minutes; excludes terminating pods |
| `HomelabPodNotReady` | Warning | Pending, Running or Unknown pod remains unready for 15 minutes; excludes Jobs, terminal pods and terminating pods |
| `HomelabDeploymentReplicasUnavailable` | Warning | Available Deployment replicas remain below desired for 15 minutes; scaling to zero is healthy |
| `HomelabPersistentVolumeSpaceLow` | Warning | PVC has 3% to less than 15% free space for 15 minutes |
| `HomelabPersistentVolumeSpaceLow` | Critical | PVC has less than 3% free space for five minutes |
| `HomelabLVMVolumeGroupMetricsMissing` | Warning | An expected pool has no thin-pool metric in the trailing five minutes and the condition persists for another five minutes |

PVC alerts exclude `ReadOnlyMany` and zero-capacity samples. Warning and critical free-space bands do not overlap. After a critical volume partially recovers into the warning band, warning needs 15 minutes to fire. Crash-loop alerts can take up to five minutes to clear after the final bad sample.

The LVM guard explicitly expects `vg-nvme` on `ms-02`, `ms-04` and `tr-gpu`, plus `vg-ai` on `tr-gpu`. A pool missing before rule installation fires after the five-minute hold; a previously reporting pool takes about 10 minutes after its last sample. Update the selectors with any topology changes. The tests compare them against the configured LVMCluster.

Missing LVM telemetry means **unknown storage health**, whether caused by a failed VG, exporter failure or scraping failure. It is not a disk diagnosis. Volume capacity rules cannot evaluate an absent/unsupported PVC metric; an empty alert list is not proof that every volume is healthy. These rules do not add filesystem checks, storage writes, application endpoint probes, CronJob failure alerts or dedicated StatefulSet/DaemonSet replica rules.

Warning and critical alerts use the existing Discord receivers, including resolved messages. Initial delivery normally follows the rule's hold plus Alertmanager's 30-second group wait; additions to an existing namespace group can wait for the five-minute group interval. Informational alerts and Watchdog keep their existing empty receivers. No webhook or credential changes are needed.

## Local validation

These commands do not contact the cluster. Requirements: Python 3 with PyYAML, Kustomize and `promtool` on PATH, or `PROMTOOL` set to its executable.

```bash
kustomize build kubernetes/ocp-mgmt/system/openshift-monitoring
git diff --check
```

The optional local test suite and verification helper live in the Git-ignored `tests/` directory and are not included in fresh checkouts. When the suite is present, run:

```bash
python3 kubernetes/ocp-mgmt/system/openshift-monitoring/tests/test-alerts.py
```

These local tests check rendered resources, PromQL syntax, pending/firing transitions, resolution after recovery, severity thresholds, duplicate scrapes, excluded workloads and missing/restored LVM telemetry. Synthetic tests do not establish live metric availability or successful notification delivery.

## Operator preflight

Cluster commands in this procedure are for the human operator to run. Confirm the target and API availability first:

```bash
oc get infrastructure cluster -o jsonpath='{.status.apiServerURL}{"\n"}'
oc get crd alertingrules.monitoring.openshift.io \
  -o jsonpath='{range .spec.versions[*]}{.name}{" served="}{.served}{"\n"}{end}'
```

Expect `https://api.ocp-mgmt.rh-lab.morey.tech:6443` and served `v1`. Stop if either differs. Then ask the API server to validate the proposed rule without persisting it:

```bash
oc apply --dry-run=server --validate=strict -n openshift-monitoring \
  -f kubernetes/ocp-mgmt/system/openshift-monitoring/homelab-alerts.yaml
```

This is a non-persisting dry run, not deployment. A successful dry run checks API/admission acceptance; it does not prove that Prometheus will evaluate the rules successfully.

## Deploy and establish the failing baseline

Review the diff, explicitly approve the local commit, then push the approved commit yourself. Let Argo CD reconcile; do not apply the local manifests directly.

```bash
git push origin main
oc -n openshift-gitops get application openshift-monitoring-system \
  -o custom-columns=NAME:.metadata.name,SYNC:.status.sync.status,REVISION:.status.sync.revision,HEALTH:.status.health.status
oc -n openshift-monitoring get alertingrule homelab-health -o yaml
```

Compare the Application revision with the pushed commit and confirm Synced/Healthy. The AlertingRule object alone does not prove that its generated rules are loaded. After reconciliation, allow at least 15 minutes for the longest hold and up to five more minutes for grouped notifications. If the local verification helper is present, run:

```bash
python3 kubernetes/ocp-mgmt/system/openshift-monitoring/tests/check-alerts.py \
  --expect-baseline
```

The script makes read-only API calls using the current `oc` context (override with `--context`). It verifies the cluster identity, keeps the token in memory, verifies HTTPS certificates, checks that all six rules have recent successful evaluations, and prints alert states, Alertmanager suppression/receivers, and supporting metrics. It exits nonzero on missing rules, evaluation errors or a missing expected baseline alert. It does not send a test notification or change silences.

Without the local helper, use the [OpenShift console](https://console-openshift-console.apps.ocp-mgmt.rh-lab.morey.tech) under **Observe → Alerting**. Inspect the `Homelab` rules, compare firing alerts with the baseline below, and check for silences. Confirm Discord receipt separately.

The baseline, based on triage on 2026-12-12, expects:

| Fault | Expected firing alerts |
|-------|------------------------|
| Scanner database PVC has about 8.1 MiB free out of 50 GiB | Critical `HomelabPersistentVolumeSpaceLow` for `stackrox/scanner-v4-db` |
| Database repeatedly fails startup | `HomelabPodCrashLooping` for a `db` container in `stackrox` |
| Scanner DB, indexer and matcher have no available replicas | `HomelabDeploymentReplicasUnavailable` for all three Deployments |
| `vg-ai` has no thin-pool metric | `HomelabLVMVolumeGroupMetricsMissing` for `tr-gpu` / `vg-ai` |

Unready Scanner pods should also produce readiness alerts. Inspect any other new alerts rather than suppressing them automatically. If the baseline check fails, inspect pending timers, rule health and current evidence; a changed fault can invalidate this dated expectation. Do not lower thresholds merely to force a pass.

Confirm the corresponding notifications arrive in Discord. Alertmanager receiver selection alone does not prove external delivery. Record the firing alerts before beginning repairs. When using the helper, capture its output and repeat the same command without `--expect-baseline` during and after repairs; that mode verifies evaluation and prints evidence, **not** overall cluster health.

## Workload alerts

For the current Scanner failure, inspect the dependency chain before restarting anything:

```bash
oc -n stackrox get deployments,pods,pvc
oc -n stackrox logs deployment/scanner-v4-db -c db --previous --tail=60
oc -n stackrox get events --field-selector=type=Warning --sort-by=.metadata.creationTimestamp
```

The previous-container logs are available only after a restart and while Kubernetes retains them. Existing triage found PostgreSQL recovery failing with `No space left on device`, followed by indexer/matcher connection failures.

## Volume space alerts

Inspect the requested capacity and expansion support; these reads do not resize storage:

```bash
claim=$(oc -n stackrox get deployment scanner-v4-db -o jsonpath='{.spec.template.spec.volumes[?(@.name=="disk")].persistentVolumeClaim.claimName}')
oc -n stackrox get pvc "$claim" -o yaml
oc get storageclass lvms-vg-nvme -o yaml
oc -n stackrox get central -o yaml
```

Prepare the supported ACS/operator/PVC expansion as a separately reviewed change after the failing baseline is established. Check backing-pool capacity first. Do not delete PostgreSQL WAL, database files or the PVC to clear the alert.

Scanner recovery is complete only when all of these hold:

- PVC free space is at least 15%, with a present, fresh metric.
- PostgreSQL recovery completes, and DB, indexer and matcher Deployments have all desired replicas available.
- Scanner crash-loop, unready, replica and volume alerts resolve; confirm the resolved Discord notifications.
- An actual scan succeeds through ACS. Clearing an infrastructure alert is not an application acceptance test.

## LVM telemetry alert

The current `vg-ai` condition requires investigation independently of the full Scanner PVC, which uses `vg-nvme`:

```bash
oc -n openshift-lvm-storage get lvmcluster lvm-nvme -o yaml
oc -n openshift-lvm-storage get lvmvolumegroupnodestatus tr-gpu -o yaml
oc -n openshift-lvm-storage get pods -o wide
oc -n inference-server get pods,pvc,inferenceservices
oc -n anythingllm get pods,pvc
```

Before any restart or node maintenance, inspect existing disk identity, LVM metadata and mounts through an agreed read-only procedure. The AI pods were Ready despite repeated mount warnings; readiness alone does not establish storage recovery.

Recovery requires `VolumeGroupsReady=True`, `vg-ai` Ready on `tr-gpu`, fresh telemetry for all four expected pools, and successful workload storage/application checks. Only then should the missing-telemetry alert resolving be treated as part of the recovery evidence.

## Repair order and upgrade gate

1. Deploy these alerts and capture the firing baseline, including Discord delivery.
2. Repair Scanner database capacity and verify recovery.
3. Investigate and repair `vg-ai`, with data-preserving checks and workload validation.
4. Recheck all alerts, node/operator/MachineConfigPool health, backups, operator compatibility and the Insights certificate recommendation; then select an offered OpenShift update and plan the upgrade.

The highest recommended version during the 2026-12-12 inspection was 4.22.25, from 4.22.15. Re-query recommendations and security errata at upgrade time. No upgrade, storage mutation or restart is included in this alerting change.

## References

- [OpenShift 4.22: managing alerts as an administrator](https://docs.redhat.com/en/documentation/monitoring_stack_for_red_hat_openshift/4.22/html/managing_alerts/managing-alerts-as-an-administrator)
- [Prometheus rule unit testing](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/)
- [ACS configuration and storage](../acs/README.md)
- [Local NVMe LVM storage](../openshift-lvm-storage/README.md)
