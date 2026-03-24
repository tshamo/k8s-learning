# 13 - Namespaces

Namespaces are K8s's way of dividing one cluster into isolated virtual clusters.

---

## What a namespace is

A namespace is a logical boundary inside a cluster. Most K8s objects live inside one:

```
CLUSTER
├── namespace: kube-system       ← K8s internals (CoreDNS, kube-proxy, etc.)
├── namespace: kube-public       ← publicly readable data (cluster-info)
├── namespace: kube-node-lease   ← node heartbeat objects (don't touch)
├── namespace: default           ← where resources go if you don't specify
├── namespace: production        ← your app in prod
├── namespace: staging           ← your app in staging
└── namespace: monitoring        ← Prometheus, Grafana, etc.
```

Objects that are NOT namespaced (cluster-scoped):
- Nodes
- PersistentVolumes
- StorageClasses
- ClusterRoles / ClusterRoleBindings
- Namespaces themselves

---

## Why namespaces matter

### 1. Isolation
Different teams, environments, or apps in one cluster without stepping on each other.

### 2. RBAC scoping
Give a team access to only their namespace:
```yaml
# Developer can do anything in staging, nothing in production
kind: RoleBinding
subjects:
- kind: User
  name: alice
roleRef:
  kind: ClusterRole
  name: edit              # built-in role
namespace: staging        # scoped to staging only
```

### 3. Resource quotas per team
```yaml
apiVersion: v1
kind: ResourceQuota
metadata:
  name: team-quota
  namespace: team-a
spec:
  hard:
    requests.cpu: "4"
    requests.memory: "8Gi"
    limits.cpu: "8"
    limits.memory: "16Gi"
    pods: "20"
```
Team A cannot exceed this even if the cluster has spare capacity.

### 4. Easy cleanup
```bash
kubectl delete namespace staging     # deletes EVERYTHING in staging
```
One command. No hunting for individual resources.

### 5. Network isolation (with NetworkPolicy)
```yaml
# Block all cross-namespace traffic by default
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: deny-from-other-namespaces
  namespace: production
spec:
  podSelector: {}
  ingress:
  - from:
    - podSelector: {}      # only from pods in the SAME namespace
```

---

## DNS across namespaces

This is where namespace knowledge shows up in real debugging:

```
# Same namespace — short name works
http://api-svc

# Cross-namespace — must use full name
http://api-svc.production.svc.cluster.local

# Pattern:
<service-name>.<namespace>.svc.cluster.local
```

```bash
# Test cross-namespace DNS from inside a pod
kubectl run test --image=busybox --rm -it -- \
  nslookup api-svc.production.svc.cluster.local
```

---

## Built-in namespace labels

K8s automatically adds a label to every namespace — useful for NetworkPolicy:

```bash
kubectl get namespace production --show-labels
# NAME         STATUS   LABELS
# production   Active   kubernetes.io/metadata.name=production
```

Use this label in NetworkPolicy to allow/deny by namespace:
```yaml
namespaceSelector:
  matchLabels:
    kubernetes.io/metadata.name: monitoring    # allow from monitoring namespace
```

---

## Essential commands

```bash
# List all namespaces
kubectl get namespaces
kubectl get ns          # short form

# Create a namespace
kubectl create namespace staging

# Run commands in a specific namespace
kubectl get pods -n production
kubectl get pods --namespace production     # same thing

# See everything across ALL namespaces
kubectl get pods -A
kubectl get pods --all-namespaces

# Set default namespace for your session (so you don't type -n every time)
kubectl config set-context --current --namespace=production
# Now all commands run in production without -n

# Check current context + default namespace
kubectl config get-contexts
kubectl config view --minify | grep namespace

# Delete namespace (and everything in it)
kubectl delete namespace staging
```

---

## Namespace conventions

| Pattern | When |
|---|---|
| One namespace per environment | Simple apps: `myapp-dev`, `myapp-staging`, `myapp-prod` |
| One namespace per team | Platform teams: `team-payments`, `team-identity` |
| One namespace per app per env | Large orgs: `payments-prod`, `payments-staging` |
| Shared infra namespace | `monitoring`, `logging`, `ingress-nginx` — cross-team tools |

**Never use `default` for production workloads.** It has no RBAC scoping, no quotas, and no isolation.

---

## Namespace in every YAML

```yaml
metadata:
  name: my-deployment
  namespace: production    # always set this — never rely on default
```

Or specify at apply time (overrides what's in the file):
```bash
kubectl apply -f deployment.yaml -n production
```

---

## What you can and can't isolate with namespaces

| Isolates | Does NOT isolate |
|---|---|
| RBAC permissions | Node access (pods from any namespace run on same nodes) |
| Resource quotas | Network traffic (need NetworkPolicy too) |
| DNS short names | Persistent volumes (PVs are cluster-scoped) |
| Easy cleanup | Cluster-wide configs (StorageClass, ClusterRole) |

Namespaces are **not a security boundary** on their own. A privileged pod can escape namespace isolation at the kernel level. For hard multi-tenancy (untrusted tenants), use separate clusters.

---

## Interview questions

**Q: What is a namespace and why would you use one over separate clusters?**
A namespace is a logical partition inside a cluster — same physical infrastructure, separate RBAC, quotas, and DNS. Use namespaces for environments (dev/staging/prod) or teams in the same org where you want shared infrastructure but isolated permissions. Use separate clusters when you need hard isolation (compliance, different cloud regions, or truly untrusted tenants).

**Q: Are namespaces a security boundary?**
Not by themselves. Namespaces isolate RBAC and quotas but not the Linux kernel. A container with `privileged: true` or `hostPID: true` can see processes from other namespaces. Real isolation requires NetworkPolicy (for network), PodSecurity standards (restrict privileged containers), and for true multi-tenant isolation — separate clusters.

**Q: What happens to DNS when you move a service to a different namespace?**
The ClusterIP stays the same but the DNS name changes. Anything calling the short name (`api-svc`) from the same namespace still works. Anything calling from a different namespace that was using the short name breaks — it needs the full FQDN (`api-svc.old-namespace.svc.cluster.local`). This is a common source of breakage when reorganizing namespaces.

**Q: How would you give a developer access to staging but not production?**
Create a RoleBinding in the `staging` namespace binding the developer's user to the `edit` ClusterRole. Do not create any RoleBinding in `production`. Since Roles are namespace-scoped, this grants edit in staging only. Use `kubectl auth can-i` to verify:
```bash
kubectl auth can-i get pods -n staging --as alice    # yes
kubectl auth can-i get pods -n production --as alice  # no
```

---

## My notes
<!-- Write what you observed -->
