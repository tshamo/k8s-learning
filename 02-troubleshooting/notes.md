# 02 - Troubleshooting

## The debug flow — memorize this

```
1. kubectl get pods                      # what state are they in?
2. kubectl describe pod <name>           # events + scheduling + config
3. kubectl logs <name>                   # what is the app saying?
4. kubectl logs <name> --previous        # what did it say before the crash?
5. kubectl exec -it <name> -- sh        # get inside the running container
```

Always start at step 1 and go deeper. Do not jump straight to logs.

## Common failure states

### CrashLoopBackOff
The container keeps starting and crashing. Kubernetes backs off restarts
exponentially (10s, 20s, 40s...) to avoid hammering a broken app.

How to diagnose:
```bash
kubectl logs <pod> --previous    # what happened before the last crash?
kubectl describe pod <pod>       # check Exit Code in Last State section
```

Common causes:
- App crashes on startup (missing config, bad env var, wrong command)
- Process exits with non-zero code
- Readiness probe failing and killing the pod

### ImagePullBackOff / ErrImagePull
Kubernetes cannot pull the container image.

How to diagnose:
```bash
kubectl describe pod <pod>    # look at Events — will show the exact error
```

Common causes:
- Wrong image name or tag
- Tag does not exist in the registry
- No credentials for a private registry (missing imagePullSecret)
- Network issue reaching the registry

### Pending
Pod is not being scheduled to any node.

How to diagnose:
```bash
kubectl describe pod <pod>    # look at Events — "0/N nodes available"
kubectl describe nodes        # check allocatable vs requested resources
```

Common causes:
- Not enough CPU or memory on any node
- Node selector or affinity rules not matching any node
- Taint on all nodes with no matching toleration on the pod

### OOMKilled
Pod exceeded its memory limit and was killed by the kernel.

How to diagnose:
```bash
kubectl describe pod <pod>    # Last State section will show OOMKilled
```

Common causes:
- Memory limit set too low
- App has a memory leak
- Unexpected traffic spike

### Running but not ready
Pod is running but not serving traffic. Readiness probe is failing.

How to diagnose:
```bash
kubectl describe pod <pod>    # check Readiness probe section
kubectl logs <pod>            # check if app started correctly
```

Common causes:
- App taking longer to start than initialDelaySeconds
- Wrong probe path or port
- App is unhealthy (database not reachable, config error)

## Commands to practice

```bash
# Apply each broken example and diagnose it

# CrashLoop
kubectl apply -f crashloop-example.yaml
kubectl get pods -w
kubectl describe pod crashloop-example
kubectl logs crashloop-example --previous

# ImagePull
kubectl apply -f imagepull-example.yaml
kubectl get pods
kubectl describe pod imagepull-example

# OOM
kubectl apply -f oom-example.yaml
kubectl get pods -w
kubectl describe pod oom-example

# Clean up
kubectl delete pod crashloop-example imagepull-example oom-example
```

## My notes
<!-- Write what you observed after running each example -->
