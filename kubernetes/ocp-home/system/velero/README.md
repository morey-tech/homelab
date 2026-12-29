# Retire Velero on OCP Home

Keep this directory after removing the manifests. The [system ApplicationSet](../../openshift-gitops-config/system-appset.yaml) uses `create-update`. The README gives `velero-system` a valid source with zero desired resources so Argo CD can prune the old installation. The empty Application no longer requests a privileged namespace.

On 2026-12-29 the last daily and hourly backups were from December 14 and 15 respectively. Their seven-day retention had elapsed. All 15 [VolSync sources](../../applications/volsync/README.md#verify-a-backup) recorded 168 syncs each over the previous week with no missed intervals.

## 1. Prepare the paused schedules

Keep automatic sync disabled for `velero-system`. In [Argo CD](https://cluster-argocd-server-openshift-gitops.apps.ocp-home.rh-lab.morey.tech/applications/openshift-gitops/velero-system), select the pushed **preparation commit** that still contains both schedules. Sync only `Schedule/daily-backup` and `Schedule/hourly-backup` with pruning off. This avoids the chart's CRD upgrade hooks.

```bash
oc_home() { oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet "$@"; }
oc_home -n velero-system get schedules.velero.io -o json | jq -e '
  ([.items[].metadata.name] | sort) == ["daily-backup", "hourly-backup"] and
  all(.items[]; .spec.paused == true and
    .metadata.annotations["argocd.argoproj.io/sync-options"] == "SkipDryRunOnMissingResource=true" and
    .metadata.annotations["argocd.argoproj.io/compare-options"] == null)'
oc_home -n velero-system get backups.velero.io,restores.velero.io,datauploads.velero.io,datadownloads.velero.io
oc_home get replicationsources.volsync.backube -A -o custom-columns='NAMESPACE:.metadata.namespace,CLAIM:.spec.sourcePVC,RESULT:.status.latestMoverStatus.result,LAST:.status.lastSyncTime'
```

Proceed only after the schedule check returns `true`, all sources have recent successes, and no active transfers, restores or unexpired backups depend on Velero. If both commits are on `main`, use the preparation commit SHA for this sync before returning to `HEAD`.

## 2. Prune the installation

After the removal commit is pushed, review the `velero-system` prune list at that revision. Keep automatic sync disabled. Check the 12 installation resources and any remaining hooks separately.

- The installation includes the two schedules, the `nfs` BackupStorageLocation, Deployment, DaemonSet, Service, `velero-server` ServiceAccount, maintenance ConfigMap, Role, RoleBinding and the `velero-server` and `velero-privileged-scc` ClusterRoleBindings.
- On 2026-12-29 a full sync stalled pulling `bitnamilegacy/kubectl:1.35`. Terminating it removed the upgrade Job but left the `velero-server-upgrade-crds` ServiceAccount and the `velero-upgrade-crds` ClusterRole and ClusterRoleBinding. The binding grants cluster-wide CRD write access. Verify that the Job is gone and that Argo CD still tracks each remaining hook under `velero-system` before including it in the removal.

Sync the reviewed installation resources with pruning enabled. Include the three identified hooks if Argo CD offers them for pruning. Stop if the selection includes any backup, namespace, CRD, PVC or snapshot.

The workload Applications remove the old selectors. Sync just the `lvms-lvm-nvme1n1-vg` VolumeSnapshotClass in `openshift-storage-system` if automatic sync is disabled. Its only change should be removal of the Velero label. Never prune or replace the class.

```bash
oc_home -n velero-system get schedules.velero.io,backupstoragelocations.velero.io,deploy,ds,svc,sa,cm,role,rolebinding,jobs,pods -l 'app.kubernetes.io/instance in (velero-system,velero)'
oc_home get clusterrolebinding velero-server velero-privileged-scc velero-upgrade-crds --ignore-not-found
oc_home get clusterrole velero-upgrade-crds --ignore-not-found
oc_home get volumesnapshotclass lvms-lvm-nvme1n1-vg
oc_home get pvc -A -l backup.velero.io/schedule
oc_home -n openshift-gitops get applications.argoproj.io velero-system openshift-storage-system volsync
```

The first three commands should return no resources. If any hook remains, report it for separate cleanup before declaring retirement complete. Check for residual labels on operator-managed resources separately from the excluded Wingspan test claim. [Verify the next hourly backup](../../applications/volsync/README.md#verify-a-backup) for each source after the storage sync.

## Retained data and rollback

Leave the namespace, OADP-labeled CRDs, test Kopia repository, old CSI snapshots and `qnap-01.rh-lab.morey.tech:/storage-mass/ocp-home/velero` for separate review. The Wingspan restore-test PVC references an old snapshot. The expired `hourly-backup-20260623070022` reported a missing directory during deletion and retains its own prune protection. It can keep the Application health at `Progressing` even after the workload is gone.

For rollback, revert the removal and preparation changes through reviewed GitOps commits. Verify the original schedule protections, paused state, storage location and selectors before considering a separate change to resume backups. Reinstalling Velero cannot recover expired backups. Use the [VolSync recovery guide](../../applications/volsync/restores/README.md) for PVC data.
