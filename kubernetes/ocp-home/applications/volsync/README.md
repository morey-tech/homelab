# VolSync backups on OCP Home

The `volsync` Argo CD Application installs the controller and all scheduled backups on its first sync. VolSync runs an initial backup when it sees a new source, then follows the schedule.

The [first restore](restores/verify-1d663750/kustomization.yaml) verified all 344 files from snapshot `1d663750` on `backup-test-data-restored`. The [in-place rehearsal](restores/rehearsal/README.md) uses the original `backup-test-data` claim throughout. The first sync stops the writer and pauses its hourly VolSync backups. The overwrite and rollback require separate GitOps changes. See the [recovery procedure](restores/README.md) for other restores.

| Source PVC | Schedule | QNAP directory under `/storage-mass/ocp-home/restic` | Secret |
|---|---|---|---|
| [backup-test/backup-test-data](backups/backup-test/replication-source.yaml) | Hourly at :17 UTC | `backup-test/backup-test-data` | [restic-backup-test-data](backups/backup-test/repository-secret.yaml) |

The source is a 1 GiB LVMS filesystem claim originally bound to `pvc-649952f4-9113-4cf3-bc43-d1acbd0fc384`. VolSync takes a CSI snapshot, creates a temporary PVC from it and runs restic against that copy. It keeps 24 hourly, 7 daily, 4 weekly and 3 monthly recovery points, with pruning every 7 days. Retention periods can overlap. Velero keeps its own schedules and snapshots.

## QNAP setup

The [repository volume](backups/backup-test/repository-volume.yaml) mounts the existing NFSv4 directory `qnap-01.rh-lab.morey.tech:/storage-mass/ocp-home/restic` at `/mnt/repositories`. Only this shared root needs to exist on QNAP. On the first backup with data, restic creates both the namespace and PVC directories in `/mnt/repositories/backup-test/backup-test-data` and initializes the encrypted repository there.

Allow NFSv4 access from `ocp-home-01.rh-lab.morey.tech` (`192.168.6.71`). Verify that the effective NAS identity after root squashing can create directories, write and rename files, take locks and remove files. The static PV's 10 GiB capacity is for Kubernetes binding. QNAP controls actual space and quotas.

Every namespace with a repository claim mounts the same tree. Separate passwords protect each repository's contents, but a pod with write access to the shared root may be able to delete another namespace's backups.

The `bitwarden-login` ClusterSecretStore reads the standard password of Login item `022dd396-3054-4af4-8fb8-b52001597372`. External Secrets supplies `RESTIC_PASSWORD` and the fixed `RESTIC_REPOSITORY` path. Keep the password recoverable outside the cluster. To rotate it, add and verify a new restic key before updating the Bitwarden item.

## GitOps layout

`applications-appset` discovers [this directory](kustomization.yaml) and creates the `volsync` namespace. Each child Kustomization sets its own namespace. The [controller chart](controller/kustomization.yaml) pins VolSync 0.17.0 with restic 0.19.1. Argo CD uses server-side apply for the CRDs and syncs the source in wave 10 after the controller, storage and ExternalSecret.

| Scope | Resources |
|---|---|
| Cluster | One controller installation, VolSync CRDs, RBAC and controller-managed mover SCC. Each static NFS PV binds to one claim. |
| Protected namespace | One `restic-repositories` ReadWriteMany PVC backed by its own retained NFS PV. All sources in the namespace can reuse this mount. |
| Protected filesystem PVC | One ReplicationSource and one ExternalSecret that produces a repository Secret in the source namespace. Each source uses a distinct directory and credential. |

The workload Application owns its [Namespace](../backup-test/namespace.yaml). The `volsync.backube/privileged-movers` annotation lets VolSync grant its mover service accounts the SCC required for UID 0 and file ownership preservation. It affects all VolSync movers in that namespace. The controller runs as a non-root OpenShift UID. The [mover SCC](https://github.com/backube/volsync/blob/v0.17.0/cmd/openshift/mover_scc.yaml) permits PVCs and excludes inline NFS volumes.

## Add a backup

Creating a PV or PVC alone does not enroll it. A new source is a Git change in this Application. No controller redeployment is needed.

1. For a new namespace, copy [the namespace configuration](backups/backup-test/kustomization.yaml) into a sibling directory under `backups/`. Update the namespace, PV name, claim reference and PVC volume name. Keep the NFS path at `/storage-mass/ocp-home/restic`. Add the directory to the [root Kustomization](kustomization.yaml). Configure the mover annotation in the workload's Namespace when root access is needed. For additional PVCs in that namespace, reuse the same repository claim.
2. For each source, configure a uniquely named ExternalSecret and ReplicationSource. Set the source PVC, Bitwarden item and Secret name. Set `RESTIC_REPOSITORY` to the original namespace and PVC name under `/mnt/repositories`, as in [the backup-test Secret](backups/backup-test/repository-secret.yaml). Preserve that path for recovery if the PVC or PV is replaced.
3. Check snapshot support, cache space and application consistency. Stagger schedules on the single node. A filesystem snapshot alone provides no database consistency guarantee. The `rhsca/rhel9` raw-block VM needs a separate recovery design.

## Validation

Render locally from the repository root, review the changes and let Argo CD reconcile after the approved commits are pushed.

```bash
kustomize build --enable-helm kubernetes/ocp-home/applications/volsync > /tmp/ocp-home-volsync.yaml
kustomize build kubernetes/ocp-home/applications/backup-test
```

Check the deployed resources from Dev Spaces.

```bash
oc_home() { oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet "$@"; }
oc_home get nodes
oc_home -n openshift-gitops get application volsync backup-test
oc_home -n volsync rollout status deployment/volsync --timeout=180s
oc_home get scc volsync-privileged-mover
oc_home -n backup-test get externalsecret restic-backup-test-data
oc_home -n backup-test get replicationsource backup-test-data -o yaml
oc_home -n backup-test get jobs,pods,pvc,volumesnapshots
oc_home -n backup-test get events --sort-by=.lastTimestamp
```

For the restore test, confirm the mover selected snapshot `1d663750` and the Job verified all 344 files. Check the mode result separately. The Job distinguishes exact snapshot permissions from the [expected change on this OpenShift mount](restores/README.md#file-modes-on-openshift).

```bash
oc_home -n backup-test get replicationdestination backup-test-data-restored -o yaml
oc_home -n backup-test logs job/verify-mounted-restore-1d663750
```

The Job above verified the separate claim. Use the [in-place checks](restores/rehearsal/README.md) to verify the original claim and its rollback. Keep the first restored PVC and the safety snapshot until the original data and the next hourly backup have been verified.

Confirm the ExternalSecret is Ready, the NFS claim is Bound and `status.lastSyncTime` advances with `status.nextSyncTime` scheduled. Check worker logs and temporary snapshot/PVC cleanup. A 1 GiB cache PVC can persist between runs. Check the QNAP repository and [test both recovery points](restores/README.md) before relying on the backup.

[Platform monitoring](controller/monitoring.yaml) scrapes the authenticated endpoint using OpenShift service CA verification. Expect `up{namespace="volsync",service="volsync-metrics"}` to equal 1. `VolSyncMetricsUnavailable` warns after 10 minutes without a healthy scrape. `VolSyncBackupOutOfSync` warns when a restic source stays out of sync for 15 minutes. Check alert delivery through existing cluster routing. The latter rule depends on an existing source series and cannot detect a deleted source.

See [VolSync restic configuration](https://volsync.readthedocs.io/en/stable/usage/restic/index.html), [additional mover volumes](https://volsync.readthedocs.io/en/stable/usage/movervolumes.html) and [mover permissions](https://volsync.readthedocs.io/en/stable/usage/permissionmodel.html).
