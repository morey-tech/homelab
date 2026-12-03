# OpenShift Dev Spaces on ocp-mgmt

This configuration copies the former [ocp-gpu Dev Spaces setup](../../../ocp-gpu/system/openshift-devspaces/README.md). It migrates configuration; existing workspace PVCs and user data are not transferred.

## Configuration

| Component | Configuration |
|-----------|---------------|
| Operator | `devspaces` Subscription, `stable` channel, automatic install plans in `openshift-operators`; uses the existing global OperatorGroup |
| CheCluster | Open VSX, unlimited workspaces, nested container capabilities enabled with local XFS storage, 2 CPU / 2G memory requests and 4G memory limit |
| Image cache | Kubernetes Image Puller operator from `community-operators`, `stable` channel; CheCluster-managed DaemonSet caches both homelab images and workspace supporting images |
| Storage | One 20Gi `lvms-vg-nvme` ReadWriteOnce PVC per workspace; persistent user home disabled |
| GitHub OAuth | `github-oauth-config` ExternalSecret from Bitwarden item `4afc34a2-53be-4b9b-b46c-b3a70008d238` via `bitwarden-login` |
| Claude Code / direct Anthropic | `claude-code-api-key` ClusterExternalSecret injects the shared `ANTHROPIC_API_KEY` into namespaces labelled `app.kubernetes.io/component: workspaces-namespace` |
| Claude CLI preview | `ai-tool-registry` preselects the pinned Claude injector for new dashboard workspaces; the existing Bitwarden-backed Secret is recognized by the dashboard |
| OpenCode CLI preview | Optional `opencodeai/opencode` injector, direct Anthropic profile using the existing shared key; Claude remains the default AI tool |
| OpenCode MaaS | `maas-api-key` ExternalSecret reads the automatically rotated in-cluster key; Dev Spaces synchronizes `MAAS_API_KEY` to user namespaces |
| Global VS Code extensions | `openai.chatgpt` and `sst-dev.opencode` via `vscode-editor-configurations` ConfigMap |
| Getting started | `morey-tech/homelab` repository sample |

The [LVM configuration](../openshift-lvm-storage/README.md) provisions XFS volumes from one selected 2 TB Samsung NVMe per eligible node. `disableContainerRunCapabilities: false` enables nested container capabilities and workspace user namespaces. XFS supports the ID-mapped mounts that failed on NFS with `mount_setattr /projects: Invalid argument`; see [Kubernetes user namespace limitations](https://kubernetes.io/docs/concepts/workloads/pods/user-namespaces/).

The class is explicitly selected and is not the cluster default. Volumes are node-local, use `WaitForFirstConsumer`, and cannot fail over to another node. The operator-generated class uses reclaim policy `Delete`, so deleting a workspace PVC deletes its local data.

The default size for new workspace PVCs was increased from 5Gi to 20Gi after full volumes prevented `project-clone` from starting workspaces. Projects, editor files, and persistent tool data share this capacity. Existing PVCs require a separate expansion; restarting a workspace does not resize them.

## Workspace image cache

The [CheCluster](checluster.yaml) enables the [Dev Spaces Image Puller](https://docs.redhat.com/en/documentation/red_hat_openshift_dev_spaces/3.26/html/administration_guide/configuring-devspaces#caching-images-for-faster-workspace-start). Its explicit image list includes `devspace-base:latest`, `devspace-homelab:latest`, project-clone, the VS Code injector, and the Traefik gateway. The three supporting image digests were read from the running `admin-devspaces` workspace on 2026-10-23. This list replaces automatic image discovery: review it after Dev Spaces upgrades or when using other workspace images/editors.

The puller has no node selector, matching the workspace configuration, and uses normal node taint filtering. This covers the local-LVM workspace nodes (`ms-02`, `ms-04`, and `tr-gpu`) when they are schedulable, as well as other eligible nodes. If workspace selectors or tolerations change, update the puller's scheduling settings too. Verify actual coverage after reconciliation; the manifest alone does not prove images are cached.

Workspace pull policies remain unchanged: the observed homelab and init containers use `Always`, while the digest-pinned gateway uses `IfNotPresent`. `Always` resolves the registry digest and reuses cached layers; it does not download the whole image on every start. Keeping it for mutable `latest` tags lets workspaces receive new builds. Switch to `IfNotPresent` only with immutable references and an explicit update process. See [Kubernetes image pull policies](https://kubernetes.io/docs/concepts/containers/images/#image-pull-policy).

Pre-caching does not guarantee every later build of `latest` is warm: the puller's hourly interval checks DaemonSet health, rather than continuously tracking tag changes. A newly published build may still require missing layers on its first workspace start. Pinned supporting images remain in use by cache containers; old digests must be removed from the list after upgrades to release them for garbage collection.

After review, commit, and the human push, let Argo CD deploy the [Image Puller Subscription](../openshift-operators/3-image-puller.yaml) through `openshift-operators-system` first. Wait for its CSV to succeed and its CRD to become established before reconciling the CheCluster through `openshift-devspaces-system`. Separate Applications are not readiness-ordered; if they reconcile together, Dev Spaces can report the missing Image Puller API until OLM completes installation. The Dev Spaces operator owns `devspaces-image-puller`; do not also manage that generated custom resource or DaemonSet in Git.

Run these read-only checks with an administrator's ocp-mgmt session after deployment:

```bash
oc get subscription kubernetes-imagepuller-operator -n openshift-operators
oc get csv -n openshift-operators
oc get crd kubernetesimagepullers.che.eclipse.org
oc get kubernetesimagepuller devspaces-image-puller -n openshift-devspaces -o yaml
oc get daemonset devspaces-image-puller -n openshift-devspaces -o wide
oc get pods -n openshift-devspaces -o wide
oc get nodes -o wide
oc get events -n openshift-devspaces --sort-by=.lastTimestamp
oc get pods -n admin-devspaces -l controller.devfile.io/devworkspace_id -o json \
  | jq '.items[] | {pod: .metadata.name, node: .spec.nodeName,
      images: [((.spec.initContainers // []) + .spec.containers)[] |
        {name, image, imagePullPolicy}]}'
```

Confirm DaemonSet desired/current/ready counts agree and a ready cache pod runs on every workspace-eligible node, including all three LVM nodes. Inspect events for pull/authentication failures. Red Hat images require working cluster pull credentials; if GHCR packages become private, configure `imagePullSecrets` for the puller using a Secret in `openshift-devspaces` through GitOps. Credentials available only in a user's workspace namespace do not cover the puller. After the cache is ready, stop/start a workspace through Dev Spaces and inspect its image events and startup time. Operator availability, registry credentials, node coverage, and runtime timing remain deployment checks.

## Global VS Code extensions

The [editor ConfigMap](vscode-editor-configurations.yaml) recommends `openai.chatgpt` and [OpenCode (`sst-dev.opencode`)](https://open-vsx.org/extension/sst-dev/opencode) for all Dev Spaces workspaces. OpenCode's extension uses the CLI supplied by the selected OpenCode injector. Select **OpenCode** in the workspace AI Tool settings before using the extension; its recommendation does not enable CLI injection. After Argo CD sync, start or restart a workspace and check the editor's Extensions view for installation. Removing Roo Code from the global recommendation list does not uninstall copies already installed in existing workspaces; uninstall those from the Extensions view if needed.

## Claude CLI through the AI-provider preview

The [AI tool registry](ai-tool-registry.yaml) enables the [AI-provider Technology Preview available in Dev Spaces 3.30](https://docs.redhat.com/en/documentation/red_hat_openshift_dev_spaces/3.30/extend-proc_configuring_ai_providers). This rollout targets the installed 3.30.2 operator and does not require an upgrade or approval of pending operator InstallPlans. The registry sets `defaultAiProviders: ["anthropic/claude"]`, preselecting Claude for new dashboard workspaces, including the homelab sample and repositories without a devfile. This is a dashboard default, not an admission policy: users can deselect Claude, and existing workspaces keep their current selections. Its labels identify a dashboard registry; it is not a `workspaces-config` ConfigMap mounted in user containers.

The injector is [upstream tools-injector Claude Code](https://github.com/che-incubator/tools-injector/tree/main/dockerfiles/claude-code), pinned to `quay.io/che-incubator/tools-injector/claude-code:bump-2.1.332` (Claude Code 2.1.332). On 2026-12-01, its multi-architecture index resolved to `sha256:3744aad094364059214bb66445de4c9b5f78143ab332875d1f8782c91f0dd890`, with Linux amd64 and arm64 images. Use the version-specific tag: the 3.30.2 dashboard derives component names from the image string before its first colon, so a digest-only reference creates an invalid component name. Recheck the image digest when changing this pin. All current ocp-mgmt nodes are amd64.

Selecting Claude adds an init container that copies the native `/usr/local/bin/claude` executable into `/injected-tools/bin/claude` and mounts the directory in the tooling container. This replaces the former `dashboard-ai` image's wrapper and `claude-bin`; the new image does not redirect an unwritable home directory to `/tmp`. The homelab image provides a writable home and the startup script persists `~/.claude`; custom workspace images must provide a writable home/configuration directory too. Dev Spaces owns the generated components and lifecycle commands; do not duplicate them in the repository devfile. The [homelab devfile](../../../../devfile.yaml) and the [CheCluster fallback container](checluster.yaml) explicitly preserve the image's `PATH`, because 3.30.2 otherwise replaces it with a minimal system path when injecting a tool. Keep both values in sync when the homelab image's runtime paths change, especially its versioned Node.js path. Repositories with their own devfile components do not inherit the fallback; review their image-specific `PATH` before starting with Claude selected.

The [existing ClusterExternalSecret](claude-code-api-key.yaml) adds `che.eclipse.org/ai-provider-id: anthropic-claude` to its target Secret. The dashboard uses this sanitized provider ID to recognize a configured key. Bitwarden and External Secrets remain authoritative; the Secret stays named `claude-code-api-key`, supplies the same `ANTHROPIC_API_KEY`, and remains available to all workspaces in each selected user namespace. Selecting or deselecting the CLI does not restrict key access. The OpenCode direct profile uses this key by default; the optional MaaS profile continues to use `MAAS_API_KEY`.

Do not add, edit, or delete this managed key in **User Preferences → AI Providers Keys**. Dashboard creation/editing targets `ai-provider-anthropic-api-key` and can introduce a second Secret defining the same environment variable; deletion can remove the ESO-managed Secret. Rotate the key in Bitwarden and let ESO reconcile it. Stop/start the workspace afterward to load the current environment; do not assume a running process receives a changed environment variable. See the [provider Secret reference](https://docs.redhat.com/en/documentation/red_hat_openshift_dev_spaces/3.30/extend-ref_ai_provider_api_key_secret_reference).

### Homelab rollout and verification

After review, commit, and the human push, let Argo CD reconcile `openshift-devspaces-system`. Check the registry and key metadata without printing credentials:

```bash
oc get checluster devspaces -n openshift-devspaces -o jsonpath='{.status.cheVersion}{"\n"}'
oc get configmap ai-tool-registry -n openshift-devspaces -o jsonpath='{.data.registry\.json}' | jq .
oc get clusterexternalsecret claude-code-api-key
oc get externalsecret claude-code-api-key -n admin-devspaces
oc get secret claude-code-api-key -n admin-devspaces \
  -o jsonpath='{.metadata.labels.che\.eclipse\.org/ai-provider-id}{"\n"}'
oc get secrets -n admin-devspaces -l che.eclipse.org/ai-provider-id=anthropic-claude
```

Expect the operator to remain at 3.30.2, the registry's `defaultAiProviders` to contain `anthropic/claude`, the ExternalSecret to be Ready, and the provider label to be `anthropic-claude` on the single existing key Secret. Refresh the dashboard and verify Claude is preselected on **Create Workspace**, including when using the homelab sample. Also verify a new workspace for a repository without a devfile receives the fallback `PATH` and the Claude injector. Wait for the dashboard's **Key configured** indicator before starting. Do not enter the key again if recognition is missing; investigate the target Secret's labels and ESO status first.

For the existing `morey-tech-homelab-8sb4` workspace, save work and stop it through the dashboard. Update its devfile from the committed repository version through the dashboard, preserving its volumes and source configuration, so its tooling container has the explicit `PATH`. A Git pull alone does not update an existing DevWorkspace template. Then use **Overview → AI Tool → Change AI Tools** to select Claude, save, and start the workspace. New homelab workspaces receive the default selection on **Create Workspace**. No workspace recreation or PVC deletion is required for the existing workspace.

When migrating an existing workspace from `dashboard-ai`, stop it, deselect Claude and save, then select Claude again and save before starting. The registry change alone does not rewrite its existing injector component. Verify that the generated Claude init container uses `quay.io/che-incubator/tools-injector/claude-code:bump-2.1.332`. This injector migration requires no workspace image rebuild or operator upgrade.

In the workspace terminal:

```bash
test "$(command -v claude)" = /injected-tools/bin/claude
test -x /injected-tools/bin/claude
test -w "$HOME"
claude --version
test -n "${ANTHROPIC_API_KEY:-}" && printf 'Anthropic key is present\n'
for tool in node npm python3 ansible oc kubectl terraform gh; do
  command -v "$tool" || break
done
test "$(readlink "$HOME/.claude")" = /projects/.claude-home/.claude
test -r "$OPENCODE_CONFIG" && printf 'OpenCode platform configuration is mounted\n'
test -n "${MAAS_API_KEY:-}" && printf 'MaaS key is present\n'
```

Verify the injector completes, `claude --version` reports 2.1.332, and a short greeting without tools succeeds using the shared Anthropic account. Check the Claude VS Code extension, then stop/start and verify Claude session persistence. Verify OpenCode separately after selecting its provider as described below. The [startup script](../../../../.devcontainer/postCreate.sh) still persists `~/.claude` on the workspace PVC. Dashboard key recognition, authenticated requests, extension compatibility, and restart persistence are post-deployment checks.

The `devspace-base` and `devspace-homelab` images no longer install Claude CLI. When also changing a workspace image, wait for `Container Build` to publish both images after the human push; the workflow rebuilds homelab against the base image from the same commit. Before restarting on a rebuilt image, select Claude in the workspace AI Tool settings and preserve its image-specific `PATH` as described above. The new-workspace default does not enable Claude in existing workspaces; workspaces without Claude selected have no image-provided CLI. Use a published `sha-...` tag for an explicit workspace image selection when validating a rebuild. Verify that `claude` resolves to `/injected-tools/bin/claude` after rollout.

Local devcontainers that use these images can [install the CLI separately](../../../../containers/devspace-homelab/README.md#claude-code). The repository's Claude VS Code extension recommendation and the Bitwarden-backed API key remain separate from CLI delivery, and the startup script continues to persist Claude sessions.

To disable injection after deployment, stop the workspace, deselect Claude through **Change AI Tools**, and restart. The rebuilt image has no fallback Claude CLI. To restore the previous image installation, select a known pre-removal image SHA in the stopped workspace's devfile before deselecting the provider, or review and revert the image change and wait for CI to rebuild both images. If the registry or Secret label must be reverted, deploy a reviewed Git revert through Argo CD; keep the Bitwarden-backed credential and workspace PVCs. Do not delete the API key through the dashboard as a rollback step.

## OpenCode

The [AI tool registry](ai-tool-registry.yaml) offers `opencodeai/opencode` using the [upstream OpenCode injector](https://quay.io/repository/che-incubator/tools-injector/opencode?tab=tags), selected as `quay.io/che-incubator/tools-injector/opencode:bump-v1.19.4`. Dev Spaces copies its native binary into `/injected-tools/bin/opencode`. Neither `devspace-base` nor `devspace-homelab` installs OpenCode. Claude remains the only default AI tool; select OpenCode explicitly, alongside Claude if both CLIs are wanted.

The selected image contains OpenCode 1.19.4, matching the version removed from the workspace image. On 2026-12-01 its multi-architecture index resolved to `sha256:2ad45ec5970fc13d031e0873726e00ddac42923c5b4868e66ed6d291e1e50020`, with Linux amd64 and arm64 images. The [upstream Containerfile](https://github.com/che-incubator/tools-injector/blob/main/dockerfiles/opencode/Dockerfile) installs the native binary directly at `/usr/local/bin/opencode`, preserving the existing HOME/XDG data paths. This works with the dashboard's `init` pattern; no additional injection CLI or custom image build is needed. Use the version-specific tag for Dev Spaces 3.30.2's component naming, and recheck the image version and digest when changing it.

The platform's [OpenCode ConfigMaps](opencode-config.yaml) mount configuration at `/etc/devspaces/opencode` and inject `OPENCODE_CONFIG=/etc/devspaces/opencode/opencode.json` into every user workspace. The default model is `anthropic/claude-sonnet-4-6`, using the existing `ANTHROPIC_API_KEY` from the Bitwarden-managed `claude-code-api-key` Secret. No additional Secret, key copy, `/connect`, or terminal export is needed. The MaaS profile is retained as an explicit alternative below. Configuration changes also affect existing OpenCode workspaces on their next stop/start.

The registry tool's `envVarName` describes the credential variable; the Secret supplies its value. Dev Spaces 3.30.2 matches the **Key configured** badge to the Secret's single `che.eclipse.org/ai-provider-id` label, which remains `anthropic-claude`. OpenCode therefore has no separate badge, but selection is allowed and the CLI receives the same environment variable. Do not create or edit an OpenCode key through **User Preferences → AI Providers Keys**: both tools use `ANTHROPIC_API_KEY`, and dashboard writes would introduce a competing Secret. Rotate the shared key in Bitwarden.

The existing profile disables session sharing and self-updates and asks before using tools. These are [OpenCode configuration](https://opencode.ai/docs/config/) defaults; project/user configuration can override them. Repository `AGENTS.md` instructions still apply.

### Rollout and verification

After review, commit, and the human push, wait for `Container Build` to publish both rebuilt workspace images. The upstream injector is already published; verify the cluster can pull it before selecting OpenCode. Let Argo CD reconcile the registry and ConfigMaps, then refresh the dashboard. For an existing workspace, save work, stop it, select **OpenCode** under **Overview → AI Tool → Change AI Tools**, and restart. New workspaces must also select OpenCode explicitly. A workspace running a rebuilt image without that selection will have no OpenCode CLI.

The homelab devfile and CheCluster fallback already preserve the image's `PATH` and mount the persistent OpenCode data volume. For existing workspace definitions, update these through the dashboard while preserving source and volume settings; a Git pull alone does not update the pod template. For custom devfiles, preserve the image-specific `PATH` and declare persistence if needed. The injector uses the native binary without redirecting its data into `/tmp`, so existing sessions remain at `~/.local/share/opencode` (or the configured XDG data directory). Do not delete workspace PVCs to migrate.

In a workspace with OpenCode selected, check without exposing credentials:

```bash
test "$(command -v opencode)" = /injected-tools/bin/opencode
opencode --version
test "$OPENCODE_CONFIG" = /etc/devspaces/opencode/opencode.json
test -n "${ANTHROPIC_API_KEY:-}" && printf 'Anthropic key is present\n'
test -r "$OPENCODE_CONFIG" && printf 'Platform configuration is mounted\n'
opencode models anthropic
opencode
```

Expect version 1.19.4. Ask for a short greeting without tools to verify API access, then verify a session survives a stop/start. Check the VS Code extension with OpenCode selected, and verify both CLIs when both providers are selected. Do not print the key or dump resolved provider configuration. Secret rotation requires a workspace restart to refresh the environment. Session data survives on the existing data volume; caches and UI state outside it remain ephemeral. Image pulls, API access, extension compatibility, and persistence are post-deployment checks.

To disable OpenCode injection, stop the workspace, deselect OpenCode, and restart; the rebuilt workspace image has no fallback binary. To restore the bundled CLI, select a known pre-removal workspace image SHA or deploy a reviewed revert and rebuilt images. Preserve the shared Secret and workspace PVCs. See [local devcontainer installation](../../../../containers/devspace-homelab/README.md#opencode) for usage outside Dev Spaces.

## MaaS model selection

The optional profile `/etc/devspaces/opencode/opencode-maas.json` connects to [OpenShift AI Models-as-a-Service](../redhat-ods-operator/maas/README.md). After selecting the OpenCode injector and synchronizing the MaaS Secret, launch it explicitly:

```bash
OPENCODE_CONFIG=/etc/devspaces/opencode/opencode-maas.json opencode
```

The [key rotator](../redhat-ods-operator/maas/key-rotation/README.md) requests 90-day keys for the shared `devspaces-workspaces` subscription and renews when 30 days remain. An ExternalSecret reads the current key from `devspaces-maas/maas-workspace-key` into `openshift-devspaces/maas-api-key`. Dev Spaces' native `workspaces-config` synchronization copies it to user namespaces during provisioning and on updates. Only the key is injected; rotation metadata stays in the source namespace. No Bitwarden item or manually maintained bootstrap token is needed.

The Secret uses `mount-on-start: true`: rotation updates stored credentials without restarting active workspaces. Existing processes retain their previous key until the workspace is stopped and started. Old keys keep their original expiry, so sessions may eventually receive 401; restart the workspace to load the current key. A workspace started late in a key's lifetime does not get a fresh 90 days of validity. All workspaces share the service account identity and subscription quota, rather than individual user attribution.

For initial rollout, deploy the rotator first and wait for the source Secret, then deploy these defaults. Before opening workspaces, check:

```bash
oc get cronjob,jobs -n devspaces-maas
oc get clustersecretstore devspaces-maas
oc get externalsecret maas-api-key -n openshift-devspaces
oc get secret maas-api-key -n openshift-devspaces
```

Wait for the ExternalSecret's `Ready=True` condition. Existing workspaces need one stop/start to receive the environment. Select the OpenCode injector for custom images as well.

In `/models`, select **Qwen3 4B Instruct (local, MaaS)** or **Claude Sonnet 4.6 (MaaS)**. Claude is the profile's initial model. Qwen uses OpenAI Chat Completions; Claude uses native Anthropic Messages to preserve streaming. The Claude provider explicitly sends `Authorization: Bearer` because MaaS does not accept the Anthropic SDK's `x-api-key` header for client authentication. Both use `https://maas.apps.ocp-mgmt.rh-lab.morey.tech/v1` and the same MaaS key. This selects the requested model explicitly; it does not provide automatic fallback. The local model's context window is 32,768 tokens, so start a fresh session if a Claude conversation is too large.

Native Anthropic passthrough is not subject to MaaS token metering in this preview; retain spending limits at Anthropic. See the platform guide for post-deployment streaming, tool-call, authentication, and large-request checks.

Run `opencode` without the override to return to the default direct Anthropic profile.

## Default workspace components

The [CheCluster](checluster.yaml) defines `spec.devEnvironments.defaultComponents`: the homelab tools container and its persistent OpenCode data volume. This is the platform fallback for repositories without devfile components, including repositories without a devfile. It is not a complete default devfile with commands and events, and does not override repositories that define their own components. See the [CheCluster reference](https://docs.redhat.com/en/documentation/red_hat_openshift_dev_spaces/3.26/pdf/administration_guide/Red_Hat_OpenShift_Dev_Spaces-3.26-Administration_guide-en-US.pdf).

The fallback deliberately has no homelab-specific post-start commands. Repositories with their own devfiles can use a `devspace-base` derivative and declare persistence themselves, as [this repository does](../../../../devfile.yaml). Match the volume mount to that image's home directory (`/home/user` in the base image, `/home/morey-tech` in the homelab image). Changing these defaults affects newly generated workspaces, not existing workspace definitions. After rollout, create a workspace from a repository without a devfile and verify the selected image, OpenCode config/key availability, and session persistence across stop/start.

## Existing NFS workspaces

Changing the CheCluster storage class only affects newly created claims; it does not migrate existing `qnap-nvme` PVCs or change their immutable storage class. Stop NFS-backed workspaces and preserve uncommitted files before enabling container-run capabilities globally. Existing NFS workspaces can still fail on ID-mapped mounts after this change.

After LVM storage is ready, recreate disposable workspaces through Dev Spaces so they receive new LVM claims. For workspaces with data to preserve, create a replacement workspace on LVM and restore a backup or copy files before retiring the old workspace. Do not delete the old claims as a migration shortcut. QNAP's `Retain` policy preserves the old backing directories, but Dev Spaces does not attach them to the new LVM claims automatically.

## GitHub OAuth callback

The existing Bitwarden item supplies the OAuth client ID and secret. Update that GitHub OAuth App's homepage to [Dev Spaces on ocp-mgmt](https://devspaces.apps.ocp-mgmt.rh-lab.morey.tech) and authorization callback to:

```text
https://devspaces.apps.ocp-mgmt.rh-lab.morey.tech/api/oauth/callback
```

Reusing the app moves its callback away from ocp-gpu. If both installations must authenticate concurrently, create a separate GitHub OAuth App and Bitwarden item, then change both remote references in [github-oauth.yaml](github-oauth.yaml). OpenShift login and public repository access can be validated independently of GitHub OAuth.

See the [Red Hat configuration reference](https://docs.redhat.com/en/documentation/red_hat_openshift_dev_spaces/3.26/html/administration_guide/configuring-devspaces) for storage and OAuth fields.

## OCP Home access through Tailscale

The [Tailscale application](../tailscale/README.md) provides an egress proxy to OCP Home using the existing OCP GPU OAuth client and tags, with management-specific device hostnames. The [workspace kubeconfig](ocp-home-kubeconfig.yaml) mounts at `/etc/ocp-home/kubeconfig` when a workspace starts. The homelab image merges it into `KUBECONFIG` through shell initialization, preserving the local ocp-mgmt context as the default.

Only DevWorkspace pods in `admin-devspaces` can reach the proxy, whose shared tailnet identity has `cluster-admin` on OCP Home through the existing grant. Other user namespaces receive the kubeconfig but cannot connect. See [workspace setup and verification](TAILSCALE.md); stop/start existing workspaces after Argo sync to receive the mount.

## GitOps and verification

The system ApplicationSet explicitly enables `openshift-operators-system`, `openshift-lvm-storage-system`, `openshift-devspaces-system`, and `tailscale-system`. Follow the [storage rollout order](../openshift-lvm-storage/README.md#destructive-initialization-and-argo-cd-rollout) before syncing the Dev Spaces cutover; separate Applications are not readiness-ordered. Retry and `SkipDryRunOnMissingResource` support installation while operator CRDs become available.

```bash
kustomize build kubernetes/ocp-mgmt/system/openshift-lvm-storage
kustomize build kubernetes/ocp-mgmt/system/openshift-operators
kustomize build kubernetes/ocp-mgmt/system/openshift-devspaces
oc get applications -n openshift-gitops
oc get subscription devspaces -n openshift-operators
oc get csv -n openshift-operators
oc get checluster devspaces -n openshift-devspaces
oc get route devspaces -n openshift-devspaces
oc get externalsecret github-oauth-config -n openshift-devspaces
oc get clusterexternalsecret claude-code-api-key
oc get pvc -A
oc get storageclass lvms-vg-nvme -o yaml
```

Open the dashboard through OpenShift OAuth, create a homelab workspace, and verify its new PVC uses `lvms-vg-nvme` and becomes Bound when the workspace starts. Confirm the workspace pod has `spec.hostUsers: false`, then run the following in its terminal:

```bash
findmnt -T /projects -o TARGET,FSTYPE
podman run --rm quay.io/podman/hello
```

Expect XFS backing `/projects` and a successful container run. Stop and restart the workspace and verify a saved file persists. Check secret injection without printing credentials. These runtime checks remain pending until the user deploys through Argo CD.
