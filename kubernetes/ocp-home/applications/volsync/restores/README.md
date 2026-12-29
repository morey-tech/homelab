# Restore an application PVC

Use an isolated directory or an empty PVC first. Keep the original, its repository and the writer's current configuration available for rollback. Do not overwrite a mounted live database. The example uses [CCPT](../../ccpt/deployment.yaml) and its [8 GiB claim](../../ccpt/pvc.yaml).

| Decision | Choose this when |
|---|---|
| Offline Restic restore | OpenShift is unavailable, or you need to inspect or extract files independently |
| Separate PVC | You can validate a recovered copy before changing the live workload |
| In-place replacement | The original claim identity must stay the same and you can stop every writer and verify rollback first |

The non-root backup of the stopped test writer, snapshot `9cea5acc`, passed a full Restic data check and matched all 344 files by name, content, UID, GID and mode on a separate PVC. The in-place exercise stopped after auditing the original PVC. No overwrite ran.

[Issue #235](https://github.com/morey-tech/homelab/issues/235) records a separate PVC restore of the Immich PostgreSQL backup on 2026-12-15. Repeat the [application checks](../README.md#coverage-and-retention) on isolated copies to verify database recovery and usability.

## Check the repository outside OpenShift

On a trusted Linux host with NFS access and Restic 0.19.1, retrieve the standard password of Bitwarden Login `022dd396-3054-4af4-8fb8-b52001597372` independently of the cluster. Use a filesystem and account that can preserve numeric ownership. Allow enough free space for the restored files. Run while the mover is idle.

```bash
(
  set -euo pipefail
  umask 077
  recovery_dir=$(mktemp -d /tmp/ccpt-restore.XXXXXXXX)
  printf 'Restoring into %s\n' "$recovery_dir"
  sudo mkdir -p /mnt/ocp-home-restic
  if mountpoint -q /mnt/ocp-home-restic; then
    echo "Recovery mount point is already in use" >&2
    exit 1
  fi
  sudo mount -t nfs -o vers=4,hard \
    qnap-01.rh-lab.morey.tech:/storage-mass/ocp-home/restic /mnt/ocp-home-restic
  trap 'sudo umount /mnt/ocp-home-restic' EXIT
  export RESTIC_REPOSITORY=/mnt/ocp-home-restic/ccpt/ccpt-db
  read -r -s -p 'Restic password from Bitwarden: ' RESTIC_PASSWORD
  printf '\n'
  export RESTIC_PASSWORD
  restic snapshots --host volsync
  restic check --read-data
  read -r -p 'Verified snapshot ID: ' snapshot
  restic ls "${snapshot:?}"
  restic restore "$snapshot" --target "${recovery_dir:?}" --verify
  cd "$recovery_dir"
  find . -type f -print0 | sort -z | xargs -0 -r sha256sum
  find . -type f -exec stat -c '%n %u:%g %a %s' {} + | sort
)
```

Record the snapshot ID, timestamp, filenames, content hashes and numeric metadata securely. Test a second recovery point in another empty directory. A snapshot listed as `/data` was taken from the mover's working directory. Check `restic ls` for the actual file layout. Validate the database on an isolated working copy with any SQLite journal or WAL files. Do not expose restored secrets or run duplicate workers against live services. Remove the temporary copies after verification.

## Restore to another PVC through GitOps

1. Confirm the destination PVC name is unused and size it for the restored files. Check the original `restic-ccpt-db` Secret and `restic-repositories` claim still exist. The Secret points to the original directory even when the target volume has a new name. For private workloads, keep all recovery definitions in the private checkout.
2. Use the following paused example as a starting point. Add the reviewed manifests to the workload's GitOps path for the duration of the restore. Replace the example UTC cutoff with the verified recovery time and use a fresh manual trigger. The chart never deploys the examples in this document.

```yaml
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: ccpt-db-recovered
  namespace: ccpt
spec:
  accessModes: [ReadWriteOnce]
  volumeMode: Filesystem
  storageClassName: lvms-lvm-nvme1n1-vg
  resources:
    requests:
      storage: 8Gi
---
apiVersion: volsync.backube/v1alpha1
kind: ReplicationDestination
metadata:
  name: ccpt-restore
  namespace: ccpt
spec:
  paused: true
  trigger:
    manual: ccpt-recovery-01
  restic:
    repository: restic-ccpt-db
    destinationPVC: ccpt-db-recovered
    copyMethod: Direct
    restoreAsOf: "2026-12-14T23:15:00Z"
    previous: 0
    storageClassName: lvms-lvm-nvme1n1-vg
    cacheStorageClassName: lvms-lvm-nvme1n1-vg
    cacheCapacity: 1Gi
    cacheAccessModes: [ReadWriteOnce]
    cleanupCachePVC: true
    moverSecurityContext:
      runAsNonRoot: true
      fsGroupChangePolicy: OnRootMismatch
    moverVolumes:
      - mountPath: repositories
        volumeSource:
          persistentVolumeClaim:
            claimName: restic-repositories
```

3. Check the rendered and synced destination while paused. `previous: 0` selects the newest eligible snapshot at the cutoff, `previous: 1` selects the preceding one. Confirm the intended ID still exists after retention. Unpause in a separate reviewed sync. Recreating a destination can repeat the same trigger.
4. Wait for the mover to exit, `status.lastManualSync` to equal the manual trigger and `status.latestMoverStatus.result` to be `Successful`. Check the actual snapshot ID in the logs. An empty or incorrect repository can leave an empty volume even when the mover exits successfully.

```bash
oc_home() { oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet "$@"; }
oc_home -n ccpt get replicationsource ccpt-db -o yaml
oc_home -n ccpt get replicationdestination,pvc,jobs,pods
oc_home -n ccpt get replicationdestination ccpt-restore -o jsonpath='{.status.lastManualSync}{"\n"}{.status.latestMoverStatus.result}{"\n"}{.status.latestMoverStatus.logs}{"\n"}'
```

## Verify the restored files

Deploy an isolated verification pod in a later GitOps sync. A sync wave can order resource creation while the mover still writes data. Keep the verification container's `volumeMounts[].readOnly: true`. Leave `volumes[].persistentVolumeClaim.readOnly` unset so the node can prepare the LVMS mount and apply SELinux labels. Setting the PVC source read-only caused `lsetxattr` failures during the rehearsal.

Compare hashes, file counts, numeric ownership and modes with the independent restore. OpenShift's `fsGroup` can change group permissions on mount. Investigate differences separately from content mismatches. A non-root mover may be unable to reproduce arbitrary owners. Do not promote a copy until the workload identity can read and write the intended files. For CCPT, run `PRAGMA integrity_check` against the isolated copy of `credit_cards.db` and check that the expected records are present.

## Cutover or in-place recovery

Drain writes and stop all replicas, workers and scheduled writers through GitOps. Wait for any active mover to finish. Set `spec.paused: true` on just the affected ReplicationSource through a reviewed change. The chart generates this resource from the inventory, so verify the rendered diff before syncing. Keep the inventory entry and its Secret in place. Confirm that no job or pod mounts the target. Take a CSI safety snapshot, verify `status.readyToUse` and take a separate verified rollback backup of the stopped data. Record the rollback ID and cutoff.

**Retention warning.** A manual checkpoint without a retention policy can expire the recovery point you are trying to restore. [VolSync 0.17.0 defaults to keeping only the newest snapshot](https://github.com/backube/volsync/blob/v0.17.0/internal/controller/mover/restic/mover.go#L596-L639). Use a separate repository for rollback or preserve recovery points with `spec.restic.retain.last: unlimited`. Recheck the ID before unpausing a destination.

For a claim switch, change the workload reference to the validated PVC. Retain the original until the application and a new scheduled backup are verified. The [backup chart](../backups/templates/sources.yaml) derives the path from the PVC name. Renaming the inventory key starts a different repository. Preserve access to the old history and review the new path before resuming protection.

An in-place restore overwrites the original claim. Preview `restic restore` with `--delete --dry-run -vv` on a local copy of the stopped data. Only after review, use the original claim as the destination with `enableFileDeletion: true` to remove files absent from the chosen point. Any interrupted restore can leave a partial filesystem. Keep the writer stopped until a fresh audit matches the selected backup.

For rollback, switch back to the untouched claim or restore the verified safety backup with a fresh trigger and its recorded cutoff. A rollback discards writes accepted during testing. Recheck data and ownership before restarting writers. Remove temporary destinations, resume scheduled protection and verify a successful backup before retiring safety copies.

See [VolSync restore options](https://volsync.readthedocs.io/en/stable/usage/restic/index.html#performing-a-restore) and [standalone Restic recovery](https://restic.readthedocs.io/en/stable/050_restore.html).
