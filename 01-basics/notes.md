# 01 - Basics

## Core concepts

### Deployment
Manages a set of identical pods. You tell it how many replicas you want and what
container to run. It creates a ReplicaSet which creates the actual pods.

Key things to understand:
- The `selector.matchLabels` must match `template.metadata.labels` — this is how
  the Deployment knows which pods it owns
- `replicas` is the desired state — K8s will always try to match this number
- `resources.requests` is what gets reserved on a node for scheduling
- `resources.limits` is the hard cap — exceed memory and the pod is killed

### ReplicaSet
You will rarely create these directly. The Deployment creates and manages them.
Each rollout creates a new ReplicaSet. Old ones are kept for rollback history.

### Pod
The smallest deployable unit. Usually one container per pod unless containers
are tightly coupled (e.g., app + sidecar proxy).

## Commands to practice

```bash
# Apply the deployment
kubectl apply -f nginx-deployment.yaml

# Watch pods come up
kubectl get pods -w

# See deployment status
kubectl get deployment nginx

# Scale up
kubectl scale deployment nginx --replicas=4

# Scale down
kubectl scale deployment nginx --replicas=1

# Apply the service
kubectl apply -f service.yaml

# Confirm pods are registered as endpoints
kubectl get endpoints nginx

# Delete everything
kubectl delete -f nginx-deployment.yaml
kubectl delete -f service.yaml
```

## Exercises

1. Apply the deployment and watch the pods come up
2. Scale to 4 replicas and back to 1
3. Apply the service and verify endpoints match running pods
4. Change the image to `nginx:1.24` and re-apply — watch the rolling update

## My notes
<!-- Write your own observations here after running the examples -->
