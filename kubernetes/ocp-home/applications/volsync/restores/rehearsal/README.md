# Rehearse an in-place restore and rollback

**Archived rehearsal.** The original claim audit matched `8b815f60`. No overwrite ran. The [non-root backup test](../../README.md#run-one-non-root-backup) replaces the active rehearsal resources. For the steps below, point the standalone check at the repository in the recovery point table. The first checkpoint expired the original `1d663750` snapshot record. The [replacement backup](#rebuild-the-older-point-from-the-first-restore) `208c001b` and the rollback backup `8b815f60` passed full data checks on private copies of both QNAP repositories. Preserve the first restored PVC and the LVMS safety snapshot.

This test overwrites the files on `backup-test/backup-test-data`. The Deployment, PVC and PV keep their names. Leave the first restore on `backup-test-data-restored` untouched. The only times the writer runs during the rehearsal are the two application checks.

**Data at risk.** Snapshot `1d663750` ends at 2026-12-14 21:27:16 UTC. Restoring it removes later appends. [VolSync file deletion](https://volsync.readthedocs.io/en/stable/usage/restic/index.html#restore-options) also removes files absent from the snapshot. Rolling back discards writes made during the test. A failed [in-place restore](https://restic.readthedocs.io/en/stable/050_restore.html#restoring-in-place) may leave partially restored files. Keep the writer stopped if a check fails.

Each sync below is a separate reviewed commit and human push. Wait for the intended revision in Argo CD and the listed evidence before proceeding. The `backup-test` and `volsync` Applications reconcile independently. The existing Velero schedules stay enabled. Avoid overlapping either overwrite with an hourly Velero snapshot.

## 1. Stop writes and suspend hourly VolSync backups

The first change sets [the writer](../../../backup-test/kustomization.yaml) to zero replicas and applies [pause.yaml](pause.yaml) through the [VolSync root](../../kustomization.yaml). It creates no in-place destination.

```bash
oc_home() { oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet "$@"; }
oc_backup_test() { oc_home -n backup-test "$@"; }
oc_home get nodes
oc_home -n openshift-gitops get application volsync backup-test
oc_backup_test get deployment backup-test
oc_backup_test get jobs,pods,pvc -o wide
oc_backup_test get replicationsource backup-test-data -o yaml
oc_backup_test get externalsecret restic-backup-test-data
```

Require zero writer pods, no running movers, a ready Secret and `spec.paused: true` on the source. Record the original PV and check it before each overwrite and after rollback. It was `pvc-649952f4-9113-4cf3-bc43-d1acbd0fc384` when this test was prepared. Confirm no other pod is using the claim.

## 2. Capture two safety copies

In the VolSync root, add `restores/rehearsal/safety-snapshot.yaml` to `resources` and replace the pause patch path with `restores/rehearsal/checkpoint.yaml`. Sync once. Keep the snapshot resource throughout the test.

- [The LVMS snapshot](safety-snapshot.yaml) is a local fallback protected from Argo CD pruning. [CSI recovery](https://kubernetes.io/docs/concepts/storage/volume-snapshots/#provisioning-volumes-from-snapshots) can populate a **new** PVC from it if QNAP recovery fails.
- [The one-time Restic backup](checkpoint.yaml) is the rollback copy for the **original** PVC. It replaces the schedule with a [manual trigger](https://volsync.readthedocs.io/en/stable/usage/triggers.html#manual) and sets `retain.last: unlimited` for this run. [VolSync 0.17.0 defaults to keeping only the newest snapshot](https://github.com/backube/volsync/blob/v0.17.0/internal/controller/mover/restic/mover.go#L596-L639) when retention is absent or empty. The normal backup can use a temporary snapshot claim.

```bash
oc_backup_test get volumesnapshot backup-test-before-in-place-1d663750 -o yaml
oc_backup_test get replicationsource backup-test-data -o yaml
oc_backup_test get jobs,pods
```

Require `readyToUse: true` on the new LVMS snapshot. Check that the backup started after the writer stopped, `status.lastManualSync` equals `before-in-place-1d663750`, the mover succeeded and its pod exited. Record the **new snapshot ID and source lastSyncTime in UTC** before changing the source again. A stale success or the original snapshot ID is insufficient.

### Rebuild the older point from the first restore

This step is specific to the expired snapshot. The [verification Job](../verify-1d663750/job.yaml) checked all 344 files on `backup-test-data-restored`. OpenShift added group write to 16 files. The replacement preserves those mounted modes and the original contents. The replacement was saved later than the rollback backup but holds older data.

The [replacement source](replacement.yaml) ran once with `rebuild-1d663750` before being paused. It backed up a CSI snapshot of the **restored** claim. The temporary ExternalSecret uses the same Bitwarden Login and a separate directory on the shared NFS claim. The original source stays paused by applying [pause.yaml](pause.yaml) after the checkpoint patch.

| Purpose | Repository under `/storage-mass/ocp-home/restic/backup-test/` | Repository Secret | Recovery point |
|---|---|---|---|
| Restore earlier data | `backup-test-data-restored` | `restic-backup-test-data-restored` | `208c001b` saved at 22:21:36 UTC, cutoff `2026-12-14T22:21:40Z` |
| Roll back to stopped writer | `backup-test-data` | `restic-backup-test-data` | `8b815f60` saved at 22:10:31 UTC, cutoff `2026-12-14T22:10:35Z` |

```bash
oc_backup_test get externalsecret restic-backup-test-data-restored
oc_backup_test get replicationsource backup-test-data backup-test-replacement -o yaml
oc_backup_test get jobs,pods,pvc,volumesnapshots
```

Require the original source paused, the new ExternalSecret ready, `lastManualSync: rebuild-1d663750`, a successful mover and its pod gone. Record the new ID from the mover log and `status.lastSyncTime` in UTC. Repeat the [standalone check](../README.md#verify-the-repository-outside-kubernetes) with `RESTIC_REPOSITORY=/mnt/ocp-home-restic/backup-test/backup-test-data-restored` and a fresh extraction directory.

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

Require the content and mounted metadata hashes in step 4 and a final entry at 21:27:16 UTC. Confirm the rollback repository still contains `8b815f60`.

## 3. Prove rollback is possible before overwriting

Sync [the paused destination](restore.yaml) and [the audit Job](audit.yaml) with both sources paused. Confirm the writer is still stopped, the claim still uses the original PV and no mover is running. Check that the destination targets `backup-test-data` and selects `restic-backup-test-data-restored` at `2026-12-14T22:21:40Z`.

```bash
oc_backup_test get replicationsource backup-test-data backup-test-replacement -o yaml
oc_backup_test get replicationdestination backup-test-in-place -o yaml
oc_backup_test wait --for=condition=complete job/backup-test-in-place-before --timeout=180s
oc_backup_test logs job/backup-test-in-place-before
```

Save the three output lines outside the claim before removing the Job. The read-only container rejects unexpected entries and fails unless the file count and both hashes match the independently verified rollback backup. Require these values before the overwrite and again after rollback.

| Check | Expected for `8b815f60` |
|---|---|
| Files | 344 |
| `EXPECTED_CONTENT` | `948ef0755ecbae185a2dfa7db69648291730a797eed6d1eb5404ccbb74dd9cfe` |
| `EXPECTED_METADATA` | `c0c5df85a2aa933d45e99b891163da6a0504174bede619bdd4737cf62e027493` |

The rollback archive has 328 files with mode `0664` and 16 with `0644`. If [OpenShift changes the modes on mount](../README.md#file-modes-on-openshift), stop and investigate before proceeding.

Use [standalone recovery](../README.md#verify-the-repository-outside-kubernetes) to check all repository data and extract the new safety backup into an empty directory with ownership preserved. Compare these values to the stopped claim's audit.

```bash
(
  set -euo pipefail
  cd "${recovery_dir:?}"
  export LC_ALL=C
  set -- test-*.txt
  test -s "$1"
  printf 'files=%s\n' "$#"
  sha256sum "$@" | sha256sum
  stat -c '%n %u %g %a %s' "$@" | sha256sum
  grep -Fx 'Backup test entry - 2026-12-14 21:50:16' test-20261214.txt
)
```

Confirm the marker from the live writer is present. Check that the latest eligible snapshot in each repository at its recorded cutoff matches the corresponding ID. Preview the replacement only on the extracted safety copy. Run this on the same Linux host after the standalone check has unmounted the repository. Restic prompts for the repository password.

```bash
(
  set -eu
  sudo mount -t nfs -o vers=4,hard \
    qnap-01.rh-lab.morey.tech:/storage-mass/ocp-home/restic /mnt/ocp-home-restic
  trap 'sudo umount /mnt/ocp-home-restic' EXIT
  restic -r /mnt/ocp-home-restic/backup-test/backup-test-data-restored \
    restore 208c001b --target "${recovery_dir:?}" --delete --dry-run -vv
)
```

The preview should rewrite only `test-20261214.txt` and delete no files. It loses the 40 entries after 21:27:16 UTC. The replacement also has group write enabled on 16 more files. Stop for any missing backup, mismatched digest or unexpected deletion. Before the first overwrite, an aborted rehearsal can restart the original writer and resume the source after removing the unused destination.

## 4. Restore and verify the older point

Remove only the audit resource from the VolSync root. Set `spec.paused: false` on `backup-test-in-place` in `restore.yaml`. Leave both sources paused and the writer at zero. Inspect the rendered destination before the separate sync.

```bash
kustomize build --enable-helm kubernetes/ocp-home/applications/volsync |
  yq 'select(.kind == "ReplicationDestination" and .metadata.name == "backup-test-in-place")'
oc_backup_test get replicationdestination backup-test-in-place -o yaml
oc_backup_test get jobs,pods
```

The destination must reference `backup-test-data`, `restic-backup-test-data-restored`, `copyMethod: Direct` and `enableFileDeletion: true`. After sync, require `status.lastManualSync: in-place-208c001b`, a successful mover, logs showing **`208c001b`** and no remaining destination mover pod. An empty restore is a failure even if the mover exits successfully.

In the next sync, pause the destination, change the audit Job name to `backup-test-in-place-verify`, set its expected hashes to the values below and add the audit resource back. Check the result before starting the writer.

```bash
oc_backup_test wait --for=condition=complete job/backup-test-in-place-verify --timeout=180s
oc_backup_test logs job/backup-test-in-place-verify
```

| Check | Expected for `208c001b` |
|---|---|
| Files | 344 |
| `EXPECTED_CONTENT` | `9ec3ff560f623ff42fdf03624e00154ef07655a42110cf927a3a0ba58980eea1` |
| `EXPECTED_METADATA` | `70a527b800c3e4315c88489b89eb7468d05d08e3509a701d7644f88724200241` |

## 5. Test the real writer

After verification, set the writer replica count to one in its Kustomization and sync `backup-test`. Keep both sources and the destination paused. The test writer reports successful writes even if the shell redirect fails, so check disk contents directly.

```bash
inspect_backup_writer() {
  oc_backup_test rollout status deployment/backup-test --timeout=180s || return 1
  oc_backup_test get pvc backup-test-data -o wide || return 1
  oc_backup_test exec -i deployment/backup-test -- sh -eu <<'WRITER'
saved=/data/test-20261214.txt
digest=$(head -c 51520 "$saved" | sha256sum)
test "${digest%% *}" = 7d53169e6dcc60604a5fba19c64cfda4ba2d24263f59e485094a0cb168b4c0f9
if grep -Fxq 'Backup test entry - 2026-12-14 21:50:16' "$saved"; then
  echo "Original post-backup entry present"
else
  test "$?" -eq 1
  echo "Original post-backup entry absent"
fi
latest=$(printf '%s\n' /data/test-*.txt | tail -n 1)
tail -n 2 "$latest"
WRITER
}
inspect_backup_writer
sleep 65
inspect_backup_writer
```

Require the original PV, the marker **absent** and advancing timestamps. Record a rehearsal-only line. Stop the writer again in Git and wait for zero pods. If the writer failed to start or append, keep it stopped and proceed to rollback.

## 6. Restore the safety backup to the same PVC

1. Recheck `8b815f60` in the original repository. Keep the writer stopped and both sources paused. Remove the audit resource. In `restore.yaml`, switch `restic.repository` back to **`restic-backup-test-data`**, set `restoreAsOf` to `2026-12-14T22:10:35Z`, keep `previous: 0`, use a **new** trigger `rollback-in-place-8b815f60` and unpause the destination. Review and sync. Never select an unverified latest backup.
2. Require the new trigger in `status.lastManualSync`, a successful mover and logs naming the **safety ID**. Wait for its pod to exit. If recovery fails, keep writes stopped and retain the LVMS snapshot and repository for recovery.
3. Pause the destination, rename the audit Job to `backup-test-in-place-returned`, reset its expected hashes to the rollback values in step 3 and restore its resource reference in a separate sync. Compare all three log lines with the saved pre-test audit. Require an exact match before restarting.

```bash
oc_backup_test get replicationdestination backup-test-in-place -o yaml
oc_backup_test wait --for=condition=complete job/backup-test-in-place-returned --timeout=180s
oc_backup_test logs job/backup-test-in-place-returned
```

4. Remove the writer replica override and sync `backup-test`. Repeat the two writer checks. Require the marker **present**, the rehearsal-only line absent and new appends on the original PV.
5. Remove the paused in-place destination, audit resource, `replacement.yaml` and both checkpoint and pause patches from the VolSync root. Check the next hourly backup succeeds. Keep the replacement repository, first restored PVC and LVMS snapshot until recovery is confirmed. The LVMS class deletes the underlying snapshot when the snapshot object is deleted. Retire it deliberately.

For a live service, also drain traffic and stop workers and scheduled writers. Check database recovery requirements and consistency across claims. Keep external writes blocked until validation and a decision to retain the restored state. Rollback overwrites changes accepted during the test.
