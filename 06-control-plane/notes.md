# 06 - Control Plane and Worker Nodes

## The big picture

```
                        CONTROL PLANE
  ┌─────────────────────────────────────────────────────┐
  │                                                     │
  │  kube-apiserver  ──┐                                │
  │                    ├──  etcd  (source of truth)     │
  │  kube-scheduler  ──┤                                │
  │                    │                                │
  │  controller-mgr  ──┘                                │
  │                                                     │
  │  cloud-controller-manager  (if cloud provider)      │
  └─────────────────────────────────────────────────────┘
              │  watches / updates etcd via API
              ▼
        WORKER NODES
  ┌─────────────────────┐    ┌─────────────────────┐
  │  kubelet            │    │  kubelet            │
  │  kube-proxy         │    │  kube-proxy         │
  │  container runtime  │    │  container runtime  │
  │  (containerd)       │    │  (containerd)       │
  └─────────────────────┘    └─────────────────────┘
```

---

## Control Plane components

### kube-apiserver
- The **front door** of the cluster. Every kubectl command, every internal component — they all talk to the API server.
- Validates and persists objects to etcd.
- Exposes a REST API. When you run `kubectl apply -f`, kubectl serializes the YAML to JSON and does an HTTP POST/PUT to the apiserver.
- Stateless — you can run multiple replicas. All state lives in etcd.

```bash
# You are always talking to this:
kubectl get pods
# same as:
curl -k https://<apiserver>:6443/api/v1/namespaces/default/pods
```

### etcd
- **Distributed key-value store**. The only place cluster state is persisted.
- All objects (pods, deployments, configmaps, secrets...) are stored here as serialized protobuf.
- If etcd goes down, the cluster can't make any changes (existing workloads keep running though).
- In production: always run etcd with 3 or 5 nodes (odd number for quorum).

```
Key insight: etcd is the ground truth.
The API server is just a validated interface to etcd.
```

### kube-scheduler
- Watches for **Unscheduled pods** (pods with no `nodeName` set).
- Picks a node using: resource requests, node selectors, affinity/anti-affinity, taints/tolerations.
- Does NOT place the pod. It just writes the chosen `nodeName` back to etcd via the apiserver.
- The kubelet on that node then picks it up and starts the container.

```
Scheduler does not run containers.
It just makes a decision and writes it.
```

### kube-controller-manager
- Runs a set of **control loops** (controllers). Each controller watches the current state and drives it toward the desired state.
- Examples:
  - **ReplicaSet controller**: "desired=3 replicas, current=2 → create one pod"
  - **Deployment controller**: manages rolling updates
  - **Node controller**: marks nodes NotReady when they stop sending heartbeats
  - **Job controller**: creates pods for Jobs, tracks completion
- All controllers work the same way: watch etcd (via apiserver), compare actual vs desired, take action.

```
Controllers are reconciliation loops.
They never "set and forget" — they continuously reconcile.
```

### cloud-controller-manager
- Talks to the cloud provider (AWS, GCP, Azure) on behalf of the cluster.
- Handles: node lifecycle (when a cloud VM disappears), LoadBalancer Services (creating an AWS ELB), PersistentVolume provisioning.
- This is why `kubectl expose --type=LoadBalancer` results in an AWS ELB being created.

---

## Worker Node components

### kubelet
- Runs on every worker node.
- Watches the apiserver for pods assigned to its node.
- When a pod is scheduled to its node: pulls the image, creates the container via the container runtime, mounts volumes, sets up networking.
- Runs liveness and readiness probes and reports results back to the apiserver.
- Reports node status (CPU/memory usage, conditions) back to the apiserver.

```
kubelet = the node agent.
It is the only component that actually runs containers.
```

### kube-proxy
- Runs on every node.
- Maintains **iptables / ipvs rules** that implement Service networking.
- When you create a Service with a ClusterIP, kube-proxy writes rules so that traffic to that IP gets forwarded to the right pod IPs.
- Does NOT proxy traffic itself (despite the name) — it programs the kernel networking.

### Container runtime
- The actual software that runs containers: **containerd** (most common), CRI-O, Docker (deprecated).
- kubelet talks to it via the **CRI (Container Runtime Interface)**.
- Pulls images, creates/starts/stops containers, manages namespaces and cgroups.

---

## What happens when you run `kubectl apply -f deployment.yaml`

```
1. kubectl  →  POST /apis/apps/v1/deployments  →  kube-apiserver
2. apiserver validates the object, writes it to etcd
3. Deployment controller (in controller-manager) sees the new Deployment
4. Deployment controller creates a ReplicaSet object → apiserver → etcd
5. ReplicaSet controller sees the ReplicaSet, creates Pod objects → apiserver → etcd
   (Pods have no nodeName yet — Unscheduled)
6. Scheduler sees Unscheduled pods, picks nodes, writes nodeName → apiserver → etcd
7. kubelet on each selected node sees pods assigned to it
8. kubelet pulls image, creates container via containerd
9. kubelet reports pod status back → apiserver → etcd
10. kube-proxy sees the Service, updates iptables rules
```

Every step is a watch + write. Nothing talks to anything except via the apiserver.

---

## What happens when a node dies

```
1. Node stops sending heartbeats to apiserver
2. Node controller (in controller-manager) marks node NotReady after ~40s
3. After ~5min, Node controller evicts pods from the dead node
   (sets pod status to Unknown, then deletes them)
4. ReplicaSet controller sees replicas < desired
5. Creates new pods → scheduler places them on healthy nodes
6. kubelet on healthy nodes starts the replacement pods
```

This is why you want multiple replicas — the gap between node death and pod replacement is minutes, not seconds.

---

## Troubleshooting using this knowledge

| Symptom | Where to look | Why |
|---|---|---|
| Pod stuck in Pending | Scheduler | `kubectl describe pod` → Events: scheduler reason |
| Pod never starts after Pending | kubelet | `kubectl describe node` → check conditions |
| Service not routing traffic | kube-proxy | `kubectl get endpoints` → are pods listed? |
| API calls failing | kube-apiserver | `kubectl cluster-info`, check apiserver logs |
| Nodes NotReady | Node controller + kubelet | `kubectl describe node` → check conditions |

```bash
# Useful control plane debug commands
kubectl cluster-info
kubectl get componentstatuses         # deprecated but still works on some clusters
kubectl get nodes -o wide             # see all nodes and their status
kubectl describe node <node-name>     # full node state: conditions, capacity, pods
kubectl top nodes                     # CPU/memory usage per node (needs metrics-server)
kubectl top pods                      # CPU/memory usage per pod
kubectl get events --sort-by='.lastTimestamp' -A   # cluster-wide events
```

---

## Key concepts to remember for interviews

1. **etcd is the only persistent store** — everything else is stateless or cached.
2. **All communication goes through the apiserver** — no component talks to another directly.
3. **Controllers are reconciliation loops** — they watch and fix, continuously.
4. **The scheduler only decides** — the kubelet acts.
5. **kube-proxy writes iptables rules** — it does not proxy traffic at runtime.

---

## My notes
<!-- Write what you observed -->
