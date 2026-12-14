# Restore an application PVC

Use an isolated directory or an empty PVC first. Keep the original, its repository and the writer's current configuration available for rollback. Do not overwrite a mounted live database. The example uses `ccpt/ccpt-db`.

## Check the repository outside OpenShift

On a trusted Linux host with NFS access and Restic 0.19.1, retrieve the standard password of Bitwarden Login `022dd396-3054-4af4-8fb8-b52001597372` independently of the cluster. Use a filesystem and account that can preserve numeric ownership. Allow enough free space for the restored files. Run while the mover is idle.

```bash
sudo mkdir -p /mnt/ocp-home-restic
recovery_dir=$(mktemp -d /tmp/ccpt-restore.XXXXXXXX)
(
  set -eu
  sudo mount -t nfs -o vers=4,hard \
    qnap-01.rh-lab.morey.tech:/storage-mass/ocp-home/restic /mnt/ocp-home-restic
  trap 'sudo umount /mnt/ocp-home-restic' EXIT
  export RESTIC_REPOSITORY=/mnt/ocp-home-restic/ccpt/ccpt-db
  read -r -s -p 'Restic password from Bitwarden: ' RESTIC_PASSWORD
  printf '\n'
  export RESTIC_PASSWORD
  restic snapshots
  restic check --read-data
  read -r -p 'Verified snapshot ID: ' snapshot
  restic ls "${snapshot:?}"
  restic restore "$snapshot" --target "${recovery_dir:?}" --verify
  find "$recovery_dir" -type f -exec stat -c '%n %u:%g %a %s' {} +
)
```

Record the snapshot ID, timestamp, filenames, content hashes and numeric metadata. Test a second recovery point in another empty directory. Validate the database offline, including any SQLite journal or WAL files. Do not expose restored secrets or run duplicate workers against live services.

## Restore to another PVC through GitOps

1. Choose a previously unused PVC name in the workload namespace. Size it for the recovered files. Create its definition in the same repository as the workload. For private workloads, keep all claim names and restore definitions in the private checkout.
2. In a reviewed restore manifest, define a `volsync.backube/v1alpha1` ReplicationDestination using the existing repository Secret and the existing namespace's `restic-repositories` claim. Begin with `spec.paused: true`. Use a unique manual trigger, `copyMethod: Direct`, the new `destinationPVC`, `previous: 0` and an explicit RFC 3339 UTC `restoreAsOf`. Use the mover volume and cache settings from the [backup chart](../backups/templates/sources.yaml). The repository Secret must still point at the original directory.
3. Review the rendered destination. Check the latest eligible snapshot at the cutoff still has the intended ID. Unpause in a separate sync. A recreated destination can repeat the same trigger. Verify the ID in mover logs even after a successful exit. An empty or incorrect repository can result in no data being restored.
4. Wait for the mover to exit and `status.lastManualSync` to match. In a later sync, mount the result in an isolated verification workload. Set `volumeMounts[].readOnly: true` on the container and allow LVMS and SELinux to prepare the node mount. Check for changes to file modes from OpenShift's `fsGroup` against the independent restore. Verify owners, file contents and application integrity before cutover.

```bash
oc_home() { oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet "$@"; }
oc_home -n ccpt get replicationsource ccpt-db -o yaml
oc_home -n ccpt get replicationdestination,pvc,jobs,pods
```

## Cutover or in-place recovery

Drain writes and stop all replicas, workers and scheduled writers through GitOps. Pause the source and confirm no mover is running. Take a CSI safety snapshot and a separate verified rollback backup of the stopped data. Record the rollback ID and cutoff. For a manual checkpoint preserve all recovery points with `retain.last: unlimited`.

For a claim switch, change the workload reference to the validated PVC. Retain the original until the application and a new scheduled backup are verified. Update the source PVC without losing the old repository path. Pause replication during the trial to prevent backups of tentative data.

An in-place restore overwrites the original claim. Preview `restic restore` with `--delete --dry-run -vv` on a local copy of the stopped data. Only after review, use the original claim as the destination with `enableFileDeletion: true` to remove files absent from the chosen point. Any interrupted restore can leave a partial filesystem. Keep the writer stopped until a fresh audit matches the selected backup.

For rollback, switch back to the untouched claim or restore the verified safety backup with a fresh trigger and its recorded cutoff. A rollback discards writes accepted during testing. Recheck data and ownership before restarting writers. Remove temporary destinations, resume scheduled protection and verify a successful backup before retiring safety copies.

See [VolSync restore options](https://volsync.readthedocs.io/en/stable/usage/restic/index.html#performing-a-restore) and [standalone Restic recovery](https://restic.readthedocs.io/en/stable/050_restore.html).
