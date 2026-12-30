# OpenShift Cluster: ocp-home

Production cluster hosting personal applications with hardware GPU acceleration (Intel i915).

## Cluster Information

- **API Endpoint**: `https://api.ocp-home.rh-lab.morey.tech:6443`
- **Console**: `https://console-openshift-console.apps.ocp-home.rh-lab.morey.tech`
- **Argo CD** — [cluster-argocd-server-openshift-gitops.apps.ocp-home.rh-lab.morey.tech](https://cluster-argocd-server-openshift-gitops.apps.ocp-home.rh-lab.morey.tech)

## Quick Start

### Login
```bash
oc login -u admin --server=https://api.ocp-home.rh-lab.morey.tech:6443
```

## Deployed Applications

| Application | Namespace | URL | Purpose | Notable Features |
|-------------|-----------|-----|---------|-----------------|
| Advanced Cluster Security | stackrox | [ACS](https://acs.apps.ocp-mgmt.rh-lab.morey.tech) | Workload network visibility | [Setup and operations](system/acs/README.md), eBPF Collector, external egress IPs, manual registration |
| Immich | immich | [immich.apps.ocp-home](https://immich.apps.ocp-home.rh-lab.morey.tech) | Photo/video management | Intel GPU, CloudNativePG |
| Immich (External) | immich | [immich.parents.morey.tech](https://immich.parents.morey.tech) | External access | Let's Encrypt cert, external-dns |
| Home Assistant | home-assistant | [hass.apps.ocp-home](https://hass.apps.ocp-home.rh-lab.morey.tech) | Home automation | MetalLB LoadBalancer |
| Home Assistant Code | home-assistant | [code-hass.apps.ocp-home](https://code-hass.apps.ocp-home.rh-lab.morey.tech) | Edit Home Assistant configuration | [OpenShift OAuth and access checks](applications/home-assistant/README.md#configuration-editor) |
| Netbox | netbox | [netbox-netbox.apps.ocp-home](https://netbox-netbox.apps.ocp-home.rh-lab.morey.tech) | Infrastructure IPAM/DCIM | Helm chart |
| Paperless | paperless | [paperless.apps.ocp-home](https://paperless.apps.ocp-home.rh-lab.morey.tech) | Document management | Valkey (Redis), k8s-at-home |
| CCPT | ccpt | [ccpt.apps.ocp-home](https://ccpt.apps.ocp-home.rh-lab.morey.tech) | Custom application | - |
| Wingspan Scoring | wingspan-scoring | [wingspan-scoring.apps.ocp-home](https://wingspan-scoring.apps.ocp-home.rh-lab.morey.tech) | Custom application | - |
| VolSync | volsync | - | Hourly LVMS application backups to QNAP NFS | [Schedules and storage](applications/volsync/README.md), [recovery](applications/volsync/restores/README.md) |

## Infrastructure Components

**Operators & System Services**:
- **OpenShift GitOps** - ArgoCD for GitOps deployment
- **OpenShift DevSpaces** - Cloud development environments
- **External Secrets Operator** - Bitwarden secret synchronization
- **Tailscale Operator** - [Tailnet-authenticated API access and setup](system/tailscale/README.md) via `ocp-home-api`: `view` for tailnet users and devices, `cluster-admin` for OCP GPU admin Dev Spaces
- **Cert-Manager** - Let's Encrypt certificate automation
- **External-DNS** - Automatic DNS record creation
- **MetalLB** - Bare-metal load balancer
- **CloudNative-PG** - PostgreSQL operator
- **OpenShift Virtualization (CNV)** - The [CDI storage profile](system/openshift-cnv/3-storage-profile.yaml) uses CSI cloning for eligible VM disks on the local LVM thin pool.
- **OpenShift NFD** - Node Feature Discovery (GPU detection)
- **OpenShift Data Foundation** - Ceph storage (RBD, CephFS)

**Storage Classes**:
- `lvms-lvm-nvme1n1-vg` - Local filesystem storage and matching CSI snapshot class for VolSync
- `ocs-storagecluster-ceph-rbd` - Block storage (ODF)
- `ocs-storagecluster-cephfs` - Shared filesystem (ODF)
- `local-path` - Local node storage

## GitOps Structure

Applications are automatically discovered and deployed via ArgoCD ApplicationSets:

```
ocp-home/
├── bootstrap/                    # Initial ArgoCD setup
├── openshift-gitops-config/
│   ├── system-appset.yaml        # Auto-discovers system/*
│   └── applications-appset.yaml  # Auto-discovers applications/*
├── system/                       # Infrastructure components
│   ├── external-secrets/
│   ├── cert-manager/
│   ├── metalb/
│   └── ...
└── applications/                 # User-facing applications
    ├── immich/
    ├── home-assistant/
    ├── netbox/
    ├── volsync/                  # Controller and backup chart
    └── ...
```

## Cluster-Specific Features

### Central Grafana Monitoring

[The Grafana metrics identity](system/openshift-monitoring/README.md) grants the management-cluster Grafana read-only access to the existing Thanos API. The [OCP Home overview](https://grafana.apps.ocp-mgmt.rh-lab.morey.tech/d/ocp-home-overview) covers `ocp-home-01.rh-lab.morey.tech`, operators, alerts, and existing Intel GPU telemetry. Metrics retain their existing storage and retention on OCP Home.

Deploy the identity and populate the dedicated Bitwarden token item before enabling the management data source; see the component README for the two-stage rollout and rotation procedure.

### Intel GPU Support

This cluster includes hardware GPU acceleration using Intel i915 GPUs.

**GPU Detection**:
- OpenShift NFD labels nodes with GPU features
- Label: `feature.node.kubernetes.io/pci-0300_8086.present=true`

**GPU Resource Requests**:
```yaml
resources:
  limits:
    gpu.intel.com/i915: "1"
```

**Applications Using GPU**:
- **Immich**: Hardware video transcoding and ML acceleration

### External DNS & Custom Domains

The cluster uses `external-dns` to automatically create DNS records for selected applications.

**Configuration**:
- External-DNS creates A records in your DNS provider
- Applications opt-in via annotations
- Let's Encrypt certificates via cert-manager

**Example Route Annotations**:
```yaml
metadata:
  annotations:
    external-dns.alpha.kubernetes.io/include: "true"
    external-dns.alpha.kubernetes.io/target: "192.168.0.20"
    cert-manager.io/cluster-issuer: letsencrypt-prod
```

**Public Domains**:
- `immich.parents.morey.tech` - External access to Immich with TLS

### Backup Strategy

- **[VolSync setup and operations](applications/volsync/README.md)** covers the 15 selected LVMS filesystem claims. One Argo CD Application combines the public and private inventories. Hourly non-root movers copy CSI snapshots to separate encrypted Restic repositories on QNAP.
- **[Mover alerts](applications/volsync/README.md#mover-alerts)** flag failed or stuck backup and restore Jobs. [Alertmanager](system/openshift-monitoring/README.md#volsync-notifications) sends VolSync warnings and resolutions to Discord.
- **[Recover a PVC](applications/volsync/restores/README.md)** covers offline verification, a separate restore claim, in-place recovery and rollback. Recover the original repository path and Bitwarden Login even if a replacement claim has a different name.
- Restic keeps 24 hourly, 7 daily, 4 weekly and 3 monthly recovery points. Rebuild Kubernetes resources through GitOps, operators and External Secrets. See the [Velero retirement procedure](system/velero/README.md) for the previous backup system.
- **NAS data** such as Immich photos, documents and shared media needs independent protection outside this PVC inventory.

## Managing Applications

### Deploy New Application

1. Create directory in `applications/<app-name>/`
2. Add `kustomization.yaml` with resources
3. Commit to main branch
4. ArgoCD will auto-discover and sync within 3 minutes

```bash
# Example structure
mkdir -p applications/new-app
cat <<EOF > applications/new-app/kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
namespace: new-app

resources:
- namespace.yaml
- deployment.yaml
- service.yaml
- route.yaml
EOF

git add applications/new-app/
git commit -m "feat(ocp-home): add new-app application"
git push
```

### Update Existing Application

```bash
# Make changes in applications/<app-name>/
git add applications/<app-name>/
git commit -m "feat(ocp-home): update <app-name> configuration"
git push

# Check ArgoCD sync status
oc get app <app-name> -n openshift-gitops -o jsonpath='{.status.sync.status}'
```

### Test PR Changes

See [kubernetes/README.md - PR Testing Workflow](../README.md#pr-testing-workflow) for full workflow.

```bash
# Point ArgoCD app to PR branch for testing
oc -n openshift-gitops patch application <app-name> \
  --type=json -p='[{"op": "replace", "path": "/spec/source/targetRevision", "value": "feature-branch"}]'

# Check the diff
oc diff -f <(kustomize build --enable-helm applications/<app-name>/)

# After testing, restore to HEAD
oc -n openshift-gitops patch application <app-name> \
  --type=json -p='[{"op": "replace", "path": "/spec/source/targetRevision", "value": "HEAD"}]'
```

## Initial Setup

### Set Up HTPasswd Auth

Create HTPasswd file with `admin` user.
```bash
htpasswd -B -c ocp-home.htpasswd admin
# Enter password from Bitwarden: "OpenShift ocp-home admin password"
```

Create secret with HTPasswd contents.
```bash
oc create secret generic htpass-secret --from-file=htpasswd=ocp-home.htpasswd -n openshift-config
```

Add htpasswd identity provider and cluster role binding for admin user.
```bash
oc apply -f ./system/htpass-admin
```

## Troubleshooting

### Check Application Status

```bash
# ArgoCD application status
oc get app -n openshift-gitops | grep ocp-home

# Application pods
oc get pods -n <namespace>

# Application logs
oc logs -n <namespace> deployment/<app-name>
```

### Common Issues

**Image pull failures**:
- Check secret exists: `oc get secrets -n <namespace>`
- Verify External Secrets sync: `oc get externalsecret -n <namespace>`

**Route not accessible**:
- Verify route exists: `oc get route -n <namespace>`
- Check ingress controller: `oc get pods -n openshift-ingress`

**GPU not detected**:
- Check NFD labels: `oc get nodes -o json | jq '.items[].metadata.labels | with_entries(select(.key | startswith("feature.node.kubernetes.io/")))'`
- Verify GPU operator: `oc get pods -n openshift-nfd`

**External DNS not creating records**:
- Check external-dns logs: `oc logs -n external-dns deployment/external-dns`
- Verify route annotations are correct
- Check DNS provider credentials

## Related Documentation

- [Main Kubernetes README](../README.md) - GitOps workflow and common patterns
- [Immich Application README](applications/immich/README.md) - Immich-specific configuration
- [Home Assistant Application README](applications/home-assistant/README.md) - Home Assistant setup
- [Netbox Application README](applications/netbox/README.md) - Netbox configuration
