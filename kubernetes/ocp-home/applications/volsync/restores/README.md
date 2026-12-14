# Restore backup-test data

For the [non-root backup test](../README.md#run-one-non-root-backup), verify the new repository outside Kubernetes. The [in-place rehearsal](rehearsal/README.md) stopped after the initial audit. Its manifests are inactive. The separate-claim example target already holds the first restore.

Keep the original path and password for each backup. The new test uses `backup-test-data-nonroot`, the rollback backup uses `backup-test-data` and the replacement uses `backup-test-data-restored`.

## Verify the repository outside Kubernetes

Use a Linux host with NFS access and restic 0.19.1 or a compatible newer version. Run while the mover is idle. Restic needs access to repository locks. Retrieve the Login password for Bitwarden item `022dd396-3054-4af4-8fb8-b52001597372` independently of OpenShift. Run the restore with sufficient local privileges to preserve ownership.

```bash
sudo mkdir -p /mnt/ocp-home-restic
sudo mount -t nfs -o vers=4,hard \
  qnap-01.rh-lab.morey.tech:/storage-mass/ocp-home/restic \
  /mnt/ocp-home-restic
recovery_dir=$(mktemp -d /tmp/backup-test-restore.XXXXXX)
(
  set -eu
  export RESTIC_REPOSITORY=/mnt/ocp-home-restic/backup-test/backup-test-data-nonroot
  read -r -s -p 'Restic password from Bitwarden: ' RESTIC_PASSWORD
  printf '\n'
  export RESTIC_PASSWORD
  restic snapshots
  restic check --read-data
  read -r -p 'Snapshot ID or latest: ' snapshot_id
  restic ls "$snapshot_id"
  restic restore "$snapshot_id" --target "${recovery_dir:?}" --verify
  find "$recovery_dir" -name 'test-*.txt' -exec stat -c '%u:%g %a %s %n' {} +
)
sudo umount /mnt/ocp-home-restic
```

Compare the latest and an earlier snapshot in separate empty directories. Each file should contain timestamped writer entries up to that backup. Verify the expected files exist before requesting a cluster restore. An incorrect empty repository path can result in a mover completing without recovering any files.

## Restore into a separate PVC through GitOps

The following procedure describes the earlier test. Its Secret and destination are no longer in the active build. Recheck the repository, mover permissions and cutoff before reusing any example.

1. Check that the [target PVC](backup-test/pvc.yaml) name is unused. The example uses `backup-test-data-restored` with 1 GiB of LVMS storage. The [destination](backup-test/replication-destination.yaml) references the existing `restic-repositories` claim and `restic-backup-test-data` Secret in `backup-test`.
2. Choose the point in time. `previous: 0` selects the latest eligible snapshot, and `previous: 1` selects the preceding one. Use `restoreAsOf` with an RFC 3339 timestamp to anchor the selection while hourly backups continue. For another restore, choose a fresh destination name, empty PVC and unique manual trigger.
3. Add `- restores/backup-test` under `resources` in the [root Kustomization](../kustomization.yaml). Review the rendered changes and deploy through the usual commit, human push and Argo CD workflow. The existing writer continues using its original claim.

```bash
kustomize build --enable-helm kubernetes/ocp-home/applications/volsync > /tmp/ocp-home-volsync.yaml
```

Check the deployed restore from Dev Spaces.

```bash
oc_home() { oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet "$@"; }
oc_home get nodes
oc_home -n backup-test get replicationdestination backup-test-data-restored -o yaml
oc_home -n backup-test get pvc backup-test-data-restored -o wide
oc_home -n backup-test get jobs,pods
```

Wait until `status.lastManualSync` matches `spec.trigger.manual`, `status.latestMoverStatus.result` is `Successful` and the destination mover pod has exited. Confirm the selected snapshot in the mover logs. VolSync cleans up the destination cache after success.

Deploy verification in a separate GitOps sync after those checks. A later Argo CD sync wave alone allowed verification to start while VolSync was still retrying. On LVMS, set `readOnly: true` on the verifier's `volumeMounts` entry and leave `volumes[].persistentVolumeClaim.readOnly` unset. This lets the node prepare permissions and SELinux labels while the container has read-only access.

## File modes on OpenShift

The verifier container mounts `/restore` read-only. Before the container starts, [Kubernetes can apply the pod's `fsGroup`](https://kubernetes.io/docs/tasks/configure-pod-container/security-context/#configure-volume-permission-and-ownership-change-policy-for-pods). With `OnRootMismatch`, a mismatch at the volume root can trigger recursive changes. On a writable node mount, [the kubelet adds the permission bits in `0660`](https://github.com/kubernetes/kubernetes/blob/v1.32.0/pkg/volume/volume_linux.go#L77-L91) to regular files.

For `backup-test` snapshot `1d663750`, 328 files had mode `0664` and 16 had `0644`. The [verification Job](verify-1d663750/job.yaml) accepts two complete metadata hashes. One covers the original modes. The other covers the same files with group write added to exactly those 16 files. Both require the original filenames, numeric UIDs and GIDs, sizes and content. Any other change fails verification.

Reproduce both hashes from the independent Linux restore of this snapshot, with original ownership preserved, before mounting it in OpenShift.

```bash
(
  set -euo pipefail
  cd "${recovery_dir:?}"
  export LC_ALL=C
  stat -c '%n %u %g %a %s' test-*.txt | sha256sum
  stat -c '%n %u %g %a %s' test-*.txt | awk '$4 == "644" { $4 = "664" } 1' | sha256sum
)
```

This allowance is specific to this test. For workloads requiring exact permissions, check the original modes independently and confirm how the application mounts the restored volume before cutover.

## Verify and cut over

Mount the restored PVC read-only at `/restore` alongside `/data` through a reviewed change to the [writer Deployment](../../backup-test/deployment.yaml). The writer appends every minute, so each restored file should match the corresponding prefix of its live counterpart. Compare numeric UIDs, GIDs and modes as well.

```bash
oc_home -n backup-test exec deployment/backup-test -- sh -ec '
  for saved in /restore/test-*.txt; do
    test -s "$saved"
    live=/data/${saved##*/}
    test "$(stat -c "%u:%g %a" "$saved")" = "$(stat -c "%u:%g %a" "$live")"
    head -c "$(wc -c < "$saved")" "$live" | cmp - "$saved"
    tail -n 1 "$saved"
  done'
```

For an actual cutover, stop the writer through GitOps, remove the verification mount, switch its data claim and start it again. Confirm it can append new entries. Update the ReplicationSource to protect the new claim before retiring the original. Keep the original PVC for rollback until the next backup and recovery checks pass.

Remove the completed destination from the active configuration when finished. The restored PVC and repository volumes have `Prune=false,Delete=false` and the NFS PV has reclaim policy `Retain`. Retire these resources deliberately. An unchanged manual trigger prevents repeat restores only while the same ReplicationDestination and its status exist.

See [VolSync restore options](https://volsync.readthedocs.io/en/stable/usage/restic/index.html#performing-a-restore) and [standalone restic recovery](https://restic.readthedocs.io/en/stable/050_restore.html).
