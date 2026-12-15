# Retired RHEL 9 lab VM

This directory intentionally contains no Kubernetes manifests. Keeping the source path available lets the `rhsca` Argo CD Application sync an empty resource set and prune the VM. The ApplicationSet uses `create-update`. KubeVirt and CDI garbage-collect the VM-owned DataVolume and its PVC.
