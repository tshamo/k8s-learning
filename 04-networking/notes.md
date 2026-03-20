# 04 - Networking

## How traffic flows in Kubernetes

```
Browser or external client
    → DNS resolves to Load Balancer IP
    → Load Balancer forwards to Ingress Controller pod
    → Ingress Controller reads Ingress rules (host/path matching)
    → Routes to the correct Service
    → Service forwards to one of its pods (via kube-proxy)
    → Pod handles the request and responds
```

---

## Service

### What
A stable network endpoint that routes traffic to a set of pods.
The Service has a fixed ClusterIP and DNS name that never change,
even as the pods behind it come and go.

### Why
Pods get new IP addresses every time they restart. Without a Service you cannot
reliably route traffic to an app because the destination IP keeps changing.

### How the selector works
```
Service selector: app: myapp
      ↓
Finds all pods with label: app: myapp
      ↓
Adds their IPs to the endpoints list
      ↓
Traffic is load-balanced across those IPs
```

If the selector matches no pods, endpoints are empty and Service returns 503.

### Service types

| Type | Reachable from | Use case |
|---|---|---|
| ClusterIP | Inside cluster only | Pod-to-pod (default) |
| NodePort | Node IP + static port (30000-32767) | Local dev / testing |
| LoadBalancer | Internet via cloud LB | Production on EKS |
| ExternalName | Maps to an external DNS name | Route to external service |

### How to test
```bash
# Check service and its endpoints
kubectl get services
kubectl get endpoints nginx

# Port-forward to test locally without LoadBalancer
kubectl port-forward service/nginx 8080:80
curl http://localhost:8080

# DNS test from inside the cluster
kubectl run dns-test --image=busybox --rm -it -- \
  nslookup nginx.default.svc.cluster.local
```

---

## DNS inside the cluster

Every Service gets a DNS name automatically:
```
<service-name>.<namespace>.svc.cluster.local
```

Examples:
- nginx in namespace default → nginx.default.svc.cluster.local
- api in namespace production → api.production.svc.cluster.local

Pods in the same namespace can use just the short name: nginx
Pods in other namespaces must use the full name.

This is how microservices find each other — they call by DNS name, not IP.

---

## Ingress

### What
HTTP routing rules. Routes external traffic to the right Service based on
hostname or URL path. Operates at Layer 7 (HTTP/HTTPS) unlike Services which
are Layer 4 (TCP/UDP).

### Why
Without Ingress, every Service that needs external access needs its own
LoadBalancer — expensive and hard to manage at scale.

Ingress lets you have one entry point that routes to many services based on
hostname or path.

```
myapp.example.com/    → myapp-service
myapp.example.com/api → api-service
other.example.com/    → other-service
```

### Ingress vs Service

| | Service | Ingress |
|---|---|---|
| Layer | 4 (TCP/UDP) | 7 (HTTP/HTTPS) |
| Routing | By pod label | By hostname or URL path |
| TLS | No | Yes (terminates SSL) |
| Use | Pod-to-pod | External HTTP traffic |

You need both: Service exposes pods, Ingress routes HTTP to the right Service.

### Ingress Controller
The Ingress resource is just rules. You also need an Ingress Controller — a pod
that runs in the cluster and actually implements the routing rules.

- In kind/local: nginx-ingress controller
- In EKS: AWS Load Balancer Controller (creates ALBs)

### How to test in kind
```bash
# Install nginx ingress controller
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/main/deploy/static/provider/kind/deploy.yaml

kubectl wait --namespace ingress-nginx \
  --for=condition=ready pod \
  --selector=app.kubernetes.io/component=controller \
  --timeout=90s

kubectl apply -f ingress.yaml
kubectl get ingress
kubectl describe ingress myapp-ingress
```

---

## Network Policies

### What
Firewall rules for pod-to-pod traffic inside the cluster.

### Why
By default all pods can talk to all other pods in the cluster.
In production (especially GovCloud) you want to restrict this:
- Only the frontend can call the backend
- Only the backend can call the database
- Nothing external can call the database directly

### Example (conceptual)
```yaml
# Allow traffic to database only from backend pods
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-backend-to-db
spec:
  podSelector:
    matchLabels:
      app: database
  ingress:
  - from:
    - podSelector:
        matchLabels:
          app: backend
```

---

## Common issue: Service returns 503

Debug flow:
```bash
kubectl get endpoints <service-name>      # are pods registered?
kubectl describe service <service-name>   # check selector labels
kubectl get pods --show-labels            # do pod labels match selector?
kubectl describe pod <pod-name>           # is readiness probe passing?
kubectl logs <pod-name>                   # is app healthy?
```

Most common cause: selector mismatch or readiness probe failing.

---

## My notes
<!-- Write your own observations here after running the examples -->
