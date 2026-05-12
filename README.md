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

---

## Certifications — Expert Level Roadmap

### Track 1: Certified Kubernetes Administrator (CKA) — start here
**Validates:** cluster administration, workloads, networking, storage, troubleshooting

```
Modules to complete before exam: 01–14 + 15 + 16 + 19 + 24
Exam format: 2h hands-on practical (kubectl on live cluster)
Passing score: 66%
Validity: 3 years
```

Study path:
1. Kubernetes.io docs (the exam is open-book — learn to navigate fast)
2. Killer.sh simulator (2 free attempts with exam purchase — do both)
3. killer.sh practice environment (separate subscription, worth it)

### Track 2: Certified Kubernetes Application Developer (CKAD)
**Validates:** deploying and configuring apps, not cluster admin

Complete CKA first. CKAD overlaps ~60% but focuses on developer workflows.
Good for: developers who want the credential but don't run clusters.

### Track 3: Certified Kubernetes Security Specialist (CKS)
**Requires CKA first.**
**Validates:** cluster hardening, supply chain security, runtime security, admission controllers

```
Modules to complete before exam: all 24 modules
Exam format: 2h hands-on practical
Passing score: 67%
```

This is the hardest. Study after: module 16 (RBAC), 23 (admission controllers), 21 (service mesh mTLS), and Falco (runtime security tool not in this repo yet).

### Certification order
```
CKA → CKAD (optional) → CKS
```

---

## Learning Resources

### YouTube — free, high quality

| Channel | What to watch |
|---|---|
| **TechWorld with Nana** | Kubernetes full course (5h), Helm, ArgoCD, Istio |
| **KodeKloud** | CKA/CKAD/CKS prep playlists (practice labs included) |
| **That DevOps Guy** | ArgoCD, Flux, Kustomize deep dives |
| **Bret Fisher** | Docker + Kubernetes production patterns |
| **Rawkode Academy** | Operator SDK, controller-runtime, CNCF projects |

Recommended watch order:
1. TechWorld with Nana — Kubernetes crash course (watch alongside module 01–06)
2. KodeKloud — CKA full course (watch alongside modules 07–14)
3. TechWorld with Nana — ArgoCD (after module 20)
4. KodeKloud — CKS full course (after all 24 modules)

### Pluralsight

| Course | Author | Maps to |
|---|---|---|
| Kubernetes: Getting Started | Nigel Poulton | Modules 01–06 |
| Kubernetes: Your First Project | Ben Muschko | Modules 07–10 |
| Managing Apps on Kubernetes with Helm | Zachary Carrizales | Module 11 |
| Kubernetes for Developers: Deploying Your Code | Ben Muschko | Modules 08–09 |
| Kubernetes Networking | Anthony Nocentino | Module 12 |
| Getting Started: Kubernetes on AWS EKS | Mattias Fjellström | Module 05 |
| Kubernetes: The Big Picture | Nigel Poulton | Overview — start here |
| CKA Prep | Adrian Cantrill | Full CKA track |

### Hands-on practice (critical — you cannot pass CKA without reps)

```bash
# Free local cluster
kind create cluster --name learn
# or
minikube start

# Paid labs (best ROI before exam):
# killer.sh        — exact exam simulator (2 sessions with exam purchase)
# KodeKloud        — interactive labs for every topic
# Play with K8s    — free browser-based cluster (limited)
```

### Books

- **Kubernetes in Action** (Luksa) — best deep-dive book, covers 80% of CKA topics
- **Programming Kubernetes** (Hausenblas & Schimanski) — for module 17 (operators)
- **Kubernetes Patterns** (Ibryam & Huβ) — design patterns reference
