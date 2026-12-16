# VolSync backups on OCP Home

The `volsync` Argo CD Application backs up selected LVMS filesystem PVCs to QNAP every hour. For lost data, start with [recovery and rollback](restores/README.md). For routine changes, [render both inventories](#render-locally) and [check the deployed backups](#verify-a-backup).

```mermaid
flowchart LR
    PVC[Application PVC] --> Snap[LVMS CSI snapshot]
    Snap --> Copy[Temporary PVC]
    Copy --> Job[Non-root Restic mover]
    Job -->|NFSv4| Repo[Encrypted QNAP repository]
    BW[Bitwarden Login] --> ESO[ExternalSecret]
    ESO --> Secret[Local repository Secret]
    Secret --> Job
```

## Setup

1. Confirm the workload namespace and mounted source PVC already exist. Check the PVC is `Bound`, uses `Filesystem` mode and supports the LVMS snapshot class. Make room in the thin pool for temporary snapshots, restored claims and a Restic cache per source (1 GiB by default, configurable per claim with `cacheCapacities`).
2. Create the shared directory `qnap-01.rh-lab.morey.tech:/storage-mass/ocp-home/restic` once. Allow NFSv4 access from `ocp-home-01.rh-lab.morey.tech` (`192.168.6.71`). The OpenShift namespace identities need to create directories and create, rename and remove files and locks. Check free space on QNAP. Restic initializes the nested directories on the first nonempty backup.
3. Configure the [External Secrets stores](../../system/external-secrets/secret-stores.yaml). The chart uses the standard password field of Bitwarden Login `022dd396-3054-4af4-8fb8-b52001597372` through `bitwarden-login`. Keep the Login recoverable independently of OpenShift. Verify [private repository credentials](../../openshift-gitops-config/homelab-private-repo-creds.yaml) and the private inventory before enabling the public Application.
4. The [bootstrap Application](../../bootstrap/3-app-of-apps.yaml) reconciles the [ApplicationSet](../../openshift-gitops-config/applications-appset.yaml). Let Argo CD deploy reviewed changes from Git. Inspect the first copy and a later scheduled run, then [test a restore](restores/README.md).

Run these checks from a Dev Spaces admin workspace. The helper below targets OCP Home explicitly.

```bash
oc_home() { oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet "$@"; }
oc_home get nodes
oc_home get storageclass lvms-lvm-nvme1n1-vg
oc_home get volumesnapshotclass lvms-lvm-nvme1n1-vg
oc_home -n ccpt get pvc ccpt-db -o wide
oc_home get clustersecretstore bitwarden-login
oc_home -n openshift-gitops get externalsecret github-homelab-private
```

## How Argo CD combines the repositories

The [three sources](https://argo-cd.readthedocs.io/en/stable/user-guide/multiple_sources/) belong to one Application. The first two use the public repository at `HEAD`.

| Source | What Argo CD does |
|---|---|
| [Kustomize](kustomization.yaml) | Renders the [VolSync 0.17.0 controller](controller/kustomization.yaml), CRDs, metrics and alerts. The mover includes Restic 0.19.1. |
| [Helm chart](backups/Chart.yaml) | Loads [public values](backups/values.yaml), then merges `$private/kubernetes/ocp-home/volsync/values.yaml`. |
| `homelab-private` at `HEAD` | Supplies the required values file via `ref: private`. The reference has no manifest path. Its inventory sits outside the private `applications/*` discovery path. |

Changes to either inventory can start backups on the next sync. Keep private names, schedules and temporary recovery requests in the private checkout. The chart generates the following resources without changing workload manifests.

| Scope | Generated resources | Example |
|---|---|---|
| Per namespace | One [static NFS PV and RWX PVC](backups/templates/repositories.yaml) prebound to each other | `restic-repositories-ccpt` and `ccpt/restic-repositories` |
| Per source PVC | One [ExternalSecret and ReplicationSource](backups/templates/sources.yaml) | `ccpt/restic-ccpt-db` and `ccpt/ccpt-db` |
| Per repository | One namespace-local Secret created by External Secrets Operator | `RESTIC_REPOSITORY=/mnt/repositories/ccpt/ccpt-db` and the shared `RESTIC_PASSWORD` |

Every NFS binding points at the same shared root. Its 10 GiB capacity is for binding only. Kubernetes claims are namespaced, so movers in different namespaces cannot reuse one PVC. VolSync [reads both keys from one local Secret](https://github.com/backube/volsync/blob/v0.17.0/internal/controller/mover/restic/mover.go#L390-L391). Each ExternalSecret refreshes hourly. Keep the original repository path during restores, even after replacing the PV.

Anyone with the password and NFS read access can read the repositories allowed by NFS. Write access can allow deletion across repositories. Restrict access to the share and Secrets. Add and verify a new key in every repository before rotating the shared Login.

## Coverage and retention

The initial inventory selects 15 filesystem claims with 151 GiB provisioned. Measure actual space on the NAS. Each namespace maps PVC names to unique UTC minutes of the hour. The 11 private claims occupy the other four-minute slots.

| Public claim | Minute | Recovery check |
|---|---:|---|
| `ccpt/ccpt-db` | 02 | Open the restored SQLite database offline and check integrity |
| `home-assistant/home-assistant-config` | 18 | Check configuration, secrets and recorder database in isolation |
| `immich/immich-postgresql-1` | 34 | Verify PostgreSQL recovery with matching versions and extensions |
| `wingspan-scoring/wingspan-scoring-db` | 50 | Check the database and saved scores |

- New sources can all start immediately. Each mover requests `250m` CPU and `256Mi` memory, with limits of one CPU and `2Gi`. Jobs may queue on the single node. Check LVMS data and metadata usage as well as available CPU.
- Restic keeps 24 hourly, 7 daily, 4 weekly and 3 monthly recovery points. Periods can overlap. The mover runs `forget` after backup and prunes unused data at seven-day intervals. For manual checkpoints, read the [retention warning](restores/README.md#cutover-or-in-place-recovery).
- Live disk snapshots are crash-consistent. Keep SQLite sidecars with the database. For CloudNativePG, recheck the active data PVC after failover or rebuild and test native PostgreSQL backups and WAL recovery separately.
- Exclusions include the ACS scanner database, caches, downloads, inactive claims, templates and test claims. Keep independent backups for shared media, documents and photos on NFS.

## Render locally

From the public checkout with `homelab-private` alongside it, use Kustomize with Helm enabled, Helm and `yq` v4. A Kustomize build alone renders only the controller and monitoring.

```bash
app=kubernetes/ocp-home/applications/volsync
inventory=../homelab-private/kubernetes/ocp-home/volsync/values.yaml
kustomize build --enable-helm "$app" >/dev/null
helm lint --strict "$app/backups" -f "$inventory"
helm template volsync "$app/backups" --namespace volsync -f "$inventory" |
  yq -r 'select(.kind == "ReplicationSource") | [.metadata.namespace, .spec.sourcePVC, .spec.trigger.schedule] | @tsv'
```

To enroll a claim, add it under `claims` in the repository that owns the workload. Reuse the namespace map for additional PVCs and choose a free minute from 0 through 59. Check for collisions across both inventories. The chart rejects invalid or duplicate minutes. Wait for the source PVC to exist before pushing its inventory change. The controller needs no redeployment.

To retire a claim, verify its final recovery point, record its repository path and check for active jobs and restores. Removing the entry also removes the generated ExternalSecret and its owned Secret. Keep the NFS binding if another claim uses it. The PV and PVC have `Prune=false,Delete=false`. To retire the last binding, first sync a reviewed change lifting those exclusions **only on that pair**, verify the live annotations, then remove the binding in a later sync. Keep the PV reclaim policy `Retain` and preserve the NAS data.

## Verify a backup

Use `oc_home` from [Setup](#setup). Confirm the public revision twice and the private revision once. Compare the rendered inventory to the live sources. Argo CD health alone cannot establish that Restic copied the files.

```bash
oc_home -n openshift-gitops get application.argoproj.io volsync -o jsonpath='{.status.sync.revisions}{"\n"}'
oc_home -n volsync rollout status deployment/volsync --timeout=180s
oc_home get externalsecret -A -l app.kubernetes.io/instance=volsync
oc_home get pvc -A -l app.kubernetes.io/instance=volsync
oc_home get replicationsource -A -o custom-columns='NAMESPACE:.metadata.namespace,CLAIM:.spec.sourcePVC,RESULT:.status.latestMoverStatus.result,LAST:.status.lastSyncTime,NEXT:.status.nextSyncTime'
oc_home -n ccpt get replicationsource ccpt-db -o jsonpath='{.status.latestMoverStatus.logs}{"\n"}'
oc_home -n ccpt get jobs,pods,pvc,volumesnapshots
```

1. Confirm each ExternalSecret is Ready, each mount is Bound and the controller is available. A source may start before credentials or storage finish reconciling.
2. Look for `Successful`, a recent `lastSyncTime` and the next scheduled time. Inspect logs for the snapshot ID, skipped files, empty input and retention errors. During a failure, check pod events and `oc_home -n ccpt logs job/volsync-src-ccpt-db --all-pods` before cleanup. Check that temporary snapshot claims disappear after success. The cache can remain.
3. Verify the repository with Restic and restore a sample to an isolated destination. Test an older point too. Record the snapshot IDs, hashes, ownership and database checks for each recovery drill.

## Mover alerts

Platform Prometheus evaluates the [VolSync rules](controller/monitoring.yaml) in the monitored `volsync` namespace. The controller exposes backup health over authenticated TLS. The Job rules use kube-state-metrics across workload namespaces and match Jobs controlled by a ReplicationSource or ReplicationDestination. The mover rules evaluate every 30 seconds. [OCP Home Alertmanager](../../system/openshift-monitoring/README.md#volsync-notifications) routes these four warnings and their resolutions to Discord.

| Alert | When it fires | First check |
|---|---|---|
| `VolSyncJobFailed` | The Job has a true Failed condition or at least two failed pods before success. Stays firing for three minutes after the signal clears to bridge retries. | Inspect the failed pods, especially the end of the log after the snapshot was saved. |
| `VolSyncJobStuck` | An unfinished Job is at least 30 minutes old for two minutes. The failure signal takes precedence. | Check progress, scheduling, PVC events, snapshot readiness and NFS access. A large initial backup can still be making progress. |
| `VolSyncBackupOutOfSync` | The controller reports a Restic source overdue for 15 minutes. | Check the source's last success and next scheduled time, even if no Job exists. |
| `VolSyncMetricsUnavailable` | The controller scrape is down or missing for 10 minutes. | Check the controller, metrics Service, ServiceMonitor, TLS and monitoring permissions. |

In OpenShift **Observe → Metrics**, query `volsync_job:age_seconds / 60` for elapsed minutes or `volsync_job:failed` for the current failure signal. `volsync_job:unfinished` includes pending movers and gaps between retries with zero active pods. It excludes Jobs with a successful pod or parallelism set to zero. These series disappear after cleanup. Short-lived Jobs may finish between scrapes. Compare live sources against both Git inventories to detect missing sources.

Use the alert's `namespace`, `job_name`, `owner_kind` and `owner_name` to find the affected mover. For example, while a CCPT backup is running, use the helper from [Setup](#setup).

```bash
oc_home -n ccpt describe job volsync-src-ccpt-db
oc_home -n ccpt get pods -l job-name=volsync-src-ccpt-db -o wide
oc_home -n ccpt logs job/volsync-src-ccpt-db --all-pods --prefix --tail=40
oc_home -n ccpt get pvc,volumesnapshots
oc_home -n ccpt get replicationsource ccpt-db -o jsonpath='{.status.latestMoverStatus.logs}{"\n"}'
```

If the Job has gone, check the source or destination status. A lock error during `forget` can follow a successful snapshot. Follow the [lock procedure](#repository-locks) before changing the Job or its source.

Run the [synthetic tests](checks/movers.test.yaml) from the public repository root with `promtool` and `yq`. They cover backoff, terminal failure, a stalled restore, duplicate scrapes, pause, successful recovery and unrelated Jobs.

```bash
(
  set -eu
  app=kubernetes/ocp-home/applications/volsync
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  yq 'select(.kind == "PrometheusRule") | .spec' "$app/controller/monitoring.yaml" > "$work/rules.yaml"
  cp "$app/checks/movers.test.yaml" "$work/"
  promtool check rules "$work/rules.yaml"
  promtool test rules "$work/movers.test.yaml"
)
```

## Troubleshooting

| Symptom | Check |
|---|---|
| Pod rejected by an SCC or files unreadable | Production movers run as non-root with the namespace identity and `OnRootMismatch`. Inspect UID, GID, file modes and NFS permissions. Do not enable privileged movers across namespaces to fix one claim. |
| Pending mover or unbound cache | Check pod scheduling events, available CPU, LVMS capacity and the snapshot class. A queued mover can delay a PVC using `WaitForFirstConsumer`. |
| Snapshot saved but Job failed | Check `forget`, `prune` and [repository locks](#repository-locks). A saved snapshot can coexist with a failed retention step. |
| Restore relabel or metadata mismatch | Follow the [OpenShift verification steps](restores/README.md#verify-the-restored-files). |

### Repository locks

Changing mover settings during a transfer can replace a running Job and leave a lock behind. Plan such edits between runs. Capture the pod name and timestamp from the lock error. Check that pod, all active backup and restore jobs, and any external Restic sessions against the same repository. Wait for active work to finish.

For an abandoned lock created on another host, [Restic 0.19.1](https://github.com/restic/restic/blob/v0.19.1/internal/restic/lock.go) considers it stale after more than 30 minutes without refresh. Age alone does not remove it. After verifying the repository is idle, add a temporary top-level entry in the inventory owning the claim. For example, a request for CCPT would look like this.

```yaml
unlocks:
  ccpt/ccpt-db: "stale-lock-20261214T120000Z"
```

Use a unique request string for each incident. The chart passes it to `spec.restic.unlock` only on that source. [VolSync runs normal `restic unlock`](https://github.com/backube/volsync/blob/v0.17.0/mover-restic/entry.sh) before the next triggered backup. The request does not trigger a backup itself. Do not force removal of all locks. Wait for a completed backup with `status.restic.lastUnlocked` matching the request, verify retention succeeded, then remove the entry through GitOps.

```bash
oc_home -n ccpt get jobs,pods,replicationdestinations
oc_home -n ccpt get replicationsource ccpt-db \
  -o jsonpath='{.spec.restic.unlock}{"\t"}{.status.restic.lastUnlocked}{"\t"}{.status.latestMoverStatus.result}{"\n"}'
```

## Velero cutover

The [hourly](../../system/velero/schedule-hourly.yaml) and [daily](../../system/velero/schedule-daily.yaml) Velero schedules set `spec.paused: true`. After GitOps sync, Velero stops creating scheduled backups. Existing backups keep their original seven-day TTL and remain available for restore until expiration. The hourly selector also covered the independent Wingspan restore-test claim, which is outside the VolSync inventory.

At cutover review on 2026-12-15, all 15 VolSync sources reported successful backups. The documented restore rehearsal used test data. Use the [recovery checks](#coverage-and-retention) to validate production data. The daily label for the raw-block `rhsca/rhel9` disk existed only in the VM's DataVolume template. The live VM, DataVolume and PVC lacked the selector label, and the latest daily backup reported no CSI snapshots.

At review, automatic sync was disabled for `velero-system` and its Deployment had existing drift. After pushing, select just the two `Schedule` resources for sync in Argo CD. Verify that both report `PAUSED=true` and that their last backup timestamps stay fixed across the next scheduled times.

```bash
oc_home -n velero-system get schedules.velero.io -o custom-columns='NAME:.metadata.name,PAUSED:.spec.paused,LAST:.status.lastBackup'
oc_home -n velero-system get backups.velero.io
```

To resume a schedule, set its `spec.paused` to `false` through GitOps. Check its label selector against the live resources, then verify the next backup includes the intended volumes.
