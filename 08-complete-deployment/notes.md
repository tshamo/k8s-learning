# 08 - Complete Production Deployment

## What a real deployment looks like

A production deployment is not just a Deployment YAML. It is a set of objects that work together:

```
ConfigMap  +  Secret
     │              │
     └──────┬───────┘
            │
        Deployment  (pods with probes, resources, security, anti-affinity)
            │
        Service  (internal DNS + load balancing)
            │
        Ingress  (external HTTPS entry point)
            │
        HPA  (auto-scale based on CPU/memory)
            │
        PDB  (guarantee minimum availability during disruptions)
```

---

## Best practices — the ones interviewers ask about

### 1. Always set resource requests AND limits
```yaml
resources:
  requests:
    memory: "256Mi"   # what the scheduler uses to find a node
    cpu: "250m"       # 250 millicores = 0.25 CPU cores
  limits:
    memory: "512Mi"   # pod is OOMKilled if it exceeds this
    cpu: "500m"       # pod is throttled (not killed) if it exceeds this
```
- **No requests** = scheduler places pods blindly → nodes get overloaded
- **No limits** = one noisy pod can starve all others on the node
- **Memory limit = OOMKill**, **CPU limit = throttle** (not killed)

### 2. Always set liveness AND readiness probes
```yaml
# Readiness: "is this pod ready to receive traffic?"
# Remove from Service endpoints if failing. Does NOT restart the pod.
readinessProbe:
  httpGet:
    path: /health/ready
    port: 8080
  initialDelaySeconds: 10   # wait before first check
  periodSeconds: 5

# Liveness: "is this pod still alive?"
# Restart the pod if failing.
livenessProbe:
  httpGet:
    path: /health/live
    port: 8080
  initialDelaySeconds: 30   # give app time to start before killing it
  periodSeconds: 10
  failureThreshold: 3       # fail 3 times before restart
```
- **Different endpoints** for liveness vs readiness — readiness can be more strict
- **initialDelaySeconds** must be > app startup time or you get false restarts

### 3. Run as non-root
```yaml
securityContext:
  runAsNonRoot: true
  runAsUser: 1000
  readOnlyRootFilesystem: true    # prevents writing to container filesystem
  allowPrivilegeEscalation: false
```
Interviewers will ask: "what security hardening would you add?" This is the answer.

### 4. Pod anti-affinity — spread replicas across nodes
```yaml
affinity:
  podAntiAffinity:
    preferredDuringSchedulingIgnoredDuringExecution:
    - weight: 100
      podAffinityTerm:
        labelSelector:
          matchLabels:
            app: myapp
        topologyKey: kubernetes.io/hostname
```
Without this, all 3 replicas could land on the same node. If that node dies, all 3 go down.

### 5. PodDisruptionBudget — protect during rolling updates and node drains
```yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: myapp-pdb
spec:
  minAvailable: 2       # at least 2 pods must be running at all times
  selector:
    matchLabels:
      app: myapp
```
Without a PDB, `kubectl drain node` during maintenance could kill all pods simultaneously.

### 6. Use specific image tags, never `latest`
```yaml
image: nginx:1.25.3   # good — deterministic
image: nginx:latest   # bad — different machines may pull different versions
```

### 7. ConfigMap for config, Secret for credentials — never hardcode in the image

### 8. Set terminationGracePeriodSeconds
```yaml
spec:
  terminationGracePeriodSeconds: 60   # give app 60s to finish in-flight requests
```
Default is 30s. If your app needs more time to drain connections, increase this.

---

## Apply and explore

```bash
kubectl apply -f .

# Check everything came up
kubectl get all -n default

# Check the pod has the right config injected
kubectl exec -it <pod> -- env | grep APP_
kubectl exec -it <pod> -- cat /etc/config/app.properties

# Simulate a rolling update
kubectl set image deployment/complete-app app=nginx:1.26

# Watch the rollout
kubectl rollout status deployment/complete-app

# Rollback if something goes wrong
kubectl rollout undo deployment/complete-app

# Check rollout history
kubectl rollout history deployment/complete-app

# Test HPA (you need metrics-server installed)
kubectl get hpa
kubectl top pods

# Test PDB protection
kubectl get pdb
kubectl drain <node> --ignore-daemonsets --delete-emptydir-data
# PDB will block the drain if it would violate minAvailable
```

---

## Interview questions this section prepares you for

**Q: What is the difference between liveness and readiness probes?**
Readiness controls traffic (removes from Service). Liveness controls restarts. A pod can be running but not ready. A pod can also fail liveness and get restarted.

**Q: What happens when a pod exceeds its memory limit?**
The Linux OOM killer terminates the container. Kubernetes then restarts it (CrashLoopBackOff if persistent).

**Q: How do you ensure your app survives a node failure with zero downtime?**
3+ replicas + pod anti-affinity (spread across nodes) + PDB (prevent all replicas being disrupted at once) + readiness probes (so traffic only goes to ready pods).

**Q: How would you do a zero-downtime deployment?**
Rolling update strategy with maxUnavailable=0 and maxSurge=1, combined with readiness probes. The new pod must pass readiness before the old one is terminated.

**Q: What is the difference between a ConfigMap and a Secret?**
ConfigMap for non-sensitive config. Secret for credentials — stored base64-encoded in etcd (not encrypted unless you enable encryption at rest). Both can be injected as env vars or volume mounts. Volume mounts auto-update; env vars require pod restart.

---

## My notes
<!-- Write what you observed -->
