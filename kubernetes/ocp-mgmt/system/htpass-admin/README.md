# HTPasswd Administrator Access

The bootstrap creates `htpass-secret` in `openshift-config` from the ignored `ocp-mgmt.htpasswd` file. This directory configures the HTPasswd identity provider, adds `admin` to the `cluster-admins` group, binds that group to the cluster-admin role, and identifies the cluster with a console banner.

Argo CD maps the same `cluster-admins` group to its administrator role through OpenShift OAuth.

## Console sign-in

The password form and provider chooser use the management banner’s blue accent (`#2196f3`). Kustomize generates two Secrets in `openshift-config` from [login.html](login.html) and [providers.html](providers.html). Argo CD syncs them before the cluster OAuth configuration references them.

After `htpass-admin-system` syncs and the authentication rollout finishes, open the [management console](https://console-openshift-console.apps.ocp-mgmt.rh-lab.morey.tech) in a private window. While the installer account exists, choose `htpasswd` and sign in as `admin` on the branded form. Once `kubeadmin` is retired, fresh console sessions go directly to that form.

```bash
oc get application htpass-admin-system -n openshift-gitops
oc get clusteroperator authentication
```

See the [cluster bootstrap instructions](../../README.md#initial-setup) for creating the password file, recovering access, and removing kubeadmin after verifying the replacement account.
