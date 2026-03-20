# 02 - Troubleshooting

## The debug flow — memorize this

```
1. kubectl get pods                      # what state are they in?
2. kubectl describe pod <name>           # why are they in that state?
3. kubectl logs <name>                   # what is the app saying?
4. kubectl logs <name> --previous        # what did it say before crashing?
5. kubectl exec -it <name> -- sh        # get inside and investigate
```

Always start at step 1 and go deeper. Do not jump straight to logs.
describe gives you the Kubernetes view. logs gives you the app view.

---

## CrashLoopBackOff

### What
The container keeps starting and crashing. Kubernetes backs off restarts
exponentially (10s, 20s, 40s...) to avoid hammering a broken app.
The "backoff" in the name refers to this increasing delay.

### Why it happens
- App crashes on startup: missing config, bad env var, wrong startup command
- Process exits with a non-zero exit code
- App works but immediately exits (not a long-running process)

### How to diagnose
```bash
kubectl logs <pod> --previous    # what happened before the last crash?
kubectl describe pod <pod>       # check Exit Code in Last State section
```

### How to test
```bash
kubectl apply -f crashloop-example.yaml
kubectl get pods -w
kubectl describe pod crashloop-example   # look at Restart Count and Last State
kubectl logs crashloop-example --previous
kubectl delete pod crashloop-example
```

---

## ImagePullBackOff / ErrImagePull

### What
Kubernetes cannot pull the container image from the registry.
ErrImagePull is the first failure. ImagePullBackOff means it has retried and
backed off — same root cause, different timing.

### Why it happens
- Wrong image name or tag
- Tag does not exist in the registry
- No credentials for a private registry (missing imagePullSecret)
- Network cannot reach the registry

### How to diagnose
```bash
kubectl describe pod <pod>    # Events section shows the exact pull error
```

### How to test
```bash
kubectl apply -f imagepull-example.yaml
kubectl get pods              # shows ErrImagePull then ImagePullBackOff
kubectl describe pod imagepull-example   # read the Events section
kubectl delete pod imagepull-example
```

---

## OOMKilled

### What
Pod exceeded its memory limit and was killed by the Linux kernel OOM killer.
The pod is then restarted, often leading to CrashLoopBackOff if the memory
pressure is consistent.

### Why it happens
- Memory limit set too low for what the app actually needs
- App has a memory leak
- Unexpected traffic spike causing higher memory usage

### How to diagnose
```bash
kubectl describe pod <pod>
# Look for: Last State: Terminated   Reason: OOMKilled
```

### How to test
```bash
kubectl apply -f oom-example.yaml
kubectl get pods -w                     # watch it get killed and restart
kubectl describe pod oom-example        # confirm OOMKilled in Last State
kubectl delete pod oom-example
```

---

## Pending

### What
Pod exists in Kubernetes but has not been scheduled to any node yet.
It is stuck waiting.

### Why it happens
- Not enough CPU or memory available on any node
- Node selector or affinity rules that no node satisfies
- Taint on all nodes with no matching toleration on the pod
- PersistentVolumeClaim not yet bound (for stateful apps)

### How to diagnose
```bash
kubectl describe pod <pod>    # Events: "0/N nodes available: insufficient cpu"
kubectl describe nodes        # check allocatable vs currently requested resources
```

### How to test
```bash
# Create a pod requesting more CPU than the node has
kubectl run too-big --image=nginx \
  --overrides='{"spec":{"containers":[{"name":"too-big","image":"nginx","resources":{"requests":{"cpu":"99"}}}]}}'
kubectl get pods                     # shows Pending
kubectl describe pod too-big         # Events explain why
kubectl delete pod too-big
```

---

## Running but not Ready

### What
Pod is running (process is alive) but is NOT receiving traffic from the Service.
The readiness probe is failing.

### Why it happens
- App is still starting up — not ready yet
- Readiness probe path or port is wrong
- App is healthy but a downstream dependency (database, external API) is down

### How to diagnose
```bash
kubectl describe pod <pod>    # check Readiness probe status
kubectl logs <pod>            # check app output for errors
kubectl get endpoints         # pod will be missing from endpoints list
```

---

## Quick reference: all states

| State | Meaning | First command |
|---|---|---|
| Pending | Not scheduled yet | kubectl describe pod — check Events |
| ContainerCreating | Scheduled, pulling image | kubectl describe pod — check Events |
| Running | Container is up | kubectl logs |
| CrashLoopBackOff | Crashing repeatedly | kubectl logs --previous |
| OOMKilled | Killed by memory limit | kubectl describe pod — check Last State |
| ImagePullBackOff | Cannot pull image | kubectl describe pod — check Events |
| Terminating | Being deleted | Usually resolves — if stuck, check finalizers |

---

## My notes
<!-- Write what you observed after running each example -->
