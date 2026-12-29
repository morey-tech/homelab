# Advanced Cluster Security

ACS Central runs on `ocp-mgmt`; Sensor and Collector on `ocp-home` report workload connections to it. Both clusters use the `rhacs-4.11` operator channel (catalog version 4.11.6 when prepared). Patch updates are automatic within that channel. The operator watches all namespaces from `rhacs-operator`; application resources live in `stackrox`.

| Endpoint | Purpose |
|----------|---------|
| [ACS portal](https://acs.apps.ocp-mgmt.rh-lab.morey.tech) | Browser/API access through a reencrypt route using the cluster ingress certificate |
| `acs-grpc.apps.ocp-mgmt.rh-lab.morey.tech:443` | Sensor connection through a passthrough route; preserves ACS TLS authentication |

Central DB requests 100 GiB and Scanner V4 DB requests 200 GiB on `lvms-vg-nvme`. Both databases use node-local storage and cannot move with their data after node loss. Back up Central separately. No SecuredCluster is installed on `ocp-mgmt`. This setup observes `ocp-home` workloads.

## GitOps deployment

```bash
oc kustomize kubernetes/ocp-mgmt/system/acs
oc kustomize kubernetes/ocp-home/system/acs
```

1. Review and approve local commits, then push them to `main` yourself. Let Argo CD reconcile `acs-system` on each cluster. Do not apply local manifests directly.
2. On `ocp-mgmt`, wait for OLM, Central, Scanner and the database PVCs. Missing-CRD dry-run handling and retries allow OLM to install the APIs before the custom resources reconcile. Sync waves order resources inside each Application, not between clusters.
3. Log in to the portal as `admin`, using the generated password retrieved below. In **Platform Configuration → Clusters**, generate a cluster registration secret named `ocp-home` and securely download its YAML.
4. Complete the [ocp-home registration handoff](../../../ocp-home/system/acs/README.md). Apply the downloaded registration Secret manually after GitOps creates the `stackrox` namespace; the secured cluster waits for this credential on first installation. If initial sync retries expire, retry `acs-system` through Argo CD once the prerequisite is ready.
5. Verify Central reports `ocp-home` connected and Collector healthy. Confirm actual network flows before treating setup as complete.

Run these commands while logged into `ocp-mgmt`:

```bash
oc get subscription,csv -n rhacs-operator
oc get central -n stackrox
oc get pods,pvc,route -n stackrox
# Run privately: prints the initial administrator password.
oc -n stackrox get secret central-htpasswd -o jsonpath='{.data.password}' | base64 --decode
```

`ocp-home` needs DNS resolution and outbound TCP 443 to the passthrough hostname. Test this from the deployed Sensor, checking its connection status and logs. The reencrypt browser route must not be used as the Sensor endpoint. Image pulls require working Red Hat registry credentials/entitlement through the OpenShift pull secret.

## Scanner V4 database recovery

On December 29, 2026, PostgreSQL repeatedly reported checksum failures in `public.uo_vuln_vuln_idx` during autovacuum and RHEL VEX updates. Expanding the volume to 200 GiB restored free space. The cause of the damage and rapid growth remains unknown.

### One-time reset on ocp-mgmt

Sync the whole `acs-system` Application. Selecting only Central would bypass the snapshot.

1. In wave 0, Argo CD waits for the [snapshot to be ready](https://github.com/argoproj/argo-cd/blob/v3.6.7/resource_customizations/snapshot.storage.k8s.io/VolumeSnapshot/health.lua). If this fails, investigate the snapshot and leave the old claim in place.
2. In wave 1, the operator creates `scanner-v4-db-20261229` as a fresh 200 GiB claim. The database Service selects the pod for that claim. The indexer and matcher roll to run their startup migrations. Scans can be unavailable while definitions reload and images are reindexed on demand. Central's database and backup claims stay unchanged.

The operator may remove the old claim. The snapshot is a crash-consistent copy on the same node and includes the damaged index. Reverting the claim name alone could create another blank database. If the old data is needed, restore the snapshot to a separate claim for inspection.

```bash
oc -n stackrox get volumesnapshot scanner-v4-db-before-reset-20261229
oc -n stackrox get pvc
oc -n stackrox get pods -l app=scanner-v4-db -o custom-columns='POD:.metadata.name,CLAIM:.spec.volumes[*].persistentVolumeClaim.claimName'
oc -n stackrox get endpointslices -l kubernetes.io/service-name=scanner-v4-db
oc -n stackrox get deployments scanner-v4-db scanner-v4-indexer scanner-v4-matcher
```

Verify the new claim is bound and mounted, all replicas are ready, and a fresh scan succeeds. Confirm RHEL VEX updates catch up from October 28, 2026 and check for new checksum failures. Follow the [volume space runbook](../openshift-monitoring/README.md#volume-space-alerts) and watch growth over multiple update cycles.

After verification, review snapshot retention and remove the one-time snapshot from Git before a clean installation. Its source claim must exist to create it. Argo CD requires confirmation to prune it, and the snapshot class deletes its backing copy on removal.

### Monitor cleanup and growth

Watch both matcher replicas during recovery to catch cleanup errors before logs rotate.

```bash
oc -n stackrox logs -l app=scanner-v4-matcher -c matcher --prefix --timestamps --tail=500 --follow \
  | grep --line-buffered -Ei '\bGC\b|garbage collection|vuln delete|remaining_ops'
```

Record any errors and timestamps. In OpenShift **Observe → Metrics**, compare hourly cleanup failures with free space in GiB over the same period.

```promql
sum(increase(claircore_vulnstore_gc_total{namespace="stackrox",job="scanner-v4-matcher",query="deleteVulns",success="false"}[1h]))
```

```promql
min(kubelet_volume_stats_available_bytes{namespace="stackrox",persistentvolumeclaim="scanner-v4-db-20261229",job="kubelet",metrics_path="/metrics"}) / 1024^3
```

## Inspect connections

Open **Network Graph**, select `ocp-home`, choose the namespaces and observation window, and display **Active** flows. Select a workload and inspect its flows for peers, direction, protocol and ports. Exercise ordinary application workflows, scheduled tasks and integrations to build a representative connection history. The **Allowed** view reflects policy permissions rather than proof of traffic.

Collector uses `CORE_BPF` on all nodes, including tainted nodes. External egress IP collection is explicitly enabled, so off-cluster destinations can be inspected. ACS primarily attributes traffic to workloads; it is not a packet capture or HTTP URL log, and cannot recover traffic from before collection started. IPs covered by configured CIDR blocks can appear aggregated. Admission enforcement is disabled on `ocp-home`; review any future enforcement or generated NetworkPolicies as a separate GitOps change.

## Validation

Before deployment, render both Kustomizations and validate Central/SecuredCluster against the matching operator CRDs. Server-side dry runs cannot validate those custom resources until OLM installs their CRDs, and cannot validate namespaced resources against namespaces that do not yet exist.

After GitOps deployment, verify PVC binding, image pulls, both routes, registration Secret availability, cluster registration, Collector coverage and actual internal/external flows. These runtime checks are deliberately deferred until deployment.

## References

- [RHACS installation and operator configuration](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_security_for_kubernetes/4.11/html-single/installing/index)
- [Network Graph](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_security_for_kubernetes/4.11/html/operating/manage-network-policies)
- [Collector runtime configuration](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_security_for_kubernetes/4.11/html/operating/using-collector-runtime-configuration)
