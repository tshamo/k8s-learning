# 16 - RBAC Deep Dive

RBAC (Role-Based Access Control) is how Kubernetes controls who can do what. Every kubectl command, every pod calling the API — all go through RBAC. Getting this wrong either locks out your operators or exposes your cluster to privilege escalation.

---

## The four RBAC objects

```
WHO       →   WHAT       →   WHERE
Subject       Role/CR        RoleBinding/CRB

Subject = User | Group | ServiceAccount
Role    = set of rules (verbs on resources)
Binding = connects subject to role
```

| Object | Scope | Purpose |
|---|---|---|
| Role | Namespace | Grant permissions within one namespace |
| ClusterRole | Cluster-wide | Grant permissions cluster-wide (or reusable) |
| RoleBinding | Namespace | Bind a Role (or ClusterRole) to a subject in a namespace |
| ClusterRoleBinding | Cluster-wide | Bind a ClusterRole to a subject cluster-wide |

```
ClusterRole + ClusterRoleBinding  =  cluster-wide access
ClusterRole + RoleBinding         =  reusable role, scoped to one namespace
Role + RoleBinding                =  namespace-only role and access
Role + ClusterRoleBinding         =  INVALID (won't work)
```

---

## Role and ClusterRole

### Role (namespace-scoped)

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: pod-reader
  namespace: production
rules:
- apiGroups: [""]            # "" = core API group (pods, services, configmaps)
  resources: ["pods", "pods/log"]
  verbs: ["get", "list", "watch"]
- apiGroups: ["apps"]        # apps group (deployments, replicasets)
  resources: ["deployments"]
  verbs: ["get", "list"]
```

### ClusterRole (cluster-wide or reusable)

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: secret-reader
rules:
- apiGroups: [""]
  resources: ["secrets"]
  verbs: ["get", "list"]
- apiGroups: [""]
  resources: ["namespaces"]
  verbs: ["get", "list", "watch"]
- apiGroups: ["apps"]
  resources: ["deployments", "replicasets", "statefulsets"]
  verbs: ["get", "list", "watch", "create", "update", "patch", "delete"]
- nonResourceURLs: ["/healthz", "/metrics"]   # HTTP paths, not resources
  verbs: ["get"]
```

### All verbs

| Verb | HTTP | What it does |
|---|---|---|
| get | GET (single) | Read one resource |
| list | GET (collection) | Read all resources of a type |
| watch | GET (watch stream) | Watch for changes |
| create | POST | Create new resource |
| update | PUT | Replace entire resource |
| patch | PATCH | Partial update |
| delete | DELETE | Delete one resource |
| deletecollection | DELETE (collection) | Delete all matching resources |
| escalate | special | Modify roles to grant more perms than you have |
| bind | special | Create bindings that grant more perms than you have |
| impersonate | special | Act as another user/group/SA |

### apiGroups cheat sheet

```bash
# List all API groups and resources
kubectl api-resources -o wide

# Common groups:
# ""              → pods, services, endpoints, configmaps, secrets, nodes, namespaces, pv, pvc
# "apps"          → deployments, replicasets, statefulsets, daemonsets
# "batch"         → jobs, cronjobs
# "networking.k8s.io" → ingresses, networkpolicies
# "rbac.authorization.k8s.io" → roles, clusterroles, rolebindings
# "storage.k8s.io" → storageclasses, persistentvolumes
# "autoscaling"   → horizontalpodautoscalers
```

---

## RoleBinding and ClusterRoleBinding

### RoleBinding — binds in one namespace

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: dev-pod-reader
  namespace: production
subjects:
- kind: User
  name: alice@example.com    # matches the username in the kubeconfig certificate
  apiGroup: rbac.authorization.k8s.io
- kind: Group
  name: dev-team             # matches a group in the certificate
  apiGroup: rbac.authorization.k8s.io
- kind: ServiceAccount
  name: my-app-sa
  namespace: production      # namespace required for ServiceAccount
roleRef:
  kind: Role                 # or ClusterRole
  name: pod-reader
  apiGroup: rbac.authorization.k8s.io
```

### ClusterRoleBinding — binds cluster-wide

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: cluster-admin-binding
subjects:
- kind: User
  name: alice@example.com
  apiGroup: rbac.authorization.k8s.io
roleRef:
  kind: ClusterRole
  name: cluster-admin        # built-in — full access to everything
  apiGroup: rbac.authorization.k8s.io
```

**Built-in ClusterRoles:**
| ClusterRole | What it grants |
|---|---|
| cluster-admin | Everything — use only for cluster admins |
| admin | Full access within a namespace (via RoleBinding) |
| edit | Read/write most resources, no RBAC |
| view | Read-only on most resources |
| system:node | What kubelets need |

---

## ServiceAccounts

Every pod runs as a ServiceAccount. If you don't specify one, it uses `default` — which has no permissions by default (but can be given some accidentally).

```yaml
# Create a dedicated ServiceAccount
apiVersion: v1
kind: ServiceAccount
metadata:
  name: my-app-sa
  namespace: production
automountServiceAccountToken: false   # opt out of auto-mounting token

---
# Give it permissions
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: my-app-role
  namespace: production
rules:
- apiGroups: [""]
  resources: ["configmaps"]
  verbs: ["get", "list", "watch"]

---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: my-app-binding
  namespace: production
subjects:
- kind: ServiceAccount
  name: my-app-sa
  namespace: production
roleRef:
  kind: Role
  name: my-app-role
  apiGroup: rbac.authorization.k8s.io

---
# Use the SA in a pod
apiVersion: v1
kind: Pod
spec:
  serviceAccountName: my-app-sa
  automountServiceAccountToken: true   # override SA-level if needed
  containers:
  - name: app
    image: myapp:v1
```

The token is mounted at `/var/run/secrets/kubernetes.io/serviceaccount/token`. The pod uses it to call the K8s API.

### Principle of least privilege

```
BAD:  use default SA with cluster-admin
GOOD: dedicated SA per app, minimal permissions

Check what a pod is using:
kubectl get pod my-pod -o jsonpath='{.spec.serviceAccountName}'

Check if token is auto-mounted:
kubectl get pod my-pod -o jsonpath='{.spec.automountServiceAccountToken}'
```

---

## IRSA — IAM Roles for Service Accounts (EKS)

In EKS, pods can assume AWS IAM roles via IRSA. No hardcoded AWS credentials in pods.

```yaml
# ServiceAccount with IAM role annotation
apiVersion: v1
kind: ServiceAccount
metadata:
  name: s3-reader-sa
  namespace: production
  annotations:
    eks.amazonaws.com/role-arn: arn:aws:iam::123456789:role/S3ReaderRole
```

The EKS OIDC provider exchanges the K8s token for AWS credentials. The pod gets temporary AWS credentials via the token file.

---

## Checking and auditing RBAC

```bash
# Can this user do this action?
kubectl auth can-i get pods --as=alice@example.com -n production
kubectl auth can-i create deployments --as=system:serviceaccount:production:my-app-sa
kubectl auth can-i '*' '*'   # can I do everything?

# What can this ServiceAccount do?
kubectl auth can-i --list --as=system:serviceaccount:production:my-app-sa -n production

# What bindings exist in a namespace?
kubectl get rolebindings -n production -o wide
kubectl get clusterrolebindings -o wide | grep alice

# Who has access to secrets in production?
kubectl get rolebindings,clusterrolebindings -A -o json | \
  jq '.items[] | select(.roleRef.name=="secret-reader") | .subjects'

# Describe a role to see all its rules
kubectl describe clusterrole edit

# Find all subjects bound to cluster-admin (security audit)
kubectl get clusterrolebindings -o json | \
  jq -r '.items[] | select(.roleRef.name=="cluster-admin") | 
  .subjects[]? | "\(.kind)/\(.name)"'
```

---

## Common RBAC mistakes and how to fix them

### 1. Overly broad wildcard permissions

```yaml
# BAD — grants everything in apps group
rules:
- apiGroups: ["apps"]
  resources: ["*"]
  verbs: ["*"]

# GOOD — only what the app needs
rules:
- apiGroups: ["apps"]
  resources: ["deployments"]
  verbs: ["get", "list", "watch"]
```

### 2. Granting `escalate` or `bind` accidentally

If you grant `escalate` verb, the subject can modify roles to grant themselves more permissions. If you grant `bind`, they can create bindings to roles they don't have. Never grant these unless intentional.

### 3. Not scoping to specific resource names

```yaml
# Can read ALL secrets in the namespace
rules:
- apiGroups: [""]
  resources: ["secrets"]
  verbs: ["get"]

# Can only read specific secrets
rules:
- apiGroups: [""]
  resources: ["secrets"]
  resourceNames: ["app-config-secret", "tls-cert"]
  verbs: ["get"]
```

### 4. Default ServiceAccount has too much access

```bash
# Check if default SA has any bindings (it shouldn't)
kubectl get rolebindings,clusterrolebindings -A -o json | \
  jq '.items[] | select(.subjects[]?.name=="default" and .subjects[]?.kind=="ServiceAccount")'
```

### 5. Using cluster-admin for everything

```bash
# Find all cluster-admin bindings (should be very few)
kubectl get clusterrolebindings -o wide | grep cluster-admin
```

---

## RBAC for multi-tenant clusters

```
Namespace = tenant boundary
Each team gets their own namespace.
Each team's SA has Role + RoleBinding in their namespace only.
Platform team has ClusterRole for cluster-wide ops.

namespace: team-alpha
  Role: alpha-developer
  RoleBinding: alpha-devs → alpha-developer

namespace: team-beta
  Role: beta-developer
  RoleBinding: beta-devs → beta-developer

Cluster-wide:
  ClusterRole: platform-admin
  ClusterRoleBinding: platform-team → platform-admin
```

---

## Aggregated ClusterRoles

ClusterRoles can aggregate rules from other ClusterRoles using label selectors. The built-in `view`, `edit`, `admin` roles work this way — you can extend them.

```yaml
# Add custom resource to the view role
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: my-crd-viewer
  labels:
    rbac.authorization.k8s.io/aggregate-to-view: "true"  # aggregated into view role
rules:
- apiGroups: ["mycompany.io"]
  resources: ["myresources"]
  verbs: ["get", "list", "watch"]
```

---

## Interview questions

**Q: What is the difference between a Role and a ClusterRole?**
A Role grants permissions in a single namespace. A ClusterRole grants permissions cluster-wide — or can be used as a template bound to specific namespaces via RoleBinding. The pattern "ClusterRole + RoleBinding" lets you define a role once and apply it in many namespaces, which is cleaner than creating identical Roles in every namespace.

**Q: Can a RoleBinding reference a ClusterRole?**
Yes. This is actually a common pattern: define a ClusterRole once (e.g., `pod-reader`) and then create RoleBindings in specific namespaces to grant that role. The access is scoped to the namespace of the RoleBinding, not cluster-wide. ClusterRoleBinding + ClusterRole = cluster-wide access.

**Q: How do you check what a ServiceAccount is allowed to do?**
`kubectl auth can-i --list --as=system:serviceaccount:<namespace>:<sa-name> -n <namespace>`. The format for ServiceAccount impersonation is `system:serviceaccount:<namespace>:<name>`.

**Q: What is the principle of least privilege and how do you apply it in K8s?**
Each ServiceAccount should have only the permissions it actually needs — specific verbs on specific resources. Use `resourceNames` to scope to specific secret names. Disable `automountServiceAccountToken` by default and only enable it for pods that need it. Avoid wildcards. Run `kubectl auth can-i --list` periodically to audit.

**Q: How do IRSA and ServiceAccounts work together in EKS?**
You annotate a ServiceAccount with an IAM role ARN. The EKS pod identity mutating webhook injects environment variables (`AWS_ROLE_ARN`, `AWS_WEB_IDENTITY_TOKEN_FILE`) into pods using that SA. The AWS SDK in the pod automatically exchanges the K8s OIDC token for temporary AWS credentials from STS. No hardcoded secrets needed.

---

## My notes
<!-- Write your observations after running the examples -->
