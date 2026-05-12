# Kubernetes Learning Path

Personal learning repo — from K8s user to production operator.

## Progress Tracker

### Foundation → Advanced (Modules 00–14)

| Section | Status | Notes |
|---|---|---|
| 00 - How to read YAML | [ ] | Structure, connections, logic |
| 01 - Basics | [ ] | Pod, Deployment, ReplicaSet, Service |
| 02 - Troubleshooting | [ ] | Debug flow, CrashLoop, OOM, ImagePull, Pending |
| 03 - Production Patterns | [ ] | Rolling updates, probes, HPA, PDB |
| 04 - Networking | [ ] | Services, Ingress, DNS, Network Policies |
| 05 - EKS Patterns | [ ] | IRSA, node groups, ALB, GovCloud |
| 06 - Control Plane | [ ] | apiserver, etcd, scheduler, controller-manager, kubelet |
| 07 - ConfigMap and Secrets | [ ] | Inject config and credentials into pods |
| 08 - Complete Deployment | [ ] | Full production pattern: resources, probes, affinity, PDB, HPA |
| 09 - Docker Build and Push | [ ] | Build image, push to registry, deploy, rolling update |
| 10 - Best Practices | [ ] | Security, RBAC, resources, reliability, observability, networking |
| 12 - Networking Deep Dive | [ ] | Pod networking, CNI, kube-proxy, CoreDNS, NetworkPolicy, service mesh |
| 13 - Namespaces | [ ] | Isolation, RBAC scoping, quotas, cross-namespace DNS, conventions |
| 14 - Ingress | [ ] | Create/update rules, TLS, cert-manager, nginx vs ALB annotations, debug |
| Scenarios | [ ] | 5 interview debug drills |

### Expert Level (Modules 15–24)

| Section | Status | Notes |
|---|---|---|
| 15 - StatefulSets and Storage | [ ] | StatefulSet, DaemonSet, Job, CronJob, PVC, PV, StorageClass, CSI |
| 16 - RBAC Deep Dive | [ ] | Roles, ClusterRoles, bindings, ServiceAccounts, IRSA, audit |
| 17 - Operators and CRDs | [ ] | Custom resources, reconciliation loop, kubebuilder, finalizers |
| 18 - Advanced Autoscaling | [ ] | VPA, KEDA, Cluster Autoscaler, ScaledObject, ScaledJob |
| 19 - Multi-Cluster and DR | [ ] | etcd backup/restore, Velero, cluster upgrades, RTO/RPO |
| 20 - GitOps | [ ] | ArgoCD, Flux, Kustomize, ApplicationSet, sealed secrets |
| 21 - Service Mesh Deep Dive | [ ] | Istio, mTLS, VirtualService, DestinationRule, circuit breaking |
| 22 - Observability | [ ] | Prometheus, PromQL, Alertmanager, Grafana, Loki, SLO/error budget |
| 23 - Admission Controllers | [ ] | PSS, LimitRange, ResourceQuota, webhooks, OPA Gatekeeper, Kyverno |
| 24 - Performance and Cluster Ops | [ ] | etcd tuning, node sizing, taints/affinity, cluster upgrades at scale |

## Start here

```bash
brew install kind kubectl
kind create cluster --name learn
kubectl get nodes
```

Then open `00-yaml-basics/notes.md` and read through it before running any YAML.

## Learning order

1. Read the `notes.md` in each section first
2. Apply the YAML files and observe what happens
3. Break things on purpose — that is where the real learning is
4. Write your own observations in the "My notes" section at the bottom

## Troubleshooting quick reference

```bash
kubectl get pods                               # what state?
kubectl describe pod <name>                    # why that state?
kubectl logs <name>                            # what is app saying?
kubectl logs <name> --previous                 # what did it say before crash?
kubectl exec -it <name> -- sh                 # get inside
kubectl get events --sort-by='.lastTimestamp'  # cluster-level events
```

## Common connections to remember

```
Deployment selector  ──must match──  pod template labels
Service selector     ──must match──  pod template labels
Service targetPort   ──must match──  container containerPort
```

If something is not working, check these three connections first.
