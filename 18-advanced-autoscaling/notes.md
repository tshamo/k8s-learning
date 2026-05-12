# 18 - Advanced Autoscaling

HPA (covered in module 03) scales pods based on CPU/memory. But real production systems need to scale on business metrics, custom metrics, event queues, and scale the cluster itself. That requires VPA, KEDA, and the Cluster Autoscaler.

---

## The three dimensions of scaling

```
HORIZONTAL POD AUTOSCALER (HPA)
  Scales pod count based on metrics (CPU, memory, custom)
  "More pods for more load"

VERTICAL POD AUTOSCALER (VPA)
  Adjusts resource requests/limits per pod
  "Right-size the pods"

CLUSTER AUTOSCALER (CA)
  Adds/removes nodes based on pending pods and utilization
  "More nodes when pods can't be scheduled"

They work together:
  1. Load increases
  2. HPA creates more pods
  3. CA adds nodes because pods are Pending
  4. VPA ensures each pod has right-sized requests
```

---

## HPA — beyond CPU

### CPU (basic, already in module 03)

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: api-hpa
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: api
  minReplicas: 2
  maxReplicas: 20
  metrics:
  - type: Resource
    resource:
      name: cpu
      target:
        type: Utilization
        averageUtilization: 60     # scale when avg CPU > 60% of requests
```

### Custom metrics via Prometheus Adapter

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: api-hpa-custom
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: api
  minReplicas: 2
  maxReplicas: 50
  metrics:
  - type: Resource
    resource:
      name: cpu
      target:
        type: Utilization
        averageUtilization: 60
  - type: Pods                      # metric per pod (averaged)
    pods:
      metric:
        name: http_requests_per_second
      target:
        type: AverageValue
        averageValue: "100"         # scale when avg RPS per pod > 100
  - type: Object                    # metric on a specific K8s object
    object:
      metric:
        name: requests_per_second
      describedObject:
        apiVersion: networking.k8s.io/v1
        kind: Ingress
        name: main-ingress
      target:
        type: Value
        value: "10000"
  behavior:
    scaleUp:
      stabilizationWindowSeconds: 60     # don't scale up more often than 60s
      policies:
      - type: Percent
        value: 100                        # max 100% increase per period
        periodSeconds: 60
    scaleDown:
      stabilizationWindowSeconds: 300    # wait 5 min before scaling down (cooldown)
      policies:
      - type: Pods
        value: 2                          # remove at most 2 pods per 60s
        periodSeconds: 60
```

```bash
# Check HPA status
kubectl get hpa
kubectl describe hpa api-hpa

# Watch HPA in action
kubectl get hpa -w

# See what metrics HPA is seeing
kubectl get hpa api-hpa -o yaml | grep -A 20 currentMetrics
```

---

## VPA — Vertical Pod Autoscaler

VPA watches historical resource usage and recommends (or automatically sets) CPU/memory requests and limits.

### Install VPA

```bash
git clone https://github.com/kubernetes/autoscaler.git
cd autoscaler/vertical-pod-autoscaler
./hack/vpa-up.sh
```

### VPA modes

```yaml
apiVersion: autoscaling.k8s.io/v1
kind: VerticalPodAutoscaler
metadata:
  name: api-vpa
spec:
  targetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: api
  updatePolicy:
    updateMode: "Off"         # Off | Initial | Recreate | Auto
  resourcePolicy:
    containerPolicies:
    - containerName: api
      minAllowed:
        cpu: 100m
        memory: 128Mi
      maxAllowed:
        cpu: 4
        memory: 4Gi
      controlledResources: ["cpu", "memory"]
```

| Mode | Behavior | When to use |
|---|---|---|
| `Off` | Only recommend, never change | Audit — see what VPA suggests |
| `Initial` | Set on pod creation only | Safe first step |
| `Recreate` | Evict pods to apply new requests | When you can tolerate restarts |
| `Auto` | Recreate when safe, in-place when available (K8s 1.27+) | Full automation |

```bash
# Check VPA recommendations (Off mode)
kubectl describe vpa api-vpa
# Look for: Recommendation > Container Recommendations > Target
```

### VPA + HPA conflict

**Do NOT use VPA and HPA on the same metric (CPU or memory).** They fight each other. Safe combinations:

```
VPA on CPU+memory  +  HPA on custom metrics (RPS, queue depth)   ← GOOD
VPA on memory only  +  HPA on CPU                                 ← OK
VPA alone                                                          ← GOOD
HPA on CPU alone                                                   ← GOOD
VPA on CPU  +  HPA on CPU                                         ← BAD (conflict)
```

---

## KEDA — Kubernetes Event Driven Autoscaling

HPA can scale on CPU and custom metrics. KEDA scales on *event sources* — SQS queue depth, Kafka consumer lag, Prometheus queries, Cron schedules, and 60+ other scalers. Crucially, KEDA can scale to zero (HPA minimum is 1).

### Install KEDA

```bash
helm repo add kedacore https://kedacore.github.io/charts
helm install keda kedacore/keda --namespace keda --create-namespace
```

### ScaledObject — scales a Deployment/StatefulSet

```yaml
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: sqs-worker-scaler
  namespace: production
spec:
  scaleTargetRef:
    name: sqs-worker                # the Deployment to scale
  pollingInterval: 15               # check every 15s
  cooldownPeriod: 30                # wait 30s before scaling to zero
  minReplicaCount: 0                # scale to zero when queue is empty
  maxReplicaCount: 50
  triggers:
  - type: aws-sqs-queue
    authenticationRef:
      name: keda-aws-auth
    metadata:
      queueURL: https://sqs.us-east-1.amazonaws.com/123456789/my-queue
      queueLength: "10"             # target: 10 messages per pod
      awsRegion: us-east-1
```

### ScaledJob — creates Jobs (not scales Deployments)

```yaml
apiVersion: keda.sh/v1alpha1
kind: ScaledJob
metadata:
  name: image-processor
spec:
  jobTargetRef:
    template:
      spec:
        containers:
        - name: processor
          image: image-processor:v1
        restartPolicy: OnFailure
  pollingInterval: 10
  maxReplicaCount: 100
  triggers:
  - type: aws-sqs-queue
    metadata:
      queueURL: https://sqs.us-east-1.amazonaws.com/123456789/images
      queueLength: "1"              # 1 job per message
      awsRegion: us-east-1
```

Use ScaledJob when each message needs exactly one job (not a long-running worker).

### Authentication for scalers

```yaml
apiVersion: keda.sh/v1alpha1
kind: TriggerAuthentication
metadata:
  name: keda-aws-auth
  namespace: production
spec:
  podIdentity:
    provider: aws                   # use IRSA — no hardcoded creds
```

### More scalers

```yaml
# Kafka consumer lag
- type: kafka
  metadata:
    bootstrapServers: kafka:9092
    consumerGroup: my-consumer-group
    topic: my-topic
    lagThreshold: "100"             # scale when lag > 100 per partition

# Prometheus query
- type: prometheus
  metadata:
    serverAddress: http://prometheus:9090
    metricName: http_requests_per_second
    threshold: "100"
    query: sum(rate(http_requests_total{app="api"}[1m]))

# Cron — scale up during business hours
- type: cron
  metadata:
    timezone: America/Los_Angeles
    start: "0 8 * * 1-5"          # 8am Mon-Fri
    end: "0 20 * * 1-5"           # 8pm Mon-Fri
    desiredReplicas: "10"
```

---

## Cluster Autoscaler

The Cluster Autoscaler (CA) adds nodes when pods can't be scheduled (Pending) and removes underutilized nodes.

### How it works

```
1. Pod is Pending (no node has enough resources)
2. CA checks: would this pod fit if a new node were added?
3. CA selects a node group, calls cloud API to add a node
4. New node joins cluster, kubelet starts, pod is scheduled

SCALE DOWN:
1. CA checks nodes with utilization < threshold (default 50%)
2. Simulates: can all pods on this node fit on other nodes?
3. If yes, cordons node, evicts pods, terminates node
```

### EKS with managed node groups

```bash
# Install CA on EKS
helm repo add autoscaler https://kubernetes.github.io/autoscaler
helm install cluster-autoscaler autoscaler/cluster-autoscaler \
  --namespace kube-system \
  --set autoDiscovery.clusterName=my-cluster \
  --set awsRegion=us-east-1 \
  --set rbac.serviceAccount.annotations."eks\.amazonaws\.com/role-arn"=arn:aws:iam::123456789:role/ClusterAutoscalerRole
```

Node groups must be tagged for auto-discovery:
```
k8s.io/cluster-autoscaler/enabled = true
k8s.io/cluster-autoscaler/my-cluster = owned
```

### Key CA configuration

```yaml
# CA Deployment env vars / flags
--scale-down-utilization-threshold=0.5    # scale down when node < 50% utilized
--scale-down-delay-after-add=10m          # don't scale down right after scale up
--scale-down-unneeded-time=10m            # node must be unneeded for 10m before removal
--max-graceful-termination-sec=600        # wait 10m for pods to evict
--expander=least-waste                    # prefer node group that wastes least
```

### Expanders — which node group to scale up

| Expander | Strategy |
|---|---|
| `random` | Random node group (default) |
| `least-waste` | Node group that wastes least CPU/memory |
| `most-pods` | Maximize pods scheduled |
| `price` | Cheapest node group (cloud provider pricing) |
| `priority` | Use labeled node group priority order |

### Preventing scale-down

```yaml
# Pod annotation — prevent eviction during CA scale-down
metadata:
  annotations:
    cluster-autoscaler.kubernetes.io/safe-to-evict: "false"

# PodDisruptionBudget — limits simultaneous evictions
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: api-pdb
spec:
  minAvailable: 2    # CA won't evict if it would drop below 2 available
  selector:
    matchLabels:
      app: api
```

---

## Putting it all together — production autoscaling stack

```
WORKLOAD: API service that processes HTTP requests

Stack:
  HPA: scale on p99 latency (Prometheus metric) — min 3, max 50 pods
  VPA: Off mode — recommendations only, human reviews weekly
  CA: least-waste expander, scale down after 15m, min 3 nodes per AZ

Queue Worker:
  KEDA: scale on SQS queue depth — min 0, max 100
  CA: adds nodes automatically as workers scale up
```

```bash
# Debug autoscaling decisions

# Why is HPA not scaling?
kubectl describe hpa api-hpa
# Look at: Conditions, Current metrics vs target

# Why is a pod Pending (CA should add node)?
kubectl describe pod <pending-pod>
# Events: "0/5 nodes available: 5 Insufficient cpu"

# CA logs
kubectl logs -n kube-system deployment/cluster-autoscaler | grep -E "scale|node"

# KEDA operator logs
kubectl logs -n keda deployment/keda-operator -f

# VPA recommendations
kubectl get vpa api-vpa -o jsonpath='{.status.recommendation}'
```

---

## Interview questions

**Q: What is the difference between HPA and VPA?**
HPA changes the number of pod replicas based on metrics. VPA changes the resource requests/limits of existing pods. They address different problems: HPA handles load spikes by running more pods; VPA handles misconfigured resource requests by right-sizing them. They shouldn't both target CPU on the same deployment — that's a conflict. The safe pattern is VPA on memory + HPA on a custom metric.

**Q: What is KEDA and why use it over HPA?**
KEDA scales workloads based on external event sources — SQS queue depth, Kafka consumer lag, Prometheus metrics, cron schedules, and 60+ others. HPA can only use CPU, memory, or custom metrics you expose via the metrics API. KEDA also supports scale-to-zero (HPA's minimum is 1). Use KEDA for queue workers, batch jobs, event-driven services.

**Q: How does the Cluster Autoscaler decide to scale down?**
CA continuously checks each node. If a node's utilization is below the threshold (default 50%) AND all pods on that node would fit on other nodes (simulated), CA marks it for removal. It must remain "unneeded" for the configured time (default 10 minutes) before CA acts. It respects PodDisruptionBudgets and the `safe-to-evict: false` annotation.

**Q: What is the stabilization window in HPA and why does it matter?**
The stabilization window prevents thrashing — scaling up and down rapidly as metrics fluctuate. For scale-up, a short window (60s) is common so you respond quickly to load. For scale-down, a longer window (300s+) avoids terminating pods during brief metric drops. Without it, HPA might scale down during a momentary traffic lull and then immediately scale back up.

**Q: How do you prevent the Cluster Autoscaler from removing a node your workload depends on?**
Set the annotation `cluster-autoscaler.kubernetes.io/safe-to-evict: "false"` on pods that should never be evicted (e.g., pods that hold locks or do long jobs). Also create PodDisruptionBudgets — CA respects them and won't evict pods if doing so would violate the budget.

---

## My notes
<!-- Write your observations after running the examples -->
