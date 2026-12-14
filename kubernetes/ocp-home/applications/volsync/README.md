# VolSync backups on OCP Home

The current GitOps test runs [one manual non-root backup](backups/backup-test/nonroot.yaml) of the stopped `backup-test/backup-test-data` writer's 1 GiB LVMS claim. The original PV is `pvc-649952f4-9113-4cf3-bc43-d1acbd0fc384`. The first restore verified 344 files on a separate PVC. The [in-place rehearsal](restores/rehearsal/README.md) stopped after the original claim matched rollback snapshot `8b815f60`. No overwrite ran.

## Run one non-root backup

The two Applications reconcile independently. Use two separate pushes and syncs.

1. Sync only the `backup-test` change to set [privileged movers](../backup-test/namespace.yaml) to `"false"`. Verify that the writer has zero replicas, the old sources and destinations are paused and no mover pod is running. Do not enable the new source until this check passes.
2. Watch for the new pod, then sync the `volsync` change. It removes the rehearsal sources, destinations, Jobs and their ExternalSecrets from the build. It retains the original and restored PVCs, safety snapshot and NFS binding. The new source uses a fresh service account and cache. It snapshots the original PVC and writes only to `backup-test/backup-test-data-nonroot`. Existing QNAP snapshots and Velero schedules remain intact.

```bash
oc_home() { oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet "$@"; }
oc_test() { oc_home -n backup-test "$@"; }
oc_home -n openshift-gitops get application volsync backup-test
oc_home get namespace backup-test -o go-template='{{index .metadata.annotations "volsync.backube/privileged-movers"}}{{"\n"}}'
oc_test get deployment backup-test
oc_test get replicationsources,replicationdestinations -o custom-columns='NAME:.metadata.name,PAUSED:.spec.paused'
oc_test get pods,pvc,volumesnapshots
# Start before the second sync. The controller removes the mover pod after success.
oc_test get pods -w -l job-name=volsync-src-backup-test-nonroot \
  -o custom-columns='NAME:.metadata.name,SCC:.metadata.annotations.openshift\.io/scc,POD_UID:.spec.securityContext.runAsUser,CONTAINER_UID:.spec.containers[0].securityContext.runAsUser,NONROOT:.spec.securityContext.runAsNonRoot'
```

Require a nonzero effective UID, the normal restricted SCC and no privileged mover grant. Check the completed manual trigger in another shell with the same functions.

```bash
oc_test get externalsecret restic-backup-test-nonroot
oc_test get replicationsource backup-test-nonroot -o yaml
oc_test get jobs,pods,pvc,volumesnapshots
oc_test get events --sort-by=.lastTimestamp
```

Require `status.lastManualSync: nonroot-1`, a successful mover, a new snapshot ID and 344 files. The trigger stays unchanged after success. No hourly schedule is active. Confirm the temporary snapshot and data PVC were released. A 1 GiB cache may persist.

Run [standalone recovery](restores/README.md#verify-the-repository-outside-kubernetes) on the **non-root** repository. Compare the restored data with the [original audit](restores/rehearsal/README.md#3-prove-rollback-is-possible-before-overwriting) outside OpenShift, preserving numeric owners. The final line of `test-20261214.txt` must end at 22:07:16 UTC.

```bash
(
  set -euo pipefail
  cd "${recovery_dir:?}"
  export LC_ALL=C
  set -- test-*.txt
  test "$#" -eq 344
  sha256sum "$@" | sha256sum
  stat -c '%n %u %g %a %s' "$@" | sha256sum
  tail -n 1 test-20261214.txt
)
```

Stop on missing files, a digest mismatch, changed permissions or NFS errors. Inspect snapshot ownership and the NAS directory permissions before expanding coverage. A pass here establishes access only for this claim. Production data may have different owners.

## QNAP setup

The [repository volume](backups/backup-test/repository-volume.yaml) mounts the existing NFSv4 directory `qnap-01.rh-lab.morey.tech:/storage-mass/ocp-home/restic` at `/mnt/repositories`. Only this shared root needs to exist on QNAP. On the first backup with data, restic creates both the namespace and PVC directories in `/mnt/repositories/backup-test/backup-test-data-nonroot` and initializes the encrypted repository there.

Allow NFSv4 access from `ocp-home-01.rh-lab.morey.tech` (`192.168.6.71`). Verify that the effective NAS identity after root squashing can create directories, write and rename files, take locks and remove files. The static PV's 10 GiB capacity is for Kubernetes binding. QNAP controls actual space and quotas.

Every namespace with a repository claim mounts the same tree. A pod with write access to the shared root may be able to delete another namespace’s backups. The test repositories use the same Bitwarden Login.

The `bitwarden-login` ClusterSecretStore reads the standard password of Login item `022dd396-3054-4af4-8fb8-b52001597372`. External Secrets supplies `RESTIC_PASSWORD` and the fixed `RESTIC_REPOSITORY` path. Keep the password recoverable outside the cluster. To rotate it, add and verify a new restic key before updating the Bitwarden item.

## GitOps layout

`applications-appset` discovers [this directory](kustomization.yaml) and creates the `volsync` namespace. Each child Kustomization sets its own namespace. The [controller chart](controller/kustomization.yaml) pins VolSync 0.17.0 with restic 0.19.1. Argo CD uses server-side apply for the CRDs and syncs the source in wave 10 after the controller, storage and ExternalSecret.

| Scope | Resources |
|---|---|
| Cluster | One controller installation, VolSync CRDs, RBAC and controller-managed mover SCC. Each static NFS PV binds to one claim. |
| Protected namespace | One `restic-repositories` ReadWriteMany PVC backed by its own retained NFS PV. All sources in the namespace can reuse this mount. |
| Protected filesystem PVC | One ReplicationSource and one ExternalSecret that produces a repository Secret in the source namespace. Each source uses a distinct directory and Secret. |

The workload Application owns its [Namespace](../backup-test/namespace.yaml). The namespace-wide `volsync.backube/privileged-movers` opt-in is disabled for this test. The mover requests `runAsNonRoot: true` and lets OpenShift assign the UID. The controller runs as a non-root OpenShift UID. The [mover SCC](https://github.com/backube/volsync/blob/v0.17.0/cmd/openshift/mover_scc.yaml) permits PVCs and excludes inline NFS volumes.

## Add a backup

Creating a PV or PVC alone does not enroll it. A new source is a Git change in this Application. No controller redeployment is needed.

1. For a new namespace, use a sibling directory under `backups/` with the [repository volume](backups/backup-test/repository-volume.yaml). Update the namespace, PV name, claim reference and PVC volume name. Keep the NFS path at `/storage-mass/ocp-home/restic`. Add the directory to the [root Kustomization](kustomization.yaml). For additional PVCs in that namespace, reuse the same repository claim.
2. For each source, configure a uniquely named ExternalSecret and ReplicationSource. Set the source PVC, Bitwarden item and Secret name. Set `RESTIC_REPOSITORY` to the original namespace and PVC name under `/mnt/repositories`, as in [the backup-test Secret](backups/backup-test/repository-secret.yaml). Preserve that path for recovery if the PVC or PV is replaced.
3. The [previous hourly source](backups/backup-test/replication-source.yaml) illustrates retention and the schedule. Its root settings are excluded from the active build. Keep `retain.last: unlimited` for the isolated one-time test. Check snapshot support, cache space and application consistency. Stagger schedules on the single node. A filesystem snapshot alone provides no database consistency guarantee. The `rhsca/rhel9` raw-block VM needs a separate recovery design.

## Validation

Render locally from the repository root, review the changes and let Argo CD reconcile after the approved commits are pushed.

```bash
kustomize build --enable-helm kubernetes/ocp-home/applications/volsync > /tmp/ocp-home-volsync.yaml
kustomize build kubernetes/ocp-home/applications/backup-test
```

[Platform monitoring](controller/monitoring.yaml) scrapes the authenticated endpoint using OpenShift service CA verification. Expect `up{namespace="volsync",service="volsync-metrics"}` to equal 1. `VolSyncMetricsUnavailable` warns after 10 minutes without a healthy scrape. `VolSyncBackupOutOfSync` warns when a restic source stays out of sync for 15 minutes. Check alert delivery through existing cluster routing. The latter rule depends on an existing source series and cannot detect a deleted source.

See [VolSync restic configuration](https://volsync.readthedocs.io/en/stable/usage/restic/index.html), [additional mover volumes](https://volsync.readthedocs.io/en/stable/usage/movervolumes.html) and [mover permissions](https://volsync.readthedocs.io/en/stable/usage/permissionmodel.html).
