# 10 - Kubernetes Best Practices

Real-life practices used in production. Each section explains WHY — not just what to do.

---

## 1. Security

### Run as non-root — always
```yaml
securityContext:
  runAsNonRoot: true
  runAsUser: 1000
  runAsGroup: 1000
  fsGroup: 1000                     # group for volume mounts
  readOnlyRootFilesystem: true      # prevent writing to container filesystem
  allowPrivilegeEscalation: false
  capabilities:
    drop:
    - ALL                           # drop all Linux capabilities
    add:
    - NET_BIND_SERVICE              # add back only what you need
```

**Why:** A container running as root that escapes containment has root on the node.
Most apps do not need root. If your app breaks when you add this, that is a signal to fix the app, not skip this.

**Real-life:** In the srcore repo (`droid-rollout.yaml`) you will see `runAsUser: 7447` and `runAsNonRoot: true`. This is exactly this pattern.

---

### Use RBAC — least privilege for every ServiceAccount
```yaml
# ServiceAccount for the app
apiVersion: v1
kind: ServiceAccount
metadata:
  name: myapp
  namespace: production

---
# Role: only the permissions this app needs
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: myapp-role
  namespace: production
rules:
- apiGroups: [""]
  resources: ["configmaps"]
  verbs: ["get", "list"]           # read-only, specific resource only
- apiGroups: [""]
  resources: ["secrets"]
  verbs: ["get"]
  resourceNames: ["myapp-secret"]  # only this specific secret

---
# Bind the role to the service account
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: myapp-rolebinding
  namespace: production
subjects:
- kind: ServiceAccount
  name: myapp
  namespace: production
roleRef:
  kind: Role
  apiGroup: rbac.authorization.k8s.io
  name: myapp-role
```

**Why:** By default, pods use the `default` ServiceAccount which has no extra permissions. If your app needs to call the K8s API (e.g. read ConfigMaps), create a dedicated ServiceAccount with exactly the permissions needed — nothing more.

**Role vs ClusterRole:** Role applies to one namespace. ClusterRole applies cluster-wide. Use Role unless you need cross-namespace access.

---

### Never use `default` namespace in production
```bash
# Bad — everything in default
kubectl apply -f app.yaml

# Good — use namespaces to isolate teams and environments
kubectl create namespace production
kubectl create namespace staging
kubectl apply -f app.yaml -n production
```

**Why:** Namespaces give you:
- Isolation: RBAC can scope permissions per namespace
- Resource quotas: limit how much CPU/memory a team can use
- Network policies: restrict traffic between namespaces
- Easier cleanup: `kubectl delete namespace staging` removes everything

---

### Disable automounting of service account tokens when not needed
```yaml
spec:
  automountServiceAccountToken: false   # add to pod spec if app doesn't call K8s API
```

**Why:** By default every pod gets a token that can authenticate to the K8s API. If your app never calls the K8s API, disable it — one less credential that can be stolen.

---

## 2. Resource Management

### Always set requests AND limits — on every container
```yaml
resources:
  requests:
    memory: "256Mi"    # scheduler uses this to find a node
    cpu: "250m"        # guaranteed minimum CPU
  limits:
    memory: "512Mi"    # OOMKilled if exceeded
    cpu: "1000m"       # throttled if exceeded (not killed)
```

**Why requests matter:** Without requests, scheduler places pods on nodes that are already full. Node becomes overloaded → all pods slow down or get killed.

**Why limits matter:** Without memory limits, one pod can consume all node memory and trigger OOMKill on other pods. Without CPU limits, one pod can starve others (though CPU is compressible — it throttles, not kills).

**Memory limit = OOMKill. CPU limit = throttle.** Know this difference cold.

---

### Use LimitRange to set defaults for a namespace
```yaml
apiVersion: v1
kind: LimitRange
metadata:
  name: default-limits
  namespace: production
spec:
  limits:
  - type: Container
    default:
      memory: "256Mi"
      cpu: "500m"
    defaultRequest:
      memory: "128Mi"
      cpu: "100m"
    max:
      memory: "2Gi"
      cpu: "2"
```

**Why:** Any pod deployed without explicit resource settings gets these defaults. Prevents teams from accidentally deploying unlimited containers.

---

### Use ResourceQuota to cap a namespace
```yaml
apiVersion: v1
kind: ResourceQuota
metadata:
  name: production-quota
  namespace: production
spec:
  hard:
    requests.cpu: "10"          # total CPU requests across all pods
    requests.memory: "20Gi"
    limits.cpu: "20"
    limits.memory: "40Gi"
    pods: "50"                  # max pods in namespace
    count/deployments.apps: "20"
```

**Why:** Prevents one team from consuming all cluster resources. In multi-tenant clusters this is essential.

---

## 3. Reliability

### 3 replicas minimum in production — never 1
```yaml
spec:
  replicas: 3    # minimum for production
```

**Why:** With 1 replica, any pod restart = downtime. With 2 replicas, a rolling update leaves 1 pod (50% capacity). With 3, you always have 2 pods serving traffic during updates and node failures.

---

### Spread replicas across nodes AND availability zones
```yaml
affinity:
  podAntiAffinity:
    # Required: never two pods on the same node
    requiredDuringSchedulingIgnoredDuringExecution:
    - labelSelector:
        matchLabels:
          app: myapp
      topologyKey: kubernetes.io/hostname

  # Preferred: spread across availability zones
  podAntiAffinity:
    preferredDuringSchedulingIgnoredDuringExecution:
    - weight: 100
      podAffinityTerm:
        labelSelector:
          matchLabels:
            app: myapp
        topologyKey: topology.kubernetes.io/zone
```

**required vs preferred:** `required` = pod will not be scheduled if constraint cannot be met (risky if you scale up beyond node count). `preferred` = scheduler tries its best but places the pod anyway.

**Real-life:** In the srcore `helm.tf`, the HPA is set to `minReplicas: 3, maxReplicas: 3` — always exactly 3 replicas. This is deliberate for a stateful-ish app with EFS.

---

### Set a PodDisruptionBudget
```yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: myapp-pdb
spec:
  minAvailable: 2        # OR use maxUnavailable: 1
  selector:
    matchLabels:
      app: myapp
```

**minAvailable vs maxUnavailable:**
- `minAvailable: 2` — at least 2 pods must be running
- `maxUnavailable: 1` — at most 1 pod can be unavailable
Both are equivalent for a 3-replica deployment but think in terms of what is safer to express.

---

### Use a startupProbe for slow-starting apps
```yaml
startupProbe:
  httpGet:
    path: /health
    port: 8080
  failureThreshold: 30   # 30 attempts × 10s = 5 minutes max startup time
  periodSeconds: 10

# Once startupProbe passes, liveness and readiness take over
livenessProbe:
  httpGet:
    path: /health
    port: 8080
  periodSeconds: 10
```

**Why:** If your app takes 2 minutes to start and your liveness `initialDelaySeconds` is only 30s, K8s kills the pod before it ever starts. `startupProbe` disables liveness and readiness until the app is actually started.

---

## 4. Observability

### Use structured logging
Your app should log JSON, not plain text. Centralized log systems (Splunk, CloudWatch, Datadog) can parse fields from JSON automatically.

```python
# Bad
print("User login failed for user123")

# Good
import json
print(json.dumps({"event": "login_failed", "user": "user123", "reason": "invalid_password"}))
```

**Real-life:** In srcore, you will see rsyslog sidecar annotations injecting log shipping:
```yaml
rsyslog.k8s-integration.sfdc.com/inject: enabled
rsyslog.k8s-integration.sfdc.com/log-configs: '[{"id":"cuj-portal-log","source_type":"cuj-portal","paths":["/data/cuj_portal/logs/cuj_portal.log"]}]'
```
This is the production pattern — logs written to a file, sidecar ships them to Splunk.

---

### Expose a /health endpoint — separate liveness from readiness
```
GET /health/live   → 200 if process is alive (simple — never checks dependencies)
GET /health/ready  → 200 if app can serve traffic (checks DB connection, etc.)
```

**Why separate:** If your database is down, you want readiness to fail (stop traffic to this pod) but NOT liveness (don't restart the pod — restarting won't fix the database). If both use the same endpoint and your DB goes down, K8s restarts all your pods for no reason — making a bad situation worse.

---

### Add labels to everything — consistently
```yaml
metadata:
  labels:
    app: myapp            # app name
    version: "1.2.3"      # current version
    component: api        # api, worker, cache
    environment: prod     # prod, staging, dev
    team: platform-eng    # owning team
    managed-by: helm      # how it was deployed
```

**Why:** Labels power `kubectl` filters, Service selectors, HPA targets, PDB selectors, and monitoring dashboards. Inconsistent labels = broken selectors and invisible metrics.

---

## 5. Configuration and Secrets

### Never put secrets in environment variables defined in the Dockerfile or image
```dockerfile
# TERRIBLE — secret baked into the image, visible to anyone with docker pull
ENV DB_PASSWORD=mysecretpassword
```

Use Kubernetes Secrets or an external secrets manager (Vault, AWS Secrets Manager).

### Never use `latest` image tag
```yaml
image: nginx:latest      # bad — non-deterministic, can't roll back
image: nginx:1.25.3      # good — pinned, reproducible, rollback-able
```

### Separate config from code
The app should read config from env vars or files at startup — not have it hardcoded. This lets you deploy the same image to staging and production with different ConfigMaps.

---

## 6. Networking

### Use Network Policies to restrict traffic
By default, all pods can talk to all other pods. In production, lock it down:

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: myapp-netpol
  namespace: production
spec:
  podSelector:
    matchLabels:
      app: myapp
  policyTypes:
  - Ingress
  - Egress
  ingress:
  - from:
    - podSelector:
        matchLabels:
          app: frontend     # only frontend can send traffic to myapp
    ports:
    - port: 8080
  egress:
  - to:
    - podSelector:
        matchLabels:
          app: postgres     # myapp can only talk to postgres
    ports:
    - port: 5432
```

**Why:** If one pod is compromised, without NetworkPolicy the attacker can reach every other pod in the cluster. NetworkPolicy limits blast radius.

---

## 7. Deployment hygiene

### Use Helm for packaging — not raw YAML in production
Raw `kubectl apply` is fine for learning. In production:
- Helm tracks what is deployed (`helm list`)
- Helm lets you upgrade and roll back atomically (`helm upgrade`, `helm rollback`)
- Values files separate config from structure
- Templating handles environment differences

**Real-life:** Everything in srcore uses Helm (`cuj-services/falcon/helm/`). The `helm.tf` in Terraform calls the helm addon which deploys the Helm chart.

### Use `kubectl diff` before applying
```bash
kubectl diff -f deployment.yaml   # shows what will change before you apply
kubectl apply -f deployment.yaml
```

### Annotate deployments with change info
```bash
kubectl annotate deployment myapp \
  kubernetes.io/change-cause="Updated image to 1.2.3 — fixes OOM bug"
# This shows up in: kubectl rollout history deployment/myapp
```

---

## Quick reference: the interview checklist

When asked "how would you make this production-ready?" cover these:

```
Security
  [ ] Non-root user (runAsNonRoot, runAsUser)
  [ ] readOnlyRootFilesystem
  [ ] Drop all capabilities
  [ ] RBAC with dedicated ServiceAccount
  [ ] No automountServiceAccountToken if not needed
  [ ] Secrets from Vault / Secrets Manager, not hardcoded

Reliability
  [ ] 3+ replicas
  [ ] Pod anti-affinity across nodes and zones
  [ ] PodDisruptionBudget
  [ ] Liveness + readiness probes (separate endpoints)
  [ ] startupProbe for slow apps
  [ ] RollingUpdate with maxUnavailable: 0

Resource management
  [ ] Requests and limits on every container
  [ ] LimitRange on every namespace
  [ ] ResourceQuota on every namespace
  [ ] HPA for variable traffic

Observability
  [ ] Structured (JSON) logging
  [ ] /health/live and /health/ready endpoints
  [ ] Consistent labels on all objects
  [ ] Metrics exposed (Prometheus /metrics)

Configuration
  [ ] ConfigMap for non-sensitive config
  [ ] Secret (or Vault) for credentials
  [ ] Pinned image tags — never latest
  [ ] Config separate from code
```

---

## My notes
<!-- Write what you observed and what surprised you -->
