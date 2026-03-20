# Kubernetes Learning Path

Personal learning repo — from K8s user to production operator.

## Progress Tracker

| Section | Status | Notes |
|---|---|---|
| 01 - Basics | [ ] | Deploy, scale, expose |
| 02 - Troubleshooting | [ ] | Common failures + debug flow |
| 03 - Production Patterns | [ ] | Rollouts, HPA, probes, PDB |
| 04 - Networking | [ ] | Services, Ingress, DNS |
| 05 - EKS Patterns | [ ] | IRSA, node groups, ALB |
| Scenarios | [ ] | Debug drills |

## Setup

```bash
brew install kind kubectl
kind create cluster --name learn
kubectl cluster-info
```

## Learning Order

1. Read the `notes.md` in each section first
2. Apply the YAML files and observe what happens
3. Break things on purpose and fix them
4. Write your own notes at the bottom of each `notes.md`

## Troubleshooting Quick Reference

```bash
kubectl get pods                        # pod states
kubectl describe pod <name>             # events + config
kubectl logs <name>                     # app output
kubectl logs <name> --previous          # before last crash
kubectl exec -it <name> -- sh          # get inside
kubectl get events --sort-by='.lastTimestamp'  # cluster events
```
