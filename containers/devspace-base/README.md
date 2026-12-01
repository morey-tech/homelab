# devspace-base

Base development container image extending Red Hat Universal Developer Image (UDI) with OpenCode CLI and GitHub CLI.

## Purpose

This image serves as the foundation for all morey-tech devspace containers. It provides:
- All tools included in Red Hat UDI (kubectl, oc, helm, kustomize, terraform, kubectx, kubens)
- GitHub CLI (gh) for GitHub operations
- OpenCode CLI, with its version pinned in the Containerfile

## Tools Included

### From Red Hat UDI
- **Kubernetes**: kubectl, oc (OpenShift CLI)
- **Kubernetes Utilities**: kubectx, kubens
- **GitOps**: helm, kustomize
- **Infrastructure as Code**: terraform

### Added in devspace-base
- **GitHub**: gh (GitHub CLI)
- **AI Assistants**: opencode (OpenCode CLI)

## Base Image

- **Upstream**: `quay.io/devfile/universal-developer-image:ubi9-latest`
- **Architecture**: Multi-arch (linux/amd64, linux/arm64)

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

GitHub CLI and OpenCode CLI are installed and added to PATH. OpenCode provider configuration and credentials are not included in this image; supply them through the workspace platform or your local environment.

To verify installations:
```bash
gh --version
opencode --version
```

Claude CLI is supplied by the [Dev Spaces AI-provider injector](../../kubernetes/ocp-mgmt/system/openshift-devspaces/README.md#claude-cli-through-the-ai-provider-preview) when Claude is selected for a workspace. The registry preselects Claude for new dashboard workspaces; users can deselect it. It is not installed in this image or its homelab derivative. For local devcontainers, follow the [separate installation instructions](../devspace-homelab/README.md#claude-code).

## Browser Support

The image includes runtime dependencies for headless browser operation, supporting VSCode extensions that use Puppeteer or similar browser automation libraries (e.g., Roo Code for URL content fetching).

**Note**: A full browser (Chrome/Chromium) is not installed. Extensions that bundle their own browser binaries (like Puppeteer) will use the provided system libraries.

## Compatibility

- **OpenShift DevSpaces**: Fully compatible
- **VS Code DevContainers**: Fully compatible
- **Podman/Docker**: Direct usage supported
