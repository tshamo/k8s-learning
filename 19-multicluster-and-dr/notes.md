# 19 - Multi-Cluster and Disaster Recovery

A single cluster is a single point of failure. Production expert-level Kubernetes means knowing how to run across multiple clusters, how to back up and restore, and how to handle a cluster-level outage.

---

## Why multiple clusters

```
SINGLE CLUSTER PROBLEMS           MULTI-CLUSTER SOLUTIONS
─────────────────────────────     ─────────────────────────────
Blast radius: bad deploy          Isolate: dev/staging/prod clusters
  affects all tenants
AZ or region outage               Active-active across regions
Noisy neighbors                   Separate clusters per tenant/team
K8s upgrade = cluster risk        Blue/green cluster upgrades
Single cloud dependency           Multi-cloud portability
```

**Common patterns:**
```
1. Environment isolation   dev → staging → prod (separate clusters)
2. Regional HA             us-east-1 + eu-west-1 (active-active)
3. Multi-tenancy           one cluster per large customer
4. DR (active-passive)     primary cluster + warm standby
```

---

## etcd backup and restore

etcd is the only place cluster state lives. If etcd is lost without a backup, the cluster state is gone (running workloads survive, but all K8s objects are lost).

### Taking an etcd snapshot

```bash
# On a control plane node (or via pod exec)
ETCDCTL_API=3 etcdctl snapshot save /backup/etcd-$(date +%Y%m%d-%H%M%S).db \
  --endpoints=https://127.0.0.1:2379 \
  --cacert=/etc/kubernetes/pki/etcd/ca.crt \
  --cert=/etc/kubernetes/pki/etcd/server.crt \
  --key=/etc/kubernetes/pki/etcd/server.key

# Verify the snapshot
ETCDCTL_API=3 etcdctl snapshot status /backup/etcd-20240101-120000.db --write-out=table
```

### Restoring from snapshot

```bash
# Stop kube-apiserver first (move its static pod manifest)
mv /etc/kubernetes/manifests/kube-apiserver.yaml /tmp/

# Restore
ETCDCTL_API=3 etcdctl snapshot restore /backup/etcd-20240101-120000.db \
  --data-dir=/var/lib/etcd-restored \
  --initial-cluster="master=https://192.168.1.10:2380" \
  --initial-cluster-token=etcd-cluster-1 \
  --initial-advertise-peer-urls=https://192.168.1.10:2380

# Update etcd to use the restored data directory
# Edit /etc/kubernetes/manifests/etcd.yaml: change --data-dir

# Restore kube-apiserver
mv /tmp/kube-apiserver.yaml /etc/kubernetes/manifests/

# Verify
kubectl get nodes
kubectl get pods -A
```

### Automated backup (CronJob)

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: etcd-backup
  namespace: kube-system
spec:
  schedule: "0 * * * *"      # hourly
  jobTemplate:
    spec:
      template:
        spec:
          hostNetwork: true
          tolerations:
          - key: node-role.kubernetes.io/control-plane
            operator: Exists
            effect: NoSchedule
          nodeSelector:
            node-role.kubernetes.io/control-plane: ""
          containers:
          - name: etcd-backup
            image: bitnami/etcd:3.5
            command:
            - /bin/sh
            - -c
            - |
              ETCDCTL_API=3 etcdctl snapshot save /backup/etcd-$(date +%Y%m%d-%H%M%S).db \
                --endpoints=https://127.0.0.1:2379 \
                --cacert=/etc/kubernetes/pki/etcd/ca.crt \
                --cert=/etc/kubernetes/pki/etcd/server.crt \
                --key=/etc/kubernetes/pki/etcd/server.key
              # Upload to S3
              aws s3 cp /backup/etcd-*.db s3://my-cluster-backups/etcd/
              # Keep only last 24 backups locally
              ls -t /backup/etcd-*.db | tail -n +25 | xargs rm -f
            volumeMounts:
            - name: etcd-certs
              mountPath: /etc/kubernetes/pki/etcd
            - name: backup
              mountPath: /backup
          volumes:
          - name: etcd-certs
            hostPath:
              path: /etc/kubernetes/pki/etcd
          - name: backup
            hostPath:
              path: /var/backups/etcd
          restartPolicy: OnFailure
```

---

## Application-level backup with Velero

Velero backs up K8s objects + PVC data (via volume snapshots or Restic/Kopia).

```bash
# Install Velero with AWS S3 backend
velero install \
  --provider aws \
  --plugins velero/velero-plugin-for-aws:v1.8.0 \
  --bucket my-velero-backups \
  --backup-location-config region=us-east-1 \
  --snapshot-location-config region=us-east-1 \
  --secret-file ./credentials-velero

# Create a backup
velero backup create daily-backup --include-namespaces production

# Schedule automated backups
velero schedule create daily \
  --schedule="0 2 * * *" \
  --include-namespaces production \
  --ttl 720h                    # keep for 30 days

# Restore to a different namespace
velero restore create --from-backup daily-backup \
  --namespace-mappings production:production-restored

# Check backup status
velero backup describe daily-backup
velero backup logs daily-backup
```

---

## Multi-cluster traffic management

### DNS-based failover (Route53)

```
                     Route53 Health Check
                           │
               ┌───────────┴───────────┐
               │                       │
        us-east-1 cluster       eu-west-1 cluster
        api.example.com         api.example.com
        weight: 100             weight: 0 (failover)
        health check: /health   health check: /health

If us-east-1 health check fails:
  Route53 automatically routes 100% to eu-west-1
```

```bash
# Route53 health check + failover (via Terraform/AWS CLI)
aws route53 create-health-check \
  --caller-reference $(date +%s) \
  --health-check-config '{
    "IPAddress": "1.2.3.4",
    "Port": 443,
    "Type": "HTTPS",
    "ResourcePath": "/health",
    "FailureThreshold": 3
  }'
```

### Global Load Balancer patterns

```
Active-Active (highest availability):
  Traffic splits across regions.
  Both clusters serve production traffic simultaneously.
  Requires data sync between regions (Cassandra, CockroachDB, etc.)
  RTO: seconds, RPO: near-zero

Active-Passive (simpler):
  Primary handles all traffic.
  Standby is warm (running) but not serving traffic.
  Failover: update DNS or flip LB target.
  RTO: minutes, RPO: depends on replication lag
```

---

## Kubernetes cluster upgrades (zero-downtime)

### Strategy 1: In-place rolling upgrade

```bash
# EKS managed node group upgrade
aws eks update-nodegroup-version \
  --cluster-name my-cluster \
  --nodegroup-name workers \
  --kubernetes-version 1.29

# What happens:
# 1. New node with 1.29 is launched
# 2. Old node is cordoned (no new pods scheduled)
# 3. Pods are evicted (respects PDB)
# 4. Old node is terminated
# Repeat for each node
```

### Strategy 2: Blue/green cluster upgrade

```
CURRENT:  blue-cluster  (K8s 1.27)  ← live traffic
NEW:      green-cluster (K8s 1.29)  ← testing

Steps:
1. Provision green-cluster (new version)
2. Deploy all workloads to green (via GitOps)
3. Run smoke tests against green
4. Shift traffic: Route53/LB points to green
5. Monitor for 30 min
6. Decommission blue-cluster (or keep as rollback)

Rollback: shift traffic back to blue (1 DNS change)
RTO for rollback: seconds
```

```bash
# Drain a node before maintenance
kubectl drain node-1 --ignore-daemonsets --delete-emptydir-data

# Cordon (prevent new pods, don't evict existing)
kubectl cordon node-1

# Uncordon after maintenance
kubectl uncordon node-1
```

---

## Multi-cluster tools

### Cluster API (CAPI)

Kubernetes-native cluster lifecycle management. Define clusters as Kubernetes objects.

```yaml
apiVersion: cluster.x-k8s.io/v1beta1
kind: Cluster
metadata:
  name: production-us-east
spec:
  clusterNetwork:
    pods:
      cidrBlocks: ["192.168.0.0/16"]
  infrastructureRef:
    apiVersion: infrastructure.cluster.x-k8s.io/v1beta2
    kind: AWSCluster
    name: production-us-east
  controlPlaneRef:
    apiVersion: controlplane.cluster.x-k8s.io/v1beta1
    kind: KubeadmControlPlane
    name: production-us-east
```

### Liqo (workload offloading between clusters)

Liqo lets pods from one cluster run on nodes in another — as if they're local nodes. Useful for burst capacity across clusters.

### Submariner (cross-cluster networking)

Creates VPN tunnels so pods in cluster-A can reach pods in cluster-B by pod IP or service DNS.

### KubeFed / Cluster Federation (deprecated, use ArgoCD instead)

Use ArgoCD ApplicationSet to deploy the same workloads to multiple clusters:

```yaml
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: my-app
spec:
  generators:
  - clusters: {}              # applies to all clusters registered in ArgoCD
  template:
    metadata:
      name: 'my-app-{{name}}'
    spec:
      project: default
      source:
        repoURL: https://github.com/my-org/my-app
        targetRevision: main
        path: k8s/
      destination:
        server: '{{server}}'  # each cluster's API server URL
        namespace: production
```

---

## RTO and RPO

```
RPO (Recovery Point Objective) = how much data can you lose?
  Measured in time: "we can lose at most 1 hour of data"
  Driven by: backup frequency, replication lag

RTO (Recovery Time Objective) = how fast must you recover?
  Measured in time: "we must be back online within 15 minutes"
  Driven by: failover automation, pre-warmed standby

                  RPO          RTO
─────────────────────────────────────────
etcd backup only  Hours        Hours
Velero + S3       30 min       30-60 min
Active-passive    Minutes      5-15 min
Active-active     Near-zero    Seconds
```

---

## DR runbook template

```
INCIDENT: cluster-level outage

1. DETECT (0-5 min)
   - PagerDuty fires on: API server unreachable
   - Check: kubectl get nodes, kubectl cluster-info
   - Confirm: this is cluster-level, not app-level

2. DECIDE (5-10 min)
   - Can cluster be recovered? (etcd corruption, network partition, etc.)
   - If yes: attempt recovery (etcd restore)
   - If no: activate DR cluster

3. FAILOVER (10-20 min)
   - Activate DR cluster (pre-provisioned or spin up from Terraform)
   - Deploy latest workload manifests (from GitOps repo)
   - Restore PVC data from Velero backup or DB replica
   - Update DNS / LB to point to DR cluster

4. VERIFY (20-30 min)
   - Smoke test all critical paths
   - Check data integrity
   - Monitor error rates / latency

5. COMMUNICATE
   - Update status page
   - Notify stakeholders of estimated recovery time

6. POST-INCIDENT
   - RCA within 48h
   - Fix root cause
   - Update runbook
```

---

## Interview questions

**Q: How do you back up a Kubernetes cluster?**
Two things need backing up separately: etcd (cluster state — all K8s objects) and application data (PVCs). etcd is backed up with `etcdctl snapshot save` — schedule this as a CronJob on control plane nodes and ship snapshots to S3. Application data is backed up with Velero, which can snapshot PVCs using cloud volume snapshots or a file-level tool like Kopia. Test restores regularly.

**Q: What is the difference between RTO and RPO?**
RPO is how much data you can lose — it determines backup frequency and replication lag tolerance. RTO is how fast you must recover — it determines whether you need a warm standby or can tolerate cold restore. Active-active multi-cluster achieves near-zero RPO and second-level RTO. Hourly etcd backups with a cold restore gives RPO of 1 hour and RTO of 30-60 minutes.

**Q: How do you do a zero-downtime Kubernetes version upgrade?**
Two options. Rolling upgrade: add new nodes with the new K8s version, cordon and drain old nodes one at a time — PodDisruptionBudgets ensure at least N replicas stay up during eviction. Blue/green cluster upgrade: provision a new cluster with the new version, deploy all workloads via GitOps, test, then shift DNS/LB traffic to the new cluster. Blue/green is slower but gives instant rollback by flipping DNS back.

**Q: How do you manage deploying to multiple clusters?**
The standard approach is ArgoCD ApplicationSet — you register all clusters with ArgoCD and define an ApplicationSet that deploys to all of them (or a filtered subset). This keeps all clusters in sync with the Git repo. For cluster lifecycle (creating/upgrading/deleting clusters themselves), Cluster API manages that as Kubernetes objects.

**Q: What happens if etcd loses quorum?**
etcd requires a majority of members (quorum) to accept writes. With 3 nodes, 2 must be up. If quorum is lost, etcd becomes read-only — the API server can still serve reads but no changes can be made (no pod scheduling, no deploys). Running workloads continue. To recover: restore the failed etcd member or restore from a snapshot.

---

## My notes
<!-- Write your observations after running the examples -->
