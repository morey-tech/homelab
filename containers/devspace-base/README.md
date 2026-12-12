# devspace-base

Base development container image extending Red Hat Universal Developer Image (UDI) with pinned OpenShift clients, GitHub CLI and browser dependencies.

## Purpose

This image serves as the foundation for all morey-tech devspace containers. It provides:

- All tools included in Red Hat UDI (kubectl, oc, helm, kustomize, terraform, kubectx, kubens)
- OpenShift client bundle 4.22.25, replacing UDI's bundled `oc` and `kubectl`
- GitHub CLI (gh) for GitHub operations

## Tools Included

### From Red Hat UDI

- **Kubernetes Utilities**: kubectx, kubens
- **GitOps**: helm, kustomize
- **Infrastructure as Code**: terraform

### Added in devspace-base

- **Kubernetes**: oc 4.22.25 and its matching kubectl, using Red Hat's RHEL 9 binaries for amd64 and arm64
- **GitHub**: gh (GitHub CLI)

## Base Image

- **Upstream**: `quay.io/devfile/universal-developer-image:ubi9-latest`
- **Architecture**: Multi-arch (linux/amd64, linux/arm64)

`OC_VERSION` in the Containerfile pins the OpenShift client bundle to the ocp-mgmt release line. Each architecture's download is verified against Red Hat's published SHA-256 checksum before installation. Update this pin when changing the supported OpenShift release. CI rebuilds `devspace-homelab` after the base image and uses the base image's same-commit tag.

## Build

```bash
podman build -t devspace-base:latest ./containers/devspace-base
```

## Usage

This image is designed to be extended by project-specific devcontainers:

```dockerfile
FROM ghcr.io/morey-tech/homelab/devspace-base:latest

# Add your project-specific tools here
```

## User

Runs as `user` (UID 1001, GID 1001) - the default user from Red Hat UDI.

## CLIs

GitHub CLI is installed and added to PATH. AI CLIs, provider configuration, and credentials are supplied separately through Dev Spaces or your local environment.

To verify installations:
```bash
gh --version
oc version --client
kubectl version --client
```

Claude CLI is supplied by the [Dev Spaces AI-provider injector](../../kubernetes/ocp-mgmt/system/openshift-devspaces/README.md#claude-cli-through-the-ai-provider-preview) when Claude is selected for a workspace. The registry preselects Claude for new dashboard workspaces; users can deselect it. It is not installed in this image or its homelab derivative. For local devcontainers, follow the [separate installation instructions](../devspace-homelab/README.md#claude-code).

OpenCode is also supplied through [AI-provider injection](../../kubernetes/ocp-mgmt/system/openshift-devspaces/README.md#opencode) when selected. It is not installed in this image or its homelab derivative. Local devcontainers can [install it separately](../devspace-homelab/README.md#opencode).

## Browser Support

The image includes runtime dependencies for headless browser operation, supporting VSCode extensions that use Puppeteer or similar browser automation libraries (e.g., Roo Code for URL content fetching).

**Note**: A full browser (Chrome/Chromium) is not installed. Extensions that bundle their own browser binaries (like Puppeteer) will use the provided system libraries.

## Compatibility

- **OpenShift DevSpaces**: Fully compatible
- **VS Code DevContainers**: Fully compatible
- **Podman/Docker**: Direct usage supported
