# 20 - GitOps

GitOps is an operating model where Git is the single source of truth for cluster state. You don't run `kubectl apply` manually — you commit to Git, and a controller (ArgoCD or Flux) syncs the cluster to match.

---

## The GitOps principle

```
TRADITIONAL (push):
  Developer → CI pipeline → kubectl apply → cluster
  Problem: cluster state diverges from repo over time.
  Someone does a hotfix via kubectl, no record in Git.

GITOPS (pull):
  Developer → Git commit → ArgoCD/Flux detects → applies to cluster
  Cluster continuously reconciles toward the Git state.
  Drift is detected and auto-corrected.
  Git history = full audit log.
  Rollback = git revert.
```

```
Git Repo                    ArgoCD/Flux
┌──────────────┐            ┌────────────────────────────┐
│ k8s/         │            │ Controller (in-cluster)    │
│   deploy.yaml│ ←watches── │   polls repo every 3 min   │
│   svc.yaml   │            │   OR webhook on push       │
│   ingress.yaml            │   compares desired vs actual│
└──────────────┘            │   applies diff             │
                            └────────────────────────────┘
```

---

## ArgoCD

ArgoCD is the most widely used GitOps tool. It runs in the cluster and syncs from Git.

### Install

```bash
kubectl create namespace argocd
kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml

# Access UI
kubectl port-forward svc/argocd-server -n argocd 8080:443

# Get initial admin password
kubectl -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath="{.data.password}" | base64 -d

# Install CLI
brew install argocd
argocd login localhost:8080
```

### Application — the core ArgoCD resource

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: my-api
  namespace: argocd
  finalizers:
  - resources-finalizer.argocd.argoproj.io   # delete owned resources on app delete
spec:
  project: default
  source:
    repoURL: https://github.com/my-org/my-api
    targetRevision: main                      # branch, tag, or commit SHA
    path: k8s/overlays/production             # Kustomize overlay for production
  destination:
    server: https://kubernetes.default.svc   # in-cluster
    namespace: production
  syncPolicy:
    automated:
      prune: true          # delete resources removed from Git
      selfHeal: true       # revert manual kubectl changes
      allowEmpty: false    # don't sync empty (prevent accidents)
    syncOptions:
    - CreateNamespace=true
    - ServerSideApply=true
    retry:
      limit: 5
      backoff:
        duration: 5s
        factor: 2
        maxDuration: 3m
```

```bash
# CLI operations
argocd app list
argocd app get my-api
argocd app sync my-api           # trigger sync now
argocd app rollback my-api 1     # rollback to previous version
argocd app diff my-api           # show what would change on next sync
argocd app history my-api        # see all previous deploys
```

### ApplicationSet — deploy to multiple clusters/namespaces

```yaml
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: my-api-all-envs
  namespace: argocd
spec:
  generators:
  - list:
      elements:
      - env: staging
        cluster: staging-cluster
        namespace: staging
        imageTag: latest
      - env: production
        cluster: production-us-east
        namespace: production
        imageTag: v1.5.2
  template:
    metadata:
      name: 'my-api-{{env}}'
    spec:
      project: default
      source:
        repoURL: https://github.com/my-org/my-api
        targetRevision: main
        path: 'k8s/overlays/{{env}}'
      destination:
        server: '{{cluster}}'
        namespace: '{{namespace}}'
      syncPolicy:
        automated:
          prune: true
          selfHeal: true
```

### Sync waves — control apply order

```yaml
metadata:
  annotations:
    argocd.argoproj.io/sync-wave: "-1"   # apply before wave 0 (e.g., CRDs, namespaces)
    argocd.argoproj.io/sync-wave: "0"    # default
    argocd.argoproj.io/sync-wave: "1"    # apply after wave 0 (e.g., apps that depend on CRDs)
```

Deploy order:
```
wave -1: CRDs, Namespaces
wave  0: ConfigMaps, Secrets, ServiceAccounts
wave  1: Deployments, StatefulSets
wave  2: Ingress, HPA
```

---

## Flux

Flux is the other major GitOps tool. It's more modular and Kubernetes-native (every concept is a CRD).

### Install

```bash
flux install
# or
flux bootstrap github \
  --owner=my-org \
  --repository=cluster-config \
  --branch=main \
  --path=./clusters/production
```

### GitRepository — define the source

```yaml
apiVersion: source.toolkit.fluxcd.io/v1
kind: GitRepository
metadata:
  name: my-api
  namespace: flux-system
spec:
  interval: 1m              # poll interval
  url: https://github.com/my-org/my-api
  ref:
    branch: main
  secretRef:
    name: github-token      # for private repos
```

### Kustomization — apply manifests from a GitRepository

```yaml
apiVersion: kustomize.toolkit.fluxcd.io/v1
kind: Kustomization
metadata:
  name: my-api
  namespace: flux-system
spec:
  interval: 5m
  path: ./k8s/overlays/production
  sourceRef:
    kind: GitRepository
    name: my-api
  prune: true               # delete removed resources
  healthChecks:
  - apiVersion: apps/v1
    kind: Deployment
    name: my-api
    namespace: production
  postBuild:
    substituteFrom:
    - kind: ConfigMap
      name: cluster-vars    # variable substitution in manifests
```

### HelmRelease — deploy a Helm chart via Flux

```yaml
apiVersion: helm.toolkit.fluxcd.io/v2
kind: HelmRelease
metadata:
  name: prometheus-stack
  namespace: monitoring
spec:
  interval: 1h
  chart:
    spec:
      chart: kube-prometheus-stack
      version: ">=45.0.0 <46.0.0"
      sourceRef:
        kind: HelmRepository
        name: prometheus-community
  values:
    prometheus:
      prometheusSpec:
        retention: 30d
    grafana:
      enabled: true
```

---

## Repository structure patterns

### Monorepo — everything in one repo

```
cluster-config/
  apps/
    base/
      my-api/
        deployment.yaml
        service.yaml
        kustomization.yaml
    overlays/
      staging/
        kustomization.yaml    # patches: replicas=1, image=latest
      production/
        kustomization.yaml    # patches: replicas=5, image=v1.5.2
  infrastructure/
    monitoring/
      kustomization.yaml
    ingress/
      kustomization.yaml
  clusters/
    staging/
      apps.yaml               # points to apps/overlays/staging
    production/
      apps.yaml               # points to apps/overlays/production
```

### Multi-repo — separate app config from cluster config

```
app-repo/            (developers own this)
  src/
  Dockerfile
  k8s/base/          # base manifests
  k8s/overlays/      # environment patches

cluster-config-repo/ (platform team owns this)
  clusters/staging/
  clusters/production/
  # references app-repo at specific commit/tag
```

Multi-repo is better at scale — developers don't need access to cluster config.

---

## Kustomize — the standard manifest tool for GitOps

Kustomize patches base manifests without templating. No new syntax.

```yaml
# k8s/base/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: my-api
spec:
  replicas: 1
  template:
    spec:
      containers:
      - name: api
        image: my-api:latest
        resources:
          requests:
            cpu: 100m
            memory: 128Mi
```

```yaml
# k8s/overlays/production/kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

resources:
- ../../base

namePrefix: prod-

images:
- name: my-api
  newTag: v1.5.2              # override image tag

patches:
- target:
    kind: Deployment
    name: my-api
  patch: |-
    - op: replace
      path: /spec/replicas
      value: 5
    - op: replace
      path: /spec/template/spec/containers/0/resources/requests/cpu
      value: "500m"

configMapGenerator:
- name: app-config
  literals:
  - ENV=production
  - LOG_LEVEL=info
```

```bash
# Preview what kustomize produces
kubectl kustomize k8s/overlays/production

# Apply directly
kubectl apply -k k8s/overlays/production
```

---

## Promoting between environments

```
                Git Flow for GitOps

Developer:
  1. Feature PR → merge to main (staging auto-syncs)
  2. Test in staging

Platform/Release:
  3. Update production kustomization.yaml: image tag v1.5.1 → v1.5.2
  4. PR + review + merge
  5. ArgoCD/Flux detects change → syncs production

Rollback:
  git revert the image tag commit
  ArgoCD/Flux applies old tag
  Done in < 2 minutes
```

---

## Secrets in GitOps

Never commit plaintext secrets to Git. Options:

### Sealed Secrets (Bitnami)

```bash
# Install
helm install sealed-secrets sealed-secrets/sealed-secrets -n kube-system

# Seal a secret (encrypted with cluster public key)
kubectl create secret generic db-password \
  --from-literal=password=supersecret \
  --dry-run=client -o yaml | \
  kubeseal --format yaml > sealed-secret.yaml

# Commit sealed-secret.yaml to Git — safe, only cluster can decrypt
git add sealed-secret.yaml && git commit -m "add db password sealed secret"
```

### External Secrets Operator (ESO)

Syncs secrets from AWS Secrets Manager / HashiCorp Vault / GCP Secret Manager into K8s Secrets.

```yaml
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: db-password
  namespace: production
spec:
  refreshInterval: 1h
  secretStoreRef:
    kind: ClusterSecretStore
    name: aws-secrets-manager
  target:
    name: db-password          # creates this K8s Secret
  data:
  - secretKey: password
    remoteRef:
      key: production/db/password    # AWS Secrets Manager path
      property: password
```

Commit the ExternalSecret to Git — not the actual secret value.

---

## ArgoCD vs Flux

| | ArgoCD | Flux |
|---|---|---|
| UI | Full web UI | No built-in UI (use Weave GitOps) |
| Architecture | Single server + repo server | Multiple separate controllers |
| Multi-cluster | Built-in | Via Flux tenancy patterns |
| Helm support | Good | Excellent (HelmRelease is a first-class CRD) |
| Learning curve | Easier to start | More modular but more setup |
| Notifications | Plugin (ArgoCD Notifications) | Built-in alert providers |
| When to choose | Platform team wants UI + RBAC | Pure Kubernetes-native, operator pattern |

---

## Interview questions

**Q: What is GitOps and why use it over kubectl apply in CI?**
GitOps is a model where Git is the desired state and an in-cluster controller continuously syncs the cluster to match. vs. CI applying: GitOps is pull-based (cluster pulls from Git), so CI doesn't need cluster credentials. Drift is automatically corrected — someone doing a hotfix via kubectl is reverted. Git history is a full audit log. Rollback is `git revert`.

**Q: How does ArgoCD handle drift?**
With `selfHeal: true`, ArgoCD watches the cluster for objects that differ from Git. When it detects drift (someone ran kubectl edit, a resource was manually deleted), it re-applies the Git state. The reconciliation interval defaults to 3 minutes but can also be triggered immediately via webhook on git push.

**Q: How do you handle secrets in GitOps without committing them to Git?**
Two patterns: Sealed Secrets (encrypt with cluster public key, commit the encrypted SealedSecret object — only the cluster can decrypt it) or External Secrets Operator (commit a pointer to AWS Secrets Manager / Vault, ESO syncs the actual value as a K8s Secret at runtime). ESO is preferred for production because rotating secrets doesn't require a Git commit.

**Q: What is the difference between ArgoCD Application and ApplicationSet?**
An Application syncs one source to one destination cluster/namespace. An ApplicationSet generates multiple Applications from a template + a generator (list of clusters, matrix of env × cluster, etc.). Use ApplicationSet when deploying the same app to many clusters or many environments — one definition, multiple targets.

**Q: How do you promote a release from staging to production in GitOps?**
Update the production overlay to reference the new image tag (e.g., change `newTag: v1.5.1` to `v1.5.2` in the kustomization.yaml), open a PR, get review, merge. The GitOps controller detects the change and applies it. Rollback is `git revert` of that commit. This creates an audit trail of who promoted what and when.

---

## My notes
<!-- Write your observations after running the examples -->
