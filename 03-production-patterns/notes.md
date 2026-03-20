# 03 - Production Patterns

## Rolling updates

The default update strategy. Kubernetes replaces pods incrementally so the app
stays available during the update.

```bash
# Start the deployment
kubectl apply -f rolling-update.yaml

# Trigger an update by changing the image
kubectl set image deployment/myapp myapp=nginx:1.25

# Watch the rollout
kubectl rollout status deployment/myapp

# See rollout history
kubectl rollout history deployment/myapp

# Rollback to previous version
kubectl rollout undo deployment/myapp

# Rollback to a specific revision
kubectl rollout undo deployment/myapp --to-revision=1
```

Key settings:
- `maxSurge: 1` — can have 1 extra pod above desired count during update
- `maxUnavailable: 1` — at most 1 pod can be unavailable at any time

For zero-downtime: set `maxUnavailable: 0` and `maxSurge: 1`

## HPA — Horizontal Pod Autoscaler

Automatically scales the number of pods based on metrics.

```bash
# Apply the HPA
kubectl apply -f hpa.yaml

# Check current state
kubectl get hpa myapp-hpa

# Watch it scale (need metrics-server installed)
kubectl get hpa myapp-hpa -w
```

Requirements: metrics-server must be running in the cluster.
In kind: `kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml`

## PDB — Pod Disruption Budget

Tells Kubernetes "never bring my app below X pods" during voluntary disruptions
(node drains, upgrades, maintenance).

Does NOT protect against node failures (involuntary). Only voluntary disruptions.

```bash
kubectl apply -f pdb.yaml
kubectl get pdb myapp-pdb
```

## Probes — the three types

| Probe | What happens on failure | Use for |
|---|---|---|
| Liveness | Pod is restarted | Deadlock, unrecoverable failure |
| Readiness | Pod removed from service, not restarted | Not ready yet, dependency down |
| Startup | Liveness/readiness disabled until passes | Slow-starting apps |

Common mistake: setting `initialDelaySeconds` too low on liveness probe.
If the app takes 30s to start and liveness starts checking at 10s, it will
restart the pod before it ever gets a chance to start.

Rule of thumb:
- Set `initialDelaySeconds` generously for liveness
- Use startup probe for apps with variable start time

## Commands to practice

```bash
# Rolling update exercise
kubectl apply -f rolling-update.yaml
kubectl set image deployment/myapp myapp=nginx:1.25
kubectl rollout status deployment/myapp
kubectl rollout history deployment/myapp
kubectl rollout undo deployment/myapp

# Probes exercise
kubectl apply -f probes-example.yaml
kubectl describe pod <name>    # look at the probe config
kubectl get endpoints          # pods only appear here when readiness passes

# Clean up
kubectl delete -f rolling-update.yaml
kubectl delete -f hpa.yaml
kubectl delete -f pdb.yaml
kubectl delete -f probes.yaml
```

## My notes
<!-- Write your own observations here after running the examples -->
