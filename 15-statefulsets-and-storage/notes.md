# 15 - StatefulSets and Storage

Stateless apps (Deployments) treat all pods as interchangeable. Stateful apps (databases, queues, distributed systems) need stable identity, stable storage, and ordered startup/shutdown. That is what StatefulSet and PersistentVolumes give you.

---

## StatefulSet vs Deployment

```
DEPLOYMENT                          STATEFULSET
─────────────────────────────────   ─────────────────────────────────
pod-abc12 (random name)             postgres-0 (stable ordinal name)
pod-def34                           postgres-1
pod-ghi56                           postgres-2

Any pod can be killed first.        Pods are created/deleted in order.
All pods share one Service.         Each pod gets its own DNS name.
Shared or no storage.               Each pod gets its own PVC (kept on delete).
```

**When to use StatefulSet:**
- Databases (PostgreSQL, MySQL, Cassandra, MongoDB)
- Distributed stores (ZooKeeper, etcd, Kafka)
- Any app that needs to know "which instance am I?" or needs stable storage

---

## PersistentVolume (PV) and PersistentVolumeClaim (PVC)

```
STORAGE ABSTRACTION LAYERS

  StorageClass  (defines HOW to provision: AWS EBS, GCP PD, NFS...)
       │
       ▼
  PersistentVolume  (actual storage resource: 100Gi EBS volume)
       │
       ▼
  PersistentVolumeClaim  (pod's request for storage: "I need 20Gi")
       │
       ▼
  Pod mounts the PVC as a volume
```

### StorageClass

```yaml
apiVersion: storage.k8s.io/v1
kind: StorageClass
metadata:
  name: fast-ssd
provisioner: ebs.csi.aws.com     # CSI driver that creates EBS volumes
parameters:
  type: gp3
  iopsPerGB: "10"
  encrypted: "true"
reclaimPolicy: Retain            # Retain | Delete
allowVolumeExpansion: true
volumeBindingMode: WaitForFirstConsumer  # don't provision until a pod is scheduled
```

`reclaimPolicy`:
- `Delete` (default): when PVC is deleted, the volume is also deleted. Use for ephemeral scratch data.
- `Retain`: volume survives PVC deletion. Data is safe. Use for databases.

### PersistentVolumeClaim

```yaml
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: postgres-data
spec:
  accessModes:
  - ReadWriteOnce        # one node can mount read/write at a time
  storageClassName: fast-ssd
  resources:
    requests:
      storage: 50Gi
```

Access modes:
| Mode | Abbreviation | Meaning |
|---|---|---|
| ReadWriteOnce | RWO | One node, read/write. Most block storage (EBS). |
| ReadOnlyMany | ROX | Many nodes, read-only. |
| ReadWriteMany | RWX | Many nodes, read/write. Needs NFS or EFS. |
| ReadWriteOncePod | RWOP | One pod only (K8s 1.22+). |

### Static PersistentVolume (manual)

```yaml
apiVersion: v1
kind: PersistentVolume
metadata:
  name: my-pv
spec:
  capacity:
    storage: 100Gi
  accessModes:
  - ReadWriteOnce
  persistentVolumeReclaimPolicy: Retain
  storageClassName: fast-ssd
  awsElasticBlockStore:
    volumeID: vol-0a1b2c3d4e5f
    fsType: ext4
```

Manual PVs are pre-provisioned. A PVC with matching `storageClassName` and capacity binds to it. Most teams use dynamic provisioning (StorageClass) instead.

---

## StatefulSet in depth

```yaml
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: postgres
spec:
  serviceName: postgres-headless    # REQUIRED — must reference a headless service
  replicas: 3
  selector:
    matchLabels:
      app: postgres
  template:
    metadata:
      labels:
        app: postgres
    spec:
      containers:
      - name: postgres
        image: postgres:15
        env:
        - name: POSTGRES_PASSWORD
          valueFrom:
            secretKeyRef:
              name: postgres-secret
              key: password
        ports:
        - containerPort: 5432
        volumeMounts:
        - name: data
          mountPath: /var/lib/postgresql/data
        readinessProbe:
          exec:
            command: ["pg_isready", "-U", "postgres"]
          initialDelaySeconds: 10
          periodSeconds: 5
  volumeClaimTemplates:             # PVC per pod — this is the key difference
  - metadata:
      name: data
    spec:
      accessModes: ["ReadWriteOnce"]
      storageClassName: fast-ssd
      resources:
        requests:
          storage: 50Gi
```

### What happens when you apply this

```
StatefulSet controller creates pods in order:
  postgres-0 created → waits until Running and Ready
  postgres-1 created → waits until Running and Ready
  postgres-2 created → waits until Running and Ready

Each pod gets its own PVC:
  postgres-0 → PVC: data-postgres-0 (50Gi EBS)
  postgres-1 → PVC: data-postgres-1 (50Gi EBS)
  postgres-2 → PVC: data-postgres-2 (50Gi EBS)

PVCs survive pod deletion — data is not lost on restart.
```

### Headless Service (required for StatefulSet DNS)

```yaml
apiVersion: v1
kind: Service
metadata:
  name: postgres-headless
spec:
  clusterIP: None     # headless — no ClusterIP assigned
  selector:
    app: postgres
  ports:
  - port: 5432
```

**DNS names each pod gets:**
```
postgres-0.postgres-headless.default.svc.cluster.local
postgres-1.postgres-headless.default.svc.cluster.local
postgres-2.postgres-headless.default.svc.cluster.local
```

This is how Cassandra nodes find each other, how Kafka brokers connect, how Patroni knows which Postgres is primary.

You usually also create a regular ClusterIP service for app traffic:

```yaml
apiVersion: v1
kind: Service
metadata:
  name: postgres         # apps connect here
spec:
  selector:
    app: postgres
    role: primary        # only route to the primary replica
  ports:
  - port: 5432
```

---

## Update strategies

```yaml
spec:
  updateStrategy:
    type: RollingUpdate
    rollingUpdate:
      partition: 1    # only update pods with ordinal >= 1
                      # postgres-0 is NOT updated (canary / primary protection)
```

`partition` lets you do staged rollouts — update replicas first, keep the primary safe.

```bash
# Update image
kubectl set image statefulset/postgres postgres=postgres:16

# Watch ordered rollout (2, 1, 0 — reverse order)
kubectl rollout status statefulset/postgres

# Rollback
kubectl rollout undo statefulset/postgres
```

---

## DaemonSet

Run exactly one pod per node. Used for infrastructure agents.

```yaml
apiVersion: apps/v1
kind: DaemonSet
metadata:
  name: log-collector
spec:
  selector:
    matchLabels:
      app: log-collector
  template:
    metadata:
      labels:
        app: log-collector
    spec:
      tolerations:
      - key: node-role.kubernetes.io/control-plane    # also run on control plane nodes
        operator: Exists
        effect: NoSchedule
      containers:
      - name: fluentd
        image: fluentd:v1.16
        volumeMounts:
        - name: varlog
          mountPath: /var/log
        - name: varlibdockercontainers
          mountPath: /var/lib/docker/containers
          readOnly: true
      volumes:
      - name: varlog
        hostPath:
          path: /var/log
      - name: varlibdockercontainers
        hostPath:
          path: /var/lib/docker/containers
```

Use for: log collectors (Fluentd, Filebeat), monitoring agents (Datadog, Prometheus node-exporter), CNI plugins, security agents.

---

## Jobs and CronJobs

### Job — run to completion

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: db-migration
spec:
  completions: 1          # total pods that must succeed
  parallelism: 1          # pods running in parallel
  backoffLimit: 3         # retry limit before marking Job failed
  activeDeadlineSeconds: 300  # kill if still running after 5m
  template:
    spec:
      restartPolicy: OnFailure   # Never or OnFailure (not Always)
      containers:
      - name: migration
        image: myapp:v2
        command: ["python", "manage.py", "migrate"]
        env:
        - name: DATABASE_URL
          valueFrom:
            secretKeyRef:
              name: db-secret
              key: url
```

### CronJob — scheduled Job

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: cleanup
spec:
  schedule: "0 2 * * *"        # 2am every day (standard cron syntax)
  concurrencyPolicy: Forbid    # Allow | Forbid | Replace
  successfulJobsHistoryLimit: 3
  failedJobsHistoryLimit: 1
  jobTemplate:
    spec:
      template:
        spec:
          restartPolicy: OnFailure
          containers:
          - name: cleanup
            image: myapp:v2
            command: ["python", "cleanup_old_records.py"]
```

```bash
# Trigger a CronJob manually (one-off run)
kubectl create job --from=cronjob/cleanup manual-run-$(date +%s)

# Check Job pods
kubectl get jobs
kubectl get pods -l job-name=cleanup-<timestamp>
kubectl logs job/cleanup-<timestamp>
```

---

## CSI (Container Storage Interface)

CSI decouples storage drivers from Kubernetes itself. Before CSI, every storage plugin was compiled into Kubernetes. Now storage vendors ship a CSI driver pod.

```
K8s API Server  →  external-provisioner (CSI sidecar)
                        │
                        ▼
                   CSI Driver (e.g. aws-ebs-csi-driver)
                        │
                        ▼
                   AWS EBS API  →  creates volume
```

Common CSI drivers:
| Driver | Storage | Use for |
|---|---|---|
| `ebs.csi.aws.com` | AWS EBS | Block storage (databases) on EKS |
| `efs.csi.aws.com` | AWS EFS | Shared file storage (RWX) on EKS |
| `rbd.csi.ceph.com` | Ceph RBD | On-prem block storage |
| `nfs.csi.k8s.io` | NFS | Shared file storage anywhere |

```bash
# Check installed CSI drivers
kubectl get csidrivers

# Check CSI node info (which nodes have the driver)
kubectl get csinodes

# Volume expansion (requires allowVolumeExpansion: true in StorageClass)
kubectl patch pvc my-pvc -p '{"spec": {"resources": {"requests": {"storage": "100Gi"}}}}'
```

---

## Troubleshooting storage

```bash
# PVC stuck in Pending?
kubectl describe pvc my-pvc
# Look at Events: usually "no matching PV" or provisioner error

# Check if StorageClass exists and provisioner is running
kubectl get storageclass
kubectl get pods -n kube-system | grep csi

# Pod stuck in ContainerCreating with volume mount error?
kubectl describe pod my-pod
# Events will show: "AttachVolume.Attach failed"
# Common cause: EBS volume in wrong AZ vs node

# List all PVs and their claim bindings
kubectl get pv

# Force delete a stuck PVC (removes finalizer — use with care)
kubectl patch pvc my-pvc -p '{"metadata":{"finalizers":null}}'
```

### PVC stuck Pending — decision tree
```
PVC Pending?
│
├── StorageClass missing?  →  kubectl get storageclass
│
├── No matching PV (static provisioning)?  →  create PV with matching spec
│
├── Dynamic provisioner failing?
│   →  kubectl describe pvc  (see provisioner error in events)
│   →  kubectl logs -n kube-system <csi-controller-pod>
│
└── volumeBindingMode: WaitForFirstConsumer?
    →  PVC stays Pending until a pod that uses it is scheduled
    →  This is correct behavior — not a bug
```

---

## Interview questions

**Q: What is the difference between a Deployment and a StatefulSet?**
Deployment treats all pods as identical and interchangeable — any pod can be deleted first, they all share storage or are stateless. StatefulSet gives each pod a stable ordinal name (pod-0, pod-1), a stable DNS name, and its own PVC that survives pod deletion. Use StatefulSet when pods need to know "which one am I" — databases, Kafka, ZooKeeper.

**Q: What happens to a PVC when a StatefulSet pod is deleted?**
Nothing. The PVC and its underlying volume are retained. When the pod is recreated (same ordinal, same name), it reattaches to the same PVC. This is intentional — data survives restarts. You must manually delete PVCs if you want to reclaim storage.

**Q: What is a headless service and why does StatefulSet require one?**
A headless service has `clusterIP: None`. Instead of a single ClusterIP, DNS returns the individual pod IPs directly. StatefulSet requires it so each pod gets its own DNS name: `pod-0.svc.namespace.svc.cluster.local`. This is how distributed systems (Cassandra, Kafka) address specific nodes rather than load-balancing across them.

**Q: What is the difference between ReclaimPolicy Retain and Delete?**
Delete: when the PVC is deleted, the underlying volume (EBS, etc.) is also deleted. Good for ephemeral or easily reproduced data. Retain: the volume survives PVC deletion, in a Released state. An admin must manually reclaim or delete it. Use Retain for databases where accidental data loss is catastrophic.

**Q: How does volume expansion work?**
Set `allowVolumeExpansion: true` in the StorageClass. Then patch the PVC to request more storage. The CSI driver expands the underlying volume. For filesystem resize, the kubelet handles it when the pod restarts (or online for some drivers). You can only expand, never shrink.

---

## My notes
<!-- Write your observations after running the examples -->
