# 01 - Basics

## The core idea

Kubernetes solves one problem: you tell it what you want, it figures out how to
get there and keeps it that way.

You never say "start this container on that machine."
You say "I want 3 copies of this app running."
Kubernetes decides where, starts them, and if one dies it starts another.
That is the entire mental model.

---

## Pod

### What
The smallest deployable unit in Kubernetes. One or more containers that run
together on the same node and share network and storage.

### Why
Containers need to be scheduled, networked, and managed. Pod is the wrapper
that lets Kubernetes do that. You almost never create pods directly — you create
Deployments which create pods for you.

### How to test
```bash
kubectl run testpod --image=nginx
kubectl get pods
kubectl describe pod testpod    # read every section — most useful command in K8s
kubectl delete pod testpod
```

What to observe in describe:
- Node: which node it was scheduled to
- Status: current state
- Containers: image, ports, resource requests/limits
- Conditions: Ready, Initialized, ContainersReady
- Events: what K8s did (scheduled → pulled image → started)

---

## Deployment

### What
Manages a set of identical pods. You tell it how many replicas and what image.
It creates a ReplicaSet which creates the actual pods.

### Why
If you create a bare pod and it crashes, nothing restarts it.
A Deployment watches and reconciles — if a pod dies it creates a new one.
It also handles rolling updates so your app stays available during changes.

### How it connects
```
Deployment creates ReplicaSet which creates Pods
```

### How to test
```bash
kubectl apply -f nginx-deployment.yaml
kubectl get deployments
kubectl get replicasets           # K8s created this automatically
kubectl get pods

# Delete a pod manually — watch Deployment recreate it
kubectl delete pod <pod-name>
kubectl get pods -w               # new pod appears within seconds

# Scale up
kubectl scale deployment nginx --replicas=4
kubectl get pods -w

# Scale down
kubectl scale deployment nginx --replicas=1
kubectl get pods -w
```

---

## ReplicaSet

### What
Ensures exactly N copies of a pod are running at all times.

### Why
You do not manage this directly. Deployment manages it for you.
Each time you update a Deployment it creates a new ReplicaSet and scales down
the old one. Old ReplicaSets are kept for rollback history.

### How to test
```bash
kubectl get replicasets
kubectl describe replicaset <name>
```

---

## Service

### What
A stable network endpoint that routes traffic to a set of pods.

### Why
Pods are temporary. They get new IP addresses every time they restart.
Service has a fixed ClusterIP and a fixed DNS name that always finds the right
pods regardless of how many times they have been recreated.

### How it finds pods
Label selector. The Service has selector: app: nginx.
Any pod with that label becomes an endpoint.
If no pods match, the Service has no endpoints and returns 503.

### Service types

| Type | Reachable from | Use case |
|---|---|---|
| ClusterIP | Inside cluster only | Pod-to-pod communication |
| NodePort | Node IP + static port | Local dev / testing |
| LoadBalancer | Internet via cloud LB | Production on EKS/GKE |

### DNS name format
```
<service-name>.<namespace>.svc.cluster.local

# nginx in default namespace:
nginx.default.svc.cluster.local

# Pods in the same namespace can just use:
nginx
```

### How to test
```bash
kubectl apply -f service.yaml
kubectl get services
kubectl get endpoints nginx         # see pod IPs registered

# Break the selector on purpose
# Edit service.yaml: change selector to app: wronglabel
kubectl apply -f service.yaml
kubectl get endpoints nginx         # now empty
# Fix it back and reapply

# Test DNS from inside the cluster
kubectl run dns-test --image=busybox --rm -it -- \
  nslookup nginx.default.svc.cluster.local
```

---

## Key YAML fields explained

```yaml
spec:
  replicas: 2                    # desired pod count — K8s always tries to match this

  selector:
    matchLabels:
      app: nginx                 # Deployment owns pods with this label

  template:
    metadata:
      labels:
        app: nginx               # label on every pod — MUST match selector above
    spec:
      containers:
      - name: nginx
        image: nginx:1.25
        resources:
          requests:
            memory: "64Mi"       # reserved on node at scheduling time
            cpu: "100m"          # 100 millicores = 0.1 of one CPU core
          limits:
            memory: "128Mi"      # hard cap — exceed this = OOMKilled
            cpu: "200m"          # soft cap — CPU is throttled not killed
```

requests vs limits:
- requests: used by scheduler to find a node with enough room
- limits: enforced at runtime — memory kills the pod, CPU throttles it

---

## Exercises

1. Apply the deployment and watch pods come up
2. Delete one pod manually and watch it get recreated
3. Scale to 4 replicas and back to 1
4. Apply the service and verify endpoints match running pods
5. Break the selector and confirm endpoints go empty
6. Change the image to nginx:1.24 and re-apply — watch the rolling update

---

## My notes
<!-- Write your own observations here after running the examples -->
