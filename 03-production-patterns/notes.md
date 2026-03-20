# 03 - Production Patterns

## Rolling Update

### What
The default Deployment update strategy. Replaces pods incrementally so the app
stays available during the update.

### Why
If you replaced all pods at once your app would have downtime while new pods
start up. Rolling update keeps old pods serving traffic while new ones come up.

### How it works
```
Start: 4 pods running nginx:1.24

Trigger update to nginx:1.25:
  1. Start 1 new pod (nginx:1.25)
  2. Wait for it to pass readiness probe
  3. Kill 1 old pod (nginx:1.24)
  4. Repeat until all pods are replaced

End: 4 pods running nginx:1.25
```

Key settings in rolling-update.yaml:
- maxSurge: 1 — allow 1 extra pod above desired during update
- maxUnavailable: 1 — allow 1 pod to be unavailable at a time
- For zero-downtime: maxUnavailable: 0 and maxSurge: 1

### How to test
```bash
kubectl apply -f rolling-update.yaml

# Trigger update
kubectl set image deployment/myapp myapp=nginx:1.25
kubectl rollout status deployment/myapp     # watch progress
kubectl rollout history deployment/myapp    # see version history

# Rollback to previous version
kubectl rollout undo deployment/myapp

# Rollback to specific revision
kubectl rollout undo deployment/myapp --to-revision=1
```

---

## Liveness vs Readiness Probes

### What
Health checks that Kubernetes runs against your containers to decide what to do
when something goes wrong.

### Why
Kubernetes cannot just check "is the process running" because a running process
can be completely broken: deadlocked, out of connections, in an infinite loop.
Probes let you define what "healthy" actually means for your app.

### The critical difference

| Probe | Failure action | Use for |
|---|---|---|
| Liveness | RESTART the pod | Deadlock, unrecoverable failure |
| Readiness | REMOVE from Service (no restart) | Not ready yet, dependency down |
| Startup | Disables liveness/readiness until passes | Slow-starting apps |

Liveness failure = Kubernetes restarts the pod (kills and recreates it)
Readiness failure = Kubernetes stops sending traffic but does NOT restart

This matters a lot: if your database goes down temporarily, you want readiness
to fail (stop traffic) not liveness (restart pods pointlessly).

### Common mistake
Setting initialDelaySeconds too low on liveness.

If your app takes 30s to start and liveness starts checking at 10s,
Kubernetes will restart the pod before it ever gets a chance to start.

Rule: set initialDelaySeconds generously for liveness.
Use startupProbe for apps with variable or long startup times.

### How to test
```bash
kubectl apply -f probes.yaml
kubectl get pods
kubectl describe pod <name>     # look at Liveness and Readiness sections
kubectl get endpoints           # pods only appear here when readiness passes

# Watch readiness in action
kubectl scale deployment probes-example --replicas=0
kubectl scale deployment probes-example --replicas=2
kubectl get pods -w             # watch: Running but not Ready, then Ready
```

---

## HPA — Horizontal Pod Autoscaler

### What
Automatically adds or removes pods based on CPU or memory usage.

### Why
Traffic is not constant. You do not want to run 20 pods at 3am when you need
2. HPA scales up during peak and scales down during quiet periods automatically.

### How it works
```
metrics-server samples pod CPU every 15 seconds
HPA compares: actual CPU usage vs target CPU percentage
If actual > target → add pods (up to maxReplicas)
If actual < target → remove pods (down to minReplicas)
```

### How to test
```bash
kubectl apply -f rolling-update.yaml   # need a deployment first
kubectl apply -f hpa.yaml
kubectl get hpa                        # shows current CPU% and replica count
kubectl describe hpa myapp-hpa         # full details including scaling events

# metrics-server required for HPA to work in kind:
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
```

---

## PDB — Pod Disruption Budget

### What
A rule that says: never take more than X pods of this app offline at the same time.

### Why
During node maintenance or cluster upgrades, Kubernetes drains nodes by moving
pods off them. Without a PDB it might drain a node that holds all your pods
causing a total outage.

PDB prevents that by telling Kubernetes: "you can drain nodes but you must
always keep at least N pods of this app running."

Important: PDB only protects against voluntary disruptions (drains, upgrades).
It does NOT protect against a node crashing (involuntary).

### How to test
```bash
kubectl apply -f rolling-update.yaml
kubectl apply -f pdb.yaml
kubectl get pdb
kubectl describe pdb myapp-pdb         # shows how many pods are currently protected
```

---

## How the patterns work together in production

A well-configured production Deployment uses all of these together:

```yaml
Deployment:
  replicas: 4
  strategy: RollingUpdate (maxUnavailable: 0, maxSurge: 1)
  containers:
    resources:
      requests: set         ← scheduler can plan properly
      limits: set           ← no runaway memory usage
    livenessProbe: set      ← dead pods get restarted
    readinessProbe: set     ← traffic only goes to healthy pods

HPA:
  min: 2, max: 10, cpu: 60%  ← scales with traffic

PDB:
  minAvailable: 2            ← maintenance cannot wipe everything
```

---

## My notes
<!-- Write your own observations here after running the examples -->
