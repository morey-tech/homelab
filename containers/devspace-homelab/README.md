# devspace-homelab

Homelab-specific development container with pre-installed tools for Kubernetes, GitOps, and Infrastructure as Code.

This image extends `devspace-base` which provides GitHub CLI and base Kubernetes tools.

## Tools Included

### From devspace-base
| Category | Tools |
|----------|-------|
| Kubernetes | kubectl, oc (OpenShift CLI) |
| Kubernetes Utilities | kubectx, kubens |
| GitOps | helm, kustomize |
| Infrastructure as Code | terraform |
| Cloud | gh (GitHub CLI) |

### Added in devspace-homelab
| Category | Tools |
|----------|-------|
| Kubernetes | k9s, kubeneat, konfig |
| GitOps | argocd, kubeseal |
| IaC | vcluster |
| Cloud | ocm (OpenShift Cluster Manager) |
| Python | ansible, ansible-lint, black, yamllint, proxmoxer |

## Claude Code

Claude CLI is supplied by the [Dev Spaces AI-provider injector](../../kubernetes/ocp-mgmt/system/openshift-devspaces/README.md#claude-cli-through-the-ai-provider-preview). The registry preselects Claude for new dashboard workspaces, including the homelab sample; users can deselect it. Existing workspaces keep their current selection: stop the workspace and enable Claude under **Overview → AI Tool → Change AI Tools** before restarting. Workspaces without Claude selected do not receive the CLI. The repository still recommends the Claude VS Code extension and persists `~/.claude` in its Dev Spaces startup script.

Local devcontainers use the same image and do not receive Dev Spaces injection. If you want the CLI locally, run the [native installer](https://code.claude.com/docs/en/setup#install-claude-code) inside the local devcontainer:

```bash
curl -fsSL https://claude.ai/install.sh | bash
claude --version
```

Authenticate with your own API key or Claude account. This is an optional installation in the local container, not part of the image build or startup script; repeat it after recreating the local container unless you persist its installation directory.

## OpenCode

OpenCode is supplied by the [upstream OpenCode injector](https://quay.io/repository/che-incubator/tools-injector/opencode?tab=tags), not installed in either workspace image. Select **OpenCode** when creating a workspace, or stop an existing workspace and enable it under **Overview → AI Tool → Change AI Tools** before restarting. Claude remains the default provider; select both if you want both CLIs.

The [Dev Spaces platform ConfigMaps](../../kubernetes/ocp-mgmt/system/openshift-devspaces/opencode-config.yaml) select the direct Anthropic profile with `anthropic/claude-sonnet-4-6`. It reads the existing Bitwarden-backed `ANTHROPIC_API_KEY`; no separate OpenCode key is needed. The MaaS profile remains available explicitly. The dashboard's **Key configured** badge stays attached to Claude's managed Secret label; its absence on OpenCode does not block injection or authentication. Do not add a duplicate key through the dashboard.

The repository's [devfile](../../devfile.yaml) persists `~/.local/share/opencode` on a workspace volume for sessions and any locally saved authentication. The platform supplies the same volume for its fallback workspace container. Project configuration can override platform defaults. The native injector preserves these HOME/XDG paths. CLI upgrades require selecting and verifying a new upstream injector tag in the registry; the workspace images do not need a rebuild. Platform configuration changes require GitOps reconciliation and workspace restart.

Local devcontainers do not receive injection. To install OpenCode separately in a local container:

```bash
npm install --global --prefix "$HOME/.local" opencode-ai@1.19.4
export PATH="$HOME/.local/bin:$PATH"
opencode --version
```

Supply your own configuration and credentials. This optional installation is not part of the image or startup script; repeat it after recreation unless its installation directory is persisted.

See [Dev Spaces setup and verification](../../kubernetes/ocp-mgmt/system/openshift-devspaces/README.md#opencode) for rollout steps.

## Kubernetes contexts in Dev Spaces

The [OCP GPU Dev Spaces configuration](../../kubernetes/ocp-gpu/system/openshift-devspaces/TAILSCALE.md) mounts the OCP Home proxy kubeconfig at `/etc/ocp-home/kubeconfig`. The image's [ocp-home-kubeconfig.sh](ocp-home-kubeconfig.sh), installed in `~/.bashrc.d`, exports `KUBECONFIG=$HOME/.kube/config:/etc/ocp-home/kubeconfig` in interactive shells when that mount exists.

```bash
oc config get-contexts
oc get pods                                      # Local OCP GPU cluster (default)
oc --context=ocp-home-tailnet get pods -A         # OCP Home through Tailscale
```

The additional context uses the proxy's identity, which has `cluster-admin` on OCP Home, and works only from `admin-devspaces` workspaces. Outside Dev Spaces the mount is absent, so the snippet does nothing.

Do not set `KUBECONFIG` as an image `ENV` or container environment variable. The Dev Spaces dashboard writes the user's kubeconfig to the directory derived from `KUBECONFIG`, and cannot handle a multi-path value ([eclipse-che/che#23972](https://github.com/eclipse-che/che/issues/23972)).

## GitHub CLI Authentication

- **DevSpaces**: Automatically authenticated using OAuth credentials
- **Local DevContainer**: Requires manual `gh auth login`

## Build

CI rebuilds this image when `devspace-base` changes and uses the base image's same-commit SHA tag. Homelab-only builds and local builds use the published base `latest` by default; override `DEVSPACE_BASE_IMAGE` with a published immutable reference for a reproducible base selection.

```bash
podman build -t devspace-homelab:latest ./containers/devspace-homelab
```

## Usage

This image is designed to be used as a VS Code devcontainer base image.

Future: Update `.devcontainer/devcontainer.json` to use:
```json
{
  "image": "ghcr.io/<owner>/homelab/devcontainer:latest"
}
```

Instead of:
```json
{
  "build": {
    "dockerfile": "Dockerfile"
  }
}
```

## User

Runs as `morey-tech` user (UID 1001) with sudo privileges.
