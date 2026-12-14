# VolSync backups on OCP Home

## GitOps layout

`applications-appset` discovers [this directory](kustomization.yaml) and creates the `volsync` namespace. Each child Kustomization sets its own namespace. The [controller chart](controller/kustomization.yaml) pins VolSync 0.17.0 with restic 0.19.1. Argo CD uses server-side apply for the CRDs.

The controller runs as a non-root OpenShift UID. The [mover SCC](https://github.com/backube/volsync/blob/v0.17.0/cmd/openshift/mover_scc.yaml) permits PVCs and excludes inline NFS volumes.

## Validation

Render locally from the repository root, review the changes and let Argo CD reconcile after the approved commits are pushed.

```bash
kustomize build --enable-helm kubernetes/ocp-home/applications/volsync > /tmp/ocp-home-volsync.yaml
```

Check the deployed resources from Dev Spaces.

```bash
oc_home() { oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet "$@"; }
oc_home get nodes
oc_home -n openshift-gitops get application volsync
oc_home -n volsync rollout status deployment/volsync --timeout=180s
oc_home get scc volsync-privileged-mover
```

[Platform monitoring](controller/monitoring.yaml) scrapes the authenticated endpoint using OpenShift service CA verification. Expect `up{namespace="volsync",service="volsync-metrics"}` to equal 1. `VolSyncMetricsUnavailable` warns after 10 minutes without a healthy scrape. `VolSyncBackupOutOfSync` warns when a restic source stays out of sync for 15 minutes. Check alert delivery through existing cluster routing. The latter rule depends on an existing source series and cannot detect a deleted source.

See [VolSync restic configuration](https://volsync.readthedocs.io/en/stable/usage/restic/index.html), [additional mover volumes](https://volsync.readthedocs.io/en/stable/usage/movervolumes.html) and [mover permissions](https://volsync.readthedocs.io/en/stable/usage/permissionmodel.html).
