# Morey Tech Homelab

Production-grade homelab infrastructure running multiple OpenShift clusters with GitOps deployment, demonstrating enterprise Kubernetes patterns, AI/ML workloads, and home automation.

## Architecture Overview

This homelab consists of:
- **Cluster Environments** - Production, management, lab, and local development; the former GPU cluster is retained as migration source material
- **GitOps Deployment** - ArgoCD ApplicationSets for automated multi-cluster management
- **Infrastructure as Code** - Ansible playbooks for configuration management and Terraform for provisioning
- **Automated Dependency Management** - Renovate for continuous updates of Helm charts, container images, and Ansible collections
- **Custom Container Images** - Multi-architecture (amd64/arm64) development containers

### Infrastructure Layers

```
┌─────────────────────────────────────────────────────────┐
│  Applications & Services                                 │
│  (Immich, Home Assistant, AAP, AnythingLLM, etc.)       │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│  GitOps Layer (ArgoCD ApplicationSets)                  │
│  Automated deployment from Git                          │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│  Kubernetes/OpenShift Clusters                          │
│  ocp-home | ocp-mgmt | ocp-lab | kind                   │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│  Virtualization & Infrastructure                        │
│  Proxmox VE (Ansible managed)                           │
└─────────────────────────────────────────────────────────┘
```

## Cluster Environments

| Cluster | Purpose | API Endpoint | Key Features |
|---------|---------|--------------|--------------|
| [ocp-home](kubernetes/ocp-home/README.md) | Production workloads | api.ocp-home.rh-lab.morey.tech:6443 | Intel GPU, external DNS, [VolSync backups and recovery](kubernetes/ocp-home/applications/volsync/README.md) |
| [ocp-gpu](kubernetes/ocp-gpu/README.md) | Migration source (retired cluster) | Retired | Former node is now tr-gpu in ocp-mgmt |
| [ocp-mgmt](kubernetes/ocp-mgmt/README.md) | Recreated management cluster | api.ocp-mgmt.rh-lab.morey.tech:6443 | ms-02/03/04 control-plane/workers, tr-gpu worker; minimal GitOps bootstrap |
| [ocp-lab](kubernetes/ocp-lab/README.md) | Lab experiments | api.ocp-lab.rh-lab.morey.tech:6443 | Testing environment |
| [kind-personal](kubernetes/kind-personal/README.md) | Local development | localhost | Kind cluster bootstrap |

## Repository Structure

```
homelab/
├── kubernetes/          # GitOps Kubernetes manifests
│   ├── ocp-home/       # Production cluster - Immich, Home Assistant, Netbox, Paperless
│   ├── ocp-gpu/        # Former GPU cluster - retained for staged migration
│   ├── ocp-mgmt/       # Management cluster - minimal GitOps, ESO, admin access
│   ├── ocp-lab/        # Lab cluster - Testing and experiments
│   ├── kind-personal/  # Local Kind cluster
│   ├── rubrik/         # Rubrik environment
│   └── README.md       # GitOps workflow documentation
│
├── ansible/            # Infrastructure automation
│   ├── playbooks/      # Proxmox, pfSense, UniFi automation
│   └── README.md       # Renovate workflow for Ansible collections
│
├── terraform/          # Infrastructure provisioning
│   ├── rubrik/         # MAAS-based bare-metal provisioning
│   └── README.md       # Terraform usage documentation
│
├── containers/         # Custom container images
│   ├── devspace-base/     # Base devspace image with GitHub CLI
│   ├── devspace-homelab/  # Homelab-specific development environment (multi-arch)
│   ├── hf-cli/         # HuggingFace CLI tool
│   └── README.md       # Container build conventions
│
├── docs/               # Documentation and decision records
│   └── decision-records/ # MADR architectural decisions
│
├── .devcontainer/      # VS Code DevContainer configuration
├── devfile.yaml        # OpenShift DevSpaces configuration
└── AGENTS.md           # Claude Code workflow documentation
```

## Development Environment

This repository includes a complete development environment with all required tools pre-installed.

### OpenShift DevSpaces (Recommended)

Cloud-based development configuration is retained under `ocp-gpu` for staged migration. DevSpaces is not part of the recreated `ocp-mgmt` bootstrap; use the local DevContainer during migration.

**Access**: Navigate to your OpenShift DevSpaces instance and create workspace from:
```
https://github.com/morey-tech/homelab
```

**Included Tools**: oc, kubectl, kustomize, helm, ansible, terraform, gh CLI

**Extensions**: Automatically installs Claude Code and Ansible extensions via [.vscode/extensions.json](.vscode/extensions.json)

**Claude CLI**: Claude is preselected for new dashboard workspaces and supplied through [Dev Spaces injection](kubernetes/ocp-mgmt/system/openshift-devspaces/README.md#claude-cli-through-the-ai-provider-preview). Existing workspaces can enable it in their AI Tool settings. The container images do not install it.

**OpenCode CLI**: Select OpenCode in the workspace AI Tool settings to receive its injector. It uses the shared Anthropic key and the existing [direct Anthropic profile](kubernetes/ocp-mgmt/system/openshift-devspaces/README.md#opencode). Claude remains the default selection.

**Previous DevSpaces Credential Setup** (ocp-gpu; requires migration):
- **GitHub CLI**: Authenticated using DevSpaces OAuth credentials (no setup required)
- **Claude Code**: API key injected from Bitwarden as `ANTHROPIC_API_KEY` environment variable
- **OCP Home cluster**: `oc --context=ocp-home-tailnet` works in every admin workspace with no login, authenticated by Tailscale ([how it works](docs/tailscale/README.md))

The Claude Code extension will automatically authenticate using the API key when you open a workspace.

### Local DevContainer

For local development with VS Code:

```bash
# Clone repository
git clone https://github.com/morey-tech/homelab.git
cd homelab

# Open in VS Code
code .

# Reopen in Container when prompted
```

**Requirements**: Docker or Podman, VS Code with Dev Containers extension

**Container Images**:
- **Base**: `ghcr.io/morey-tech/homelab/devspace-base:latest` - Base image with GitHub CLI and browser dependencies
- **Homelab**: `ghcr.io/morey-tech/homelab/devspace-homelab:latest` - Full homelab tooling (multi-arch: amd64/arm64)

**Manual Configuration Required**:
- **GitHub CLI**: Run `gh auth login` after container starts
- **Claude Code**: [Install the optional CLI](containers/devspace-homelab/README.md#claude-code), then set `ANTHROPIC_API_KEY` or use a Claude.ai subscription
- **OpenCode**: [Install the optional CLI](containers/devspace-homelab/README.md#opencode) and supply your own configuration and credentials

See [containers/devspace-homelab/README.md](containers/devspace-homelab/README.md) for details.

## Quick Start

### Exploring Clusters

```bash
# Login to production cluster
oc login -u admin --server=https://api.ocp-home.rh-lab.morey.tech:6443

# View all ArgoCD applications
oc get applications -n openshift-gitops

# Check deployed pods across all namespaces
oc get pods -A

# View application routes
oc get routes -A
```

### Testing Configuration Changes

```bash
# Validate Kustomize build locally
kustomize build --enable-helm kubernetes/ocp-home/system/external-secrets/

# Test on live cluster (see kubernetes/README.md for full PR workflow)
oc -n openshift-gitops patch application <app-name> \
  --type=json -p='[{"op": "replace", "path": "/spec/source/targetRevision", "value": "feature-branch"}]'
```

### Running Ansible Playbooks

```bash
cd ansible
ansible-playbook upgrade.yml
```

See subsystem READMEs for detailed workflows.

## Components

### Kubernetes GitOps

GitOps-based deployment using ArgoCD ApplicationSets for multi-cluster management.

**Key Features**:
- Automated application discovery via directory structure
- Kustomize + Helm integration for manifest management
- External Secrets Operator with Bitwarden backend
- PR testing workflow for safe updates
- ServerSideApply for large CRDs

**Documentation**: [kubernetes/README.md](kubernetes/README.md)

**Common Patterns**:
- [GitOps workflow](kubernetes/README.md#gitops-workflow)
- [PR testing](kubernetes/README.md#pr-testing-workflow)
- [Kustomize with Helm](kubernetes/README.md#kustomize-with-helm-charts)
- [OpenShift compatibility](kubernetes/README.md#openshift-compatibility)

### Ansible Configuration Management

Automated management of Proxmox hosts, pfSense firewall, and UniFi network controller.

**Capabilities**:
- Proxmox VE host upgrades and configuration
- VM provisioning and lifecycle management
- Network device configuration (pfSense, UniFi)
- Renovate-based automated Ansible Galaxy collection updates

**Documentation**: [ansible/README.md](ansible/README.md)

**Workflows**:
- [Renovate PR testing](ansible/README.md#renovate-pr-workflow)
- [Breaking change handling](ansible/README.md#handling-breaking-changes)

### Terraform Infrastructure

Bare-metal infrastructure provisioning via MAAS (Metal as a Service) for the Rubrik environment.

**Documentation**: [terraform/README.md](terraform/README.md)

### Container Images

Custom multi-architecture container images for development and tooling.

**Standards**:
- OCI-compliant Containerfiles (not Dockerfile)
- Multi-architecture support (arm64 and amd64)
- Automated builds via GitHub Actions

**Documentation**: [containers/README.md](containers/README.md)

## Workflows

### Issue-to-PR Workflow

This repository uses Claude Code for implementing features and fixes following a structured workflow.

**Process**: Create issue → Comment with approach → Create branch → Implement → Test → Create PR → Merge

**Documentation**: [AGENTS.md](AGENTS.md)

### Dependency Management

Review queued and open updates on the [Renovate Dependency Dashboard](https://github.com/morey-tech/homelab/issues/76).
[Renovate](renovate.json) prioritizes security fixes, then Kubernetes YAML updates, then other dependencies.
Python and npm dependencies inside `kubernetes/` keep the default priority.

Renovate groups Ansible collections, GitHub Actions, and each RR Lessons Python environment into separate PRs.
External DNS, monitoring, and Velero each get one PR for minor and patch updates across clusters.
Major updates stay separate from routine updates.

**Kubernetes Dependencies**:
- Helm chart version updates
- Container image tag updates
- CRD version migrations
- Testing: [kubernetes/README.md - PR Testing Workflow](kubernetes/README.md#pr-testing-workflow)

**Ansible Dependencies**:
- Ansible Galaxy collection updates
- Breaking change detection
- Testing: [ansible/README.md - Renovate PR Workflow](ansible/README.md#renovate-pr-workflow)

### Decision Records

Architectural decisions are documented using MADR (Markdown Any Decision Records).

**Location**: [docs/decision-records/](docs/decision-records/)

**Template**: [docs/decision-records/xxxx-template.md](docs/decision-records/xxxx-template.md)

## Contributing

### Development Setup

1. Set up development environment (DevSpaces or local DevContainer - see above)
2. Authenticate to clusters (see cluster-specific READMEs)
3. Familiarize yourself with the GitOps workflow: [kubernetes/README.md](kubernetes/README.md)

### Making Changes

```bash
# Create feature branch
git checkout -b feat/<feature-name>
# or for fixes:
git checkout -b fix/<fix-name>

# Make changes following existing patterns
# Test locally with kustomize/ansible/terraform

# Create PR with descriptive title and body
gh pr create --title "feat: description" --body "..."
```

### Testing

**Kubernetes Changes**:
1. Local validation: `kustomize build --enable-helm <path>`
2. Live cluster testing by pointing ArgoCD app to PR branch
3. Verify pods are running: `oc get pods -n <namespace>`
4. Check for breaking changes (see [kubernetes/README.md](kubernetes/README.md#checking-for-breaking-changes))

**Ansible Changes**:
1. Syntax check: `ansible-playbook --syntax-check <playbook>.yml`
2. Test playbook execution: `ansible-playbook <playbook>.yml`
3. Verify breaking changes in collection updates

**Terraform Changes**:
1. Format check: `terraform fmt -check`
2. Validate: `terraform validate`
3. Plan: `terraform plan`

### PR Review and Merge

See [AGENTS.md](AGENTS.md) for the standard Claude Code workflow.

For manual PRs:
1. Ensure all tests pass
2. Get review approval
3. Merge with squash: `gh pr merge <pr-number> --squash --delete-branch`

## Technology Stack

**Kubernetes Platform**:
- Red Hat OpenShift 4.x (RHEL CoreOS)
- ArgoCD / OpenShift GitOps
- Kustomize + Helm

**Infrastructure**:
- Proxmox VE (virtualization)
- Ansible (configuration management)
- Terraform + MAAS (bare-metal provisioning)
- pfSense (network routing/firewall)
- UniFi (network management)

**Storage**:
- OpenShift Data Foundation (Ceph)
- CloudNative-PG (PostgreSQL operator)
- Local PV provisioner
- External NFS/SMB

**Security**:
- External Secrets Operator (Bitwarden backend)
- Cert-Manager (Let's Encrypt)
- HTPasswd authentication
- OpenShift Security Context Constraints (SCC)

**AI/ML**:
- NVIDIA GPU Operator
- vLLM inference server
- AnythingLLM RAG application
- Intel GPU support (i915)

**Automation**:
- Renovate (dependency updates)
- GitHub Actions (container builds)
- ArgoCD (continuous deployment)
