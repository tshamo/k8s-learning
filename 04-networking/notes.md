# 04 - Networking

## How traffic flows in Kubernetes

```
External request
    → DNS resolves to Load Balancer IP
    → Load Balancer forwards to Ingress Controller pod
    → Ingress Controller reads Ingress rules
    → Routes to the correct Service
    → Service forwards to one of its pods (via kube-proxy / iptables)
    → Pod handles the request
```

## Service types

| Type | Reachable from | Use case |
|---|---|---|
| ClusterIP | Inside cluster only | Pod-to-pod communication |
| NodePort | Node IP + port | Local dev/testing |
| LoadBalancer | Internet (via cloud LB) | Production external traffic |
| ExternalName | Maps to DNS name | Routing to external services |

## DNS inside the cluster

Every Service gets a DNS name automatically:

```
<service-name>.<namespace>.svc.cluster.local
```

Examples:
- `myapp` in namespace `default` → `myapp.default.svc.cluster.local`
- Pods in the same namespace can just use `myapp`
- Pods in other namespaces must use the full name

Test DNS from inside a pod:
```bash
kubectl run dns-test --image=busybox --rm -it -- nslookup myapp-clusterip
```

## Ingress vs Service

Service = stable network endpoint to reach a set of pods (Layer 4 — TCP/UDP)
Ingress = HTTP routing rules — route by hostname or path (Layer 7 — HTTP/HTTPS)

You almost always need both:
- Service: exposes the pods
- Ingress: routes external HTTP to the right service

## How the selector works

The Service uses `selector` to find pods. It matches on pod labels.

```
Service selector:  app: myapp
                       ↓
Finds all pods with label:  app: myapp
                       ↓
Adds them as endpoints
```

If the selector does not match any running pods, `kubectl get endpoints` will show
an empty list and the service will return 503.

## Commands to practice

```bash
# Deploy something to test against
kubectl apply -f ../01-basics/nginx-deployment.yaml

# Try different service types
kubectl apply -f clusterip-service.yaml

# Check endpoints are populated
kubectl get endpoints myapp-clusterip

# DNS test from inside the cluster
kubectl run dns-test --image=busybox --rm -it -- \
  nslookup myapp-clusterip.default.svc.cluster.local

# Port forward to test locally (does not require LoadBalancer)
kubectl port-forward service/myapp-clusterip 8080:80
# Then: curl http://localhost:8080
```

## Common networking issue: 503 from service

Debug flow:
```bash
kubectl get endpoints <service-name>     # are pods registered?
kubectl describe service <service-name>  # check selector
kubectl get pods --show-labels           # do labels match selector?
kubectl describe pod <pod-name>          # is readiness probe passing?
```

## My notes
<!-- Write your own observations here after running the examples -->
