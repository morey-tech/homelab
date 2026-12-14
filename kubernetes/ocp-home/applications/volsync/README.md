# VolSync backups on OCP Home

The [ApplicationSet](../../openshift-gitops-config/applications-appset.yaml) builds one `volsync` Application from three [Argo CD sources](https://argo-cd.readthedocs.io/en/stable/user-guide/multiple_sources/).

1. [Kustomize](kustomization.yaml) installs the [controller](controller/kustomization.yaml), CRDs, metrics and alerts. The chart pins VolSync 0.17.0 with Restic 0.19.1.
2. The [local Helm chart](backups/Chart.yaml) defines the repository mounts, ExternalSecrets and ReplicationSources. Its [default inventory](backups/values.yaml) contains only public PVCs.
3. The `private` reference supplies `kubernetes/ocp-home/volsync/values.yaml` from `homelab-private`. Keep private workload names and schedules there. The values file is required. The private inventory lives outside the workload discovery path so it does not create a second Application.

## Coverage

Each inventory maps namespace to claim name to UTC minute of the hour. The initial selection totals 15 active filesystem PVCs and 151 GiB provisioned. Actual backup sizes depend on the contents.

| Public claim | Hourly minute | Recovery check |
|---|---:|---|
| `ccpt/ccpt-db` | 02 | Open the restored database offline and check its integrity |
| `home-assistant/home-assistant-config` | 18 | Check configuration, secrets and recorder database on an isolated copy |
| `immich/immich-postgresql-1` | 34 | Test PostgreSQL recovery with the matching major version and extensions |
| `wingspan-scoring/wingspan-scoring-db` | 50 | Check the restored database and saved scores |

The 11 private entries occupy the other four-minute slots. The chart rejects overlapping minutes. Each new source can start immediately on the first sync. Each mover requests `250m` of CPU and can use up to one CPU. The smaller request lets the scheduler fit more concurrent backups on the single node. Allow for one 1 GiB cache per source and temporary LVMS snapshots and claims. Check thin-pool data and metadata usage during the first run.

The scope excludes the scanner database, caches, downloads, inactive claims, test claims, existing NFS data, VM templates and the raw-block `rhsca/rhel9` disk. Preserve independent NAS protection for shared media, documents and photos.

An LVMS snapshot of a running application is crash-consistent. For SQLite, keep the database and sidecar files together and check a restored copy with `PRAGMA integrity_check`. For CloudNativePG, check that the selected instance still owns the active data PVC after any failover or rebuild. Plan and test native PostgreSQL backups and WAL recovery separately. See the [recovery procedure](restores/README.md).

## Repository layout and credentials

Each enrolled namespace gets one retained static NFSv4 PV and one `restic-repositories` ReadWriteMany claim. They mount `qnap-01.rh-lab.morey.tech:/storage-mass/ocp-home/restic` under `/mnt/repositories`. The 10 GiB binding size does not enforce a quota. The node `ocp-home-01.rh-lab.morey.tech` (`192.168.6.71`) needs NFS access. Only the shared root must exist beforehand.

Each enrolled PVC gets a ReplicationSource and an ExternalSecret. The resulting Secret name is the PVC name prefixed with `restic-`. Restic initializes a directory on its first nonempty backup, for example `/mnt/repositories/ccpt/ccpt-db`. Keep the original path through a restore even if the replacement PVC name changes. All sources use the standard password from Bitwarden Login `022dd396-3054-4af4-8fb8-b52001597372` through `bitwarden-login`. Keep it recoverable independently of OpenShift. Add and verify a new key in every repository before rotating the shared Login.

The namespaces share a mount and a password. Anyone with access to both can read repositories permitted by NFS. Write access to the share can also allow deletion of other backups. Restrict workload access to Secrets and the repository claim. The movers request non-root execution and use the OpenShift namespace identity. Verify snapshot readability, ownership and NFS directory creation, rename, lock and removal permissions on the first run. Investigate failures per claim before changing [mover privileges](https://volsync.readthedocs.io/en/stable/usage/permissionmodel.html).

VolSync copies a temporary CSI snapshot claim, retains 24 hourly, 7 daily, 4 weekly and 3 monthly points, and prunes every seven days. Periods may overlap. Set `retain.last: unlimited` for a manual checkpoint that must preserve all existing recovery points. Omitting retention in [VolSync 0.17.0](https://github.com/backube/volsync/blob/v0.17.0/internal/controller/mover/restic/mover.go#L596-L639) keeps only the latest point.

## Render locally

Run from the public checkout with the sibling private checkout available. The root Kustomization alone renders the controller and temporary cleanup resources. Argo CD renders the backup chart separately.

```bash
app=kubernetes/ocp-home/applications/volsync
inventory=../homelab-private/kubernetes/ocp-home/volsync/values.yaml
kustomize build --enable-helm "$app" >/dev/null
helm lint "$app/backups" -f "$inventory"
helm template volsync "$app/backups" --namespace volsync -f "$inventory" |
  yq -r 'select(.kind == "ReplicationSource") | [.metadata.namespace, .spec.sourcePVC, .spec.trigger.schedule] | @tsv'
```

To enroll another claim, add it to the inventory in the repository that owns the workload. Confirm the claim is mounted, uses filesystem mode and supports the selected CSI snapshot class. Reuse the namespace map for additional claims. New namespaces and workload PVCs must already exist. The controller needs no redeployment.

## Velero cutover

Leave the four existing hourly production labels and both Velero schedules in place during initial enrollment. After the reviewed changes sync, check both repositories' revisions and all 15 sources.

```bash
oc_home() { oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet "$@"; }
oc_home -n openshift-gitops get application volsync -o jsonpath='{.status.sync.revisions}{"\n"}'
oc_home -n volsync rollout status deployment/volsync --timeout=180s
oc_home get externalsecret -A -o wide | grep restic-
oc_home get replicationsource -A -o custom-columns='NAMESPACE:.metadata.namespace,CLAIM:.spec.sourcePVC,RESULT:.status.latestMoverStatus.result,LAST:.status.lastSyncTime,NEXT:.status.nextSyncTime'
oc_home get pvc -A | grep restic-repositories
oc_home -n velero-system get schedules.velero.io
```

1. Confirm every Secret is ready, each mount is bound and the initial and next scheduled movers succeed. Inspect logs for skipped files, permissions, empty repositories and cleanup of temporary volumes. Check the resulting snapshots on QNAP.
2. Verify [offline recovery](restores/README.md) for each migrated application. Check the data with its application or database tooling. A successful mover alone cannot establish application consistency.
3. In a separate reviewed change, remove the hourly labels from [CCPT](../ccpt/pvc.yaml), [Home Assistant](../home-assistant/deployment.yaml), [Immich's inherited metadata](../immich/postgresql-cluster.yaml) and [Wingspan](../wingspan-scoring/pvc.yaml) only after coverage is verified. Check the live PVC labels, especially those managed by CloudNativePG. Preserve Velero history, the independent restore-test namespace and the VM's daily configuration.

[Monitoring](controller/monitoring.yaml) checks the authenticated metrics endpoint and overdue sources. Confirm `up{namespace="volsync",service="volsync-metrics"} == 1` and verify alert delivery. The overdue rule needs an existing source series. Compare the source inventory with Git to detect missing sources.

## Retire the test workload

The non-root mover saved snapshot `9cea5acc` on QNAP. The complete data check and all 344 files matched the stopped writer's audit, including owners and permissions. The separate restore and the LVMS safety snapshot remain available. No in-place overwrite ran.

The first cleanup sync removes the stopped writer, the manual test source, its Secret and the controller-managed cache. It leaves the original PVC and namespace in the workload Application. [The transition manifest](retiring-storage.yaml) replaces the pruning exclusions on the restored PVC, safety snapshot and NFS binding. The static NFS PV keeps its `Retain` policy. The test Application stops creating its namespace automatically.

```bash
oc_home -n backup-test get deployments,jobs,pods,replicationsources,replicationdestinations,pvc,volumesnapshots
oc_home get pv restic-repositories-backup-test -o yaml
oc_home -n openshift-gitops get application backup-test -o yaml
```

After sync, confirm there are no movers or cache claims. Verify the four transition objects have lost `Prune=false` and the test Application no longer has `CreateNamespace=true`. The ApplicationSet uses `create-update`, so deleting the directory alone leaves a stale Application.

In a separate reviewed sync, remove the transition resources and set the test Kustomization to `resources: []`. Verify removal of the local test claims, LVMS safety snapshot, namespace and NFS binding. Preserve the QNAP repositories and existing Velero history, including the independently retained legacy snapshot content.
