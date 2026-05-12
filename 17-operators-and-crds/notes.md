# 17 - Operators and Custom Resource Definitions (CRDs)

Kubernetes is a platform for building platforms. CRDs let you define your own resource types. Operators are controllers that manage those custom resources. Together they let you encode operational knowledge into software — "Day 2 operations as code."

---

## The pattern

```
WITHOUT OPERATOR:
  Human operator knows: "to upgrade Postgres, drain connections,
  take a backup, upgrade standby first, promote, upgrade primary."

WITH OPERATOR:
  You create: kind: PostgresCluster, spec: { version: "16" }
  Operator controller knows all those steps.
  Reconciliation loop handles it automatically.

SAME control loop as built-in controllers.
The Postgres operator is just another controller watching etcd.
```

---

## CRD — Custom Resource Definition

A CRD registers a new resource type with the API server.

```yaml
apiVersion: apiextensions.k8s.io/v1
kind: CustomResourceDefinition
metadata:
  name: postgresclusters.db.example.com   # must be: <plural>.<group>
spec:
  group: db.example.com
  scope: Namespaced         # or Cluster
  names:
    plural: postgresclusters
    singular: postgrescluster
    kind: PostgresCluster
    shortNames: ["pgc"]     # kubectl get pgc
  versions:
  - name: v1
    served: true
    storage: true           # the version stored in etcd
    schema:
      openAPIV3Schema:      # validation — K8s enforces this on create/update
        type: object
        properties:
          spec:
            type: object
            required: ["version", "replicas"]
            properties:
              version:
                type: string
                pattern: "^[0-9]+\\.[0-9]+$"
              replicas:
                type: integer
                minimum: 1
                maximum: 10
              storage:
                type: string
                default: "10Gi"
          status:
            type: object
            properties:
              phase:
                type: string
              readyReplicas:
                type: integer
    subresources:
      status: {}            # enables kubectl get pgc -o jsonpath='{.status}'
      scale:                # enables kubectl scale
        specReplicasPath: .spec.replicas
        statusReplicasPath: .status.readyReplicas
    additionalPrinterColumns:
    - name: Version
      type: string
      jsonPath: .spec.version
    - name: Replicas
      type: integer
      jsonPath: .spec.replicas
    - name: Phase
      type: string
      jsonPath: .status.phase
    - name: Age
      type: date
      jsonPath: .metadata.creationTimestamp
```

After applying the CRD, Kubernetes now accepts:

```yaml
apiVersion: db.example.com/v1
kind: PostgresCluster
metadata:
  name: my-db
  namespace: production
spec:
  version: "15"
  replicas: 3
  storage: "50Gi"
```

```bash
# Verify CRD is registered
kubectl get crd postgresclusters.db.example.com
kubectl get postgresclusters -A   # or: kubectl get pgc -A

# Get the custom resource
kubectl get pgc my-db -n production -o yaml

# See status
kubectl get pgc my-db -o jsonpath='{.status}'
```

---

## The reconciliation loop

An operator watches for changes to its custom resource and reconciles actual state toward desired state. This is identical to how built-in controllers work.

```
         ┌────────────────────────────────────────────┐
         │                OPERATOR POD                │
         │                                            │
         │  Informer (watches K8s API via long-poll)  │
         │       │                                    │
         │       ▼                                    │
         │  Work Queue (rate-limited, retries)        │
         │       │                                    │
         │       ▼                                    │
         │  Reconcile(name, namespace)                │
         │    1. Get current state of CR              │
         │    2. Get current state of owned objects   │
         │       (Pods, Services, PVCs, etc.)         │
         │    3. Compare actual vs desired            │
         │    4. Create / Update / Delete as needed   │
         │    5. Update CR .status                    │
         │    6. Return: Done | Requeue after N sec   │
         └────────────────────────────────────────────┘
```

Key property: **reconcilers must be idempotent**. They will be called multiple times for the same object. The result of running reconcile once or ten times must be the same.

---

## Building an operator with controller-runtime (Go)

The standard library for building operators is `controller-runtime` (used by kubebuilder and operator-sdk).

### Project scaffold

```bash
# Install kubebuilder
curl -L -o kubebuilder https://go.kubebuilder.io/dl/latest/$(go env GOOS)/$(go env GOARCH)
chmod +x kubebuilder && mv kubebuilder /usr/local/bin/

# Scaffold a new operator
mkdir postgres-operator && cd postgres-operator
kubebuilder init --domain example.com --repo github.com/me/postgres-operator

# Create a new API (generates CRD scaffold + controller)
kubebuilder create api --group db --version v1 --kind PostgresCluster
```

### Reconciler

```go
// controllers/postgrescluster_controller.go

package controllers

import (
    "context"
    dbv1 "github.com/me/postgres-operator/api/v1"
    appsv1 "k8s.io/api/apps/v1"
    corev1 "k8s.io/api/core/v1"
    "k8s.io/apimachinery/pkg/api/errors"
    metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
    ctrl "sigs.k8s.io/controller-runtime"
    "sigs.k8s.io/controller-runtime/pkg/client"
)

type PostgresClusterReconciler struct {
    client.Client
}

func (r *PostgresClusterReconciler) Reconcile(ctx context.Context, req ctrl.Request) (ctrl.Result, error) {
    // 1. Get the custom resource
    pg := &dbv1.PostgresCluster{}
    if err := r.Get(ctx, req.NamespacedName, pg); err != nil {
        if errors.IsNotFound(err) {
            return ctrl.Result{}, nil  // deleted — nothing to do
        }
        return ctrl.Result{}, err
    }

    // 2. Check if the StatefulSet already exists
    sts := &appsv1.StatefulSet{}
    err := r.Get(ctx, req.NamespacedName, sts)

    if errors.IsNotFound(err) {
        // 3. Create StatefulSet
        sts = r.buildStatefulSet(pg)
        if err := r.Create(ctx, sts); err != nil {
            return ctrl.Result{}, err
        }
    } else if err != nil {
        return ctrl.Result{}, err
    } else {
        // 4. Update if spec changed
        desired := r.buildStatefulSet(pg)
        sts.Spec = desired.Spec
        if err := r.Update(ctx, sts); err != nil {
            return ctrl.Result{}, err
        }
    }

    // 5. Update status
    pg.Status.ReadyReplicas = sts.Status.ReadyReplicas
    pg.Status.Phase = "Running"
    if err := r.Status().Update(ctx, pg); err != nil {
        return ctrl.Result{}, err
    }

    return ctrl.Result{}, nil
}

func (r *PostgresClusterReconciler) buildStatefulSet(pg *dbv1.PostgresCluster) *appsv1.StatefulSet {
    replicas := int32(pg.Spec.Replicas)
    return &appsv1.StatefulSet{
        ObjectMeta: metav1.ObjectMeta{
            Name:      pg.Name,
            Namespace: pg.Namespace,
            OwnerReferences: []metav1.OwnerReference{  // garbage collect when CR is deleted
                *metav1.NewControllerRef(pg, dbv1.GroupVersion.WithKind("PostgresCluster")),
            },
        },
        Spec: appsv1.StatefulSetSpec{
            Replicas: &replicas,
            // ... rest of StatefulSet spec
        },
    }
}

func (r *PostgresClusterReconciler) SetupWithManager(mgr ctrl.Manager) error {
    return ctrl.NewControllerManagedBy(mgr).
        For(&dbv1.PostgresCluster{}).    // watch PostgresCluster objects
        Owns(&appsv1.StatefulSet{}).     // requeue when owned StatefulSet changes
        Complete(r)
}
```

### Owner references — automatic garbage collection

When you set `OwnerReferences` on a StatefulSet pointing to the PostgresCluster, Kubernetes automatically deletes the StatefulSet when the PostgresCluster is deleted. This is how all built-in controllers work too — ReplicaSets are owned by Deployments, Pods are owned by ReplicaSets.

---

## Finalizers — preventing deletion until cleanup is done

```go
const myFinalizer = "db.example.com/cleanup"

func (r *PostgresClusterReconciler) Reconcile(ctx context.Context, req ctrl.Request) (ctrl.Result, error) {
    pg := &dbv1.PostgresCluster{}
    r.Get(ctx, req.NamespacedName, pg)

    if pg.DeletionTimestamp.IsZero() {
        // Add finalizer on first reconcile
        if !containsString(pg.Finalizers, myFinalizer) {
            pg.Finalizers = append(pg.Finalizers, myFinalizer)
            r.Update(ctx, pg)
        }
    } else {
        // Object is being deleted — run cleanup
        if containsString(pg.Finalizers, myFinalizer) {
            r.takeBackup(ctx, pg)      // do cleanup work
            pg.Finalizers = removeString(pg.Finalizers, myFinalizer)
            r.Update(ctx, pg)          // remove finalizer → K8s proceeds with deletion
        }
    }
    // normal reconcile...
}
```

Without a finalizer, `kubectl delete` immediately removes the object from etcd. With a finalizer, K8s sets `DeletionTimestamp` but doesn't delete until all finalizers are removed. This gives the operator time to take a backup, drain connections, etc.

---

## Operator SDK alternative (Python / Kopf)

You don't have to write operators in Go. Kopf is a Python framework.

```python
# operator.py
import kopf
import kubernetes

@kopf.on.create('db.example.com', 'v1', 'postgresclusters')
def create_fn(spec, name, namespace, **kwargs):
    version = spec.get('version', '15')
    replicas = spec.get('replicas', 1)

    api = kubernetes.client.AppsV1Api()
    body = build_statefulset(name, namespace, version, replicas)
    api.create_namespaced_stateful_set(namespace=namespace, body=body)
    return {'phase': 'Running', 'readyReplicas': 0}

@kopf.on.update('db.example.com', 'v1', 'postgresclusters')
def update_fn(spec, name, namespace, old, new, **kwargs):
    # handle updates
    pass

@kopf.on.delete('db.example.com', 'v1', 'postgresclusters')
def delete_fn(spec, name, namespace, **kwargs):
    # cleanup
    pass
```

```bash
kopf run operator.py --namespace=production
```

---

## When to use an operator vs Helm

| Use Helm | Use an Operator |
|---|---|
| Stateless app deployment | Stateful app with complex day-2 ops |
| One-time install / upgrade | Continuous reconciliation needed |
| Simple templating | Auto-healing, auto-scaling logic |
| You don't want to maintain a controller | Upgrade paths with data migrations |
| Short lifecycle | Long-lived production database |

Examples of things operators handle that Helm cannot:
- Ordered Postgres replica promotion on primary failure
- Automatic etcd defragmentation when disk usage exceeds threshold
- Kafka partition rebalancing after broker scaling
- Certificate rotation without pod restart

---

## Real-world operators you should know

| Operator | What it manages |
|---|---|
| Prometheus Operator | Prometheus, Alertmanager, ServiceMonitor, PrometheusRule CRDs |
| cert-manager | Certificate, ClusterIssuer, Issuer CRDs — auto-renews TLS certs |
| Zalando Postgres Operator | PostgreSQL clusters with HA, backups, replicas |
| Strimzi | Kafka clusters, topics, users |
| ArgoCD | Application CRD for GitOps |
| KEDA | ScaledObject CRD for event-driven autoscaling |

Study these — they show real production patterns. `kubectl explain` their CRDs to understand the API design.

---

## Debugging operators

```bash
# See all CRDs installed in the cluster
kubectl get crd

# Describe a CRD to see its schema
kubectl describe crd postgresclusters.db.example.com

# Explain a custom resource field (like kubectl explain pod.spec)
kubectl explain postgrescluster.spec
kubectl explain postgrescluster.spec.replicas

# See events on a custom resource
kubectl describe postgrescluster my-db -n production

# Operator logs (operator runs as a pod)
kubectl logs -n operators deployment/postgres-operator -f

# Check operator RBAC (does it have permission to do what it needs?)
kubectl auth can-i create statefulsets --as=system:serviceaccount:operators:postgres-operator-sa
```

---

## Interview questions

**Q: What is a CRD and what does it let you do?**
A CRD registers a new resource type with the Kubernetes API server. After applying a CRD, you can create, list, get, delete objects of that type just like Pods or Deployments. The API server validates them against the OpenAPI schema in the CRD. This is how tools like cert-manager (Certificate), Prometheus Operator (ServiceMonitor), and ArgoCD (Application) extend Kubernetes with their own resource types.

**Q: What is an operator?**
An operator is a controller that watches a custom resource and reconciles actual cluster state toward what the resource specifies. It follows the exact same pattern as built-in controllers (Deployment controller, ReplicaSet controller) — a control loop that watches for objects, compares actual vs desired state, and takes action. The difference is you write it for your specific application's operational knowledge.

**Q: What is the reconciler pattern and why must it be idempotent?**
The reconciler is called with a (namespace, name) pair and must make the world match the spec. It will be called multiple times for the same object — on startup, on any change to the object or anything it owns, on requeue. If it's not idempotent, you get duplicate resources, double-provisioned volumes, etc. "Running reconcile N times has the same result as running it once."

**Q: What are finalizers and when do you need them?**
Finalizers block deletion. When you add a finalizer to an object, `kubectl delete` sets the `DeletionTimestamp` but doesn't remove the object from etcd until your controller removes the finalizer. Use finalizers when deletion requires cleanup work that can't be undone — taking a database backup before deleting a cluster, draining connections, releasing cloud resources.

**Q: What is the difference between an operator and Helm?**
Helm is a package manager — it templates and installs resources, but once installed Helm does nothing ongoing. An operator is a running controller that continuously watches and reconciles. Use Helm for stateless apps you install and update. Use an operator for stateful apps with complex ongoing operations: failover, backup scheduling, version upgrades with data migrations.

---

## My notes
<!-- Write your observations after running the examples -->
