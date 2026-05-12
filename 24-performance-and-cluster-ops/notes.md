# 24 - Performance and Cluster Operations

Expert-level Kubernetes means you can operate and tune the cluster itself — not just deploy workloads. This module covers etcd tuning, API server performance, node sizing, cluster upgrades, and large-scale operations.

---

## etcd performance

etcd is the bottleneck for the entire cluster. API server performance depends on etcd write latency.

### Key metrics

```bash
# etcd leader and cluster health
ETCDCTL_API=3 etcdctl --endpoints=https://127.0.0.1:2379 \
  --cacert=/etc/kubernetes/pki/etcd/ca.crt \
  --cert=/etc/kubernetes/pki/etcd/server.crt \
  --key=/etc/kubernetes/pki/etcd/server.key \
  endpoint status --write-out=table

# etcd Prometheus metrics (key ones)
etcd_disk_wal_fsync_duration_seconds_bucket     # WAL write latency
etcd_disk_backend_commit_duration_seconds_bucket # DB commit latency
etcd_server_leader_changes_seen_total           # leader elections (should be rare)
etcd_mvcc_db_total_size_in_bytes                # DB size

# Alert thresholds:
# p99 fsync latency > 10ms → disk too slow, use SSD
# DB size > 8GB → needs defragmentation
# Leader changes > 3/hour → network or resource contention
```

### Defragmentation

```bash
# etcd accumulates deleted space as "free pages" — defrag reclaims it
# Run during low-traffic window. Blocks etcd briefly.

# On EACH member separately (never all at once):
ETCDCTL_API=3 etcdctl defrag \
  --endpoints=https://etcd-member-1:2379 \
  --cacert=... --cert=... --key=...

# Check DB size before/after
ETCDCTL_API=3 etcdctl endpoint status --write-out=table
```

### etcd storage requirements

```
etcd needs:
  - Fast disk: p99 fsync < 10ms (use NVMe SSD, not HDD or network disk)
  - Dedicated disk: no other workloads sharing the disk
  - Low-latency network between members: < 5ms RTT
  - CPU: 2-4 cores is enough for most clusters
  - RAM: 8GB minimum, 16GB for large clusters (1000+ nodes)
```

### etcd compaction

etcd keeps all historical revisions. Without compaction, it grows unboundedly.

```bash
# Auto-compaction is configured on the API server:
# --etcd-compaction-interval=5m  (compact revisions older than 5m)

# Manual compaction:
ETCDCTL_API=3 etcdctl compact $(etcdctl endpoint status --write-out=json | \
  jq '.[0].Status.header.revision')
```

---

## API server performance

### Watch cache

The API server maintains an in-memory watch cache for all objects. Controllers and kubelets watch from this cache — they don't hit etcd directly for reads.

```
kubectl get pods  →  API server  →  watch cache (memory)
                                      ↑
                              (only writes go to etcd)

Key insight: increasing --watch-cache-sizes reduces etcd read load.
```

```
# Flags to tune (kube-apiserver):
--watch-cache-sizes=pods#1000,nodes#100    # per-resource cache sizes
--max-requests-inflight=400                # max concurrent read requests
--max-mutating-requests-inflight=200       # max concurrent write requests
```

### API server profiling

```bash
# Enable profiling (usually enabled by default)
kubectl proxy &
curl http://localhost:8001/debug/pprof/

# Top API calls by count
kubectl get --raw /metrics | grep apiserver_request_total | sort -t= -k3 -rn | head -20
```

---

## Node sizing and bin packing

### Resource math

```
NODE: 16 vCPU, 64GB RAM

K8s overhead (kube-reserved):
  - kubelet, container runtime, system processes
  - Reserve: 1 vCPU, 4GB RAM

Available for pods: 15 vCPU, 60GB RAM

With 10 pods per node (average 1 vCPU / 4GB requests):
  CPU used: 10 vCPU  (67% utilization)
  RAM used: 40GB     (67% utilization)

Rule of thumb: target 60-70% CPU utilization
(headroom for bursting, HPA ramp-up, node failure redistribution)
```

### kube-reserved and system-reserved

```yaml
# kubelet configuration (kubelet-config.yaml)
kind: KubeletConfiguration
kubeReserved:
  cpu: "500m"
  memory: "1Gi"
  ephemeral-storage: "1Gi"
systemReserved:
  cpu: "500m"
  memory: "2Gi"
evictionHard:
  memory.available: "200Mi"
  nodefs.available: "5%"
  imagefs.available: "5%"
evictionSoft:
  memory.available: "500Mi"
  nodefs.available: "10%"
evictionSoftGracePeriod:
  memory.available: "1m30s"
  nodefs.available: "1m30s"
```

If you don't set these, kubelet competes with system processes for memory and you get unexpected node OOM.

---

## Taints, tolerations, and affinity

### Taints — repel pods from nodes

```bash
# Taint a node (add)
kubectl taint nodes node-1 gpu=true:NoSchedule
kubectl taint nodes node-1 maintenance=true:NoExecute    # evicts existing pods too

# Remove a taint
kubectl taint nodes node-1 gpu=true:NoSchedule-
```

```yaml
# Toleration in pod spec — allow it onto tainted nodes
tolerations:
- key: "gpu"
  operator: "Equal"
  value: "true"
  effect: "NoSchedule"

# Tolerate any taint with this key (regardless of value)
tolerations:
- key: "gpu"
  operator: "Exists"
  effect: "NoSchedule"
```

Effects:
| Effect | Behavior |
|---|---|
| NoSchedule | New pods without toleration won't be scheduled here |
| PreferNoSchedule | Prefer not to schedule (soft) |
| NoExecute | Evict existing pods without toleration + prevent new |

### Node affinity — attract pods to nodes

```yaml
spec:
  affinity:
    nodeAffinity:
      requiredDuringSchedulingIgnoredDuringExecution:   # hard requirement
        nodeSelectorTerms:
        - matchExpressions:
          - key: topology.kubernetes.io/zone
            operator: In
            values: ["us-east-1a", "us-east-1b"]
      preferredDuringSchedulingIgnoredDuringExecution:  # soft preference
      - weight: 100
        preference:
          matchExpressions:
          - key: node-type
            operator: In
            values: ["high-memory"]
```

### Pod anti-affinity — spread pods across nodes/zones

```yaml
spec:
  affinity:
    podAntiAffinity:
      requiredDuringSchedulingIgnoredDuringExecution:
      - labelSelector:
          matchLabels:
            app: api           # don't schedule next to another api pod
        topologyKey: kubernetes.io/hostname   # one per node
      preferredDuringSchedulingIgnoredDuringExecution:
      - weight: 100
        podAffinityTerm:
          labelSelector:
            matchLabels:
              app: api
          topologyKey: topology.kubernetes.io/zone  # prefer different zones
```

### Topology Spread Constraints (modern, preferred)

```yaml
spec:
  topologySpreadConstraints:
  - maxSkew: 1                              # max difference in pod count across zones
    topologyKey: topology.kubernetes.io/zone
    whenUnsatisfiable: DoNotSchedule        # or ScheduleAnyway
    labelSelector:
      matchLabels:
        app: api
  - maxSkew: 1
    topologyKey: kubernetes.io/hostname
    whenUnsatisfiable: ScheduleAnyway
    labelSelector:
      matchLabels:
        app: api
```

---

## Large cluster considerations

### Numbers that change behavior at scale

```
~500 nodes:
  - Default API server settings start to feel pressure
  - Increase --watch-cache-sizes for frequently watched resources

~1000 nodes:
  - etcd leader elections become costly: use dedicated fast SSD
  - API server: use multiple replicas behind LB
  - Consider dedicated etcd nodes

~5000 nodes:
  - CoreDNS needs scaling: 1 replica per ~20 nodes
  - NetworkPolicy at scale: use Cilium (eBPF) over iptables
  - kube-proxy iptables: switch to IPVS or Cilium
  - Events: consider --event-ttl reduction to shrink etcd

~10000 nodes:
  - This is Google Borg territory. Most teams never reach this.
  - Use multi-cluster instead.
```

### Namespace limits

```bash
# Too many namespaces slow down list operations
# If you have 1000+ namespaces, query always by namespace — never cluster-wide
kubectl get pods -n team-a           # fast
kubectl get pods -A                  # slow at scale — avoid in automation
```

---

## Cluster upgrade checklist

```
Pre-upgrade:
  ☐ Check release notes for breaking changes
  ☐ Check your workloads for deprecated API versions
      kubectl convert (or use pluto: https://github.com/FairwindsOps/pluto)
  ☐ Take etcd backup
  ☐ Verify Velero backup is current
  ☐ Check PodDisruptionBudgets are in place
  ☐ Notify on-call team of maintenance window
  ☐ Only upgrade one minor version at a time (1.27 → 1.28, not 1.27 → 1.29)

Control plane upgrade:
  ☐ Upgrade control plane nodes first (etcd, API server, controller-manager)
  ☐ Verify control plane is healthy: kubectl get nodes, kubectl get componentstatuses
  ☐ Verify all pods in kube-system are running

Worker node upgrade:
  ☐ Cordon node: kubectl cordon <node>
  ☐ Drain node: kubectl drain <node> --ignore-daemonsets --delete-emptydir-data
  ☐ Upgrade node (via cloud provider managed node group or kubeadm)
  ☐ Uncordon: kubectl uncordon <node>
  ☐ Verify: kubectl get nodes, kubectl get pods -A
  ☐ Repeat for each node

Post-upgrade:
  ☐ Run smoke tests
  ☐ Check monitoring dashboards for anomalies
  ☐ Update any cluster-version-locked tools (kubectl, Helm, Flux)
```

```bash
# Check for deprecated API usage before upgrade
kubectl api-resources --verbs=list --namespaced -o name | \
  xargs -I {} kubectl get {} --all-namespaces --ignore-not-found -o json | \
  jq '.items[] | select(.apiVersion | test("^(extensions|networking.k8s.io)/v1beta1")) | 
  "\(.kind)/\(.metadata.name)"'

# Or use pluto
pluto detect-all-in-cluster --target-versions k8s=v1.29
```

---

## Node pressure eviction

When a node runs low on memory or disk, kubelet evicts pods. Understanding the order prevents surprises.

```
Eviction order (kubelet evicts in this order):
  1. Pods exceeding their memory limit (already OOMKilled)
  2. BestEffort pods (no requests/limits) — evicted first
  3. Burstable pods (requests < limits) — exceeding requests
  4. Guaranteed pods (requests == limits) — evicted last

Soft eviction: node is approaching threshold — pods get grace period
Hard eviction: threshold breached — immediate eviction, no grace period
```

```yaml
# Avoid being the first evicted: set requests == limits (Guaranteed QoS)
resources:
  requests:
    cpu: 500m
    memory: 512Mi
  limits:
    cpu: 500m       # same as requests = Guaranteed
    memory: 512Mi
```

---

## Troubleshooting at scale

```bash
# Find all pods not running (across all namespaces)
kubectl get pods -A --field-selector='status.phase!=Running,status.phase!=Succeeded'

# Find pods with high restart counts
kubectl get pods -A | awk 'NR>1 && $5 > 5 {print}'

# Find nodes under memory pressure
kubectl get nodes -o custom-columns='NAME:.metadata.name,CONDITIONS:.status.conditions[*].type,STATUS:.status.conditions[*].status'

# Find pods requesting more than node can provide
kubectl describe node <node> | grep -A 5 "Allocated resources"

# Top resource consumers
kubectl top pods -A --sort-by=cpu | head -20
kubectl top pods -A --sort-by=memory | head -20
kubectl top nodes

# Events — what happened in the last hour
kubectl get events -A --sort-by='.lastTimestamp' | grep -v "Normal" | tail -50

# Force delete a stuck namespace
kubectl get namespace stuck-ns -o json | \
  jq '.spec.finalizers = []' | \
  kubectl replace --raw "/api/v1/namespaces/stuck-ns/finalize" -f -
```

---

## Interview questions

**Q: What makes etcd slow and how do you fix it?**
etcd's bottleneck is disk fsync latency — it must fsync to disk on every write. If p99 fsync exceeds 10ms, you'll see API server slowness and missed heartbeats. Fix: use NVMe SSD (not HDD, not network-attached storage). Also: dedicate a disk to etcd, prevent other workloads from I/O-competing, and run defragmentation when DB size grows. Monitor `etcd_disk_wal_fsync_duration_seconds`.

**Q: What is the difference between taints/tolerations and node affinity?**
Taints+tolerations are a push mechanism — the node repels pods unless the pod explicitly tolerates the taint. Used for: "this node is for GPU workloads only," "this node is in maintenance." Node affinity is a pull mechanism — the pod says "I want to run on nodes with these labels." Topology spread constraints are the modern way to spread pods evenly across zones/nodes.

**Q: How do you safely upgrade Kubernetes worker nodes?**
One at a time: cordon the node (no new pods scheduled), drain it (evict existing pods — kubelet waits for them to reschedule on other nodes, respecting PDBs), upgrade the node OS/kubelet/container runtime, uncordon. Verify the node is Ready before moving to the next one. PodDisruptionBudgets ensure your apps maintain minimum replicas during the drain.

**Q: What is QoS class in Kubernetes and why does it matter for eviction?**
Kubernetes assigns QoS classes based on resource configuration. Guaranteed: requests == limits for all containers — evicted last. Burstable: some requests/limits set but not equal — middle priority. BestEffort: no requests or limits at all — evicted first. In a memory pressure situation, kubelet evicts BestEffort pods first. Production workloads should be Guaranteed or at minimum Burstable with sensible requests.

**Q: How do you handle a namespace stuck in Terminating state?**
A namespace stuck terminating has finalizers that no controller is removing. Usually caused by a CRD or resource with a finalizer whose controller is gone. Fix: get the namespace as JSON, set `spec.finalizers` to `[]`, and send it to the finalize subresource API. This bypasses the normal finalizer mechanism. Only do this when you're sure the underlying resource is actually gone.

---

## My notes
<!-- Write your observations after running the examples -->
