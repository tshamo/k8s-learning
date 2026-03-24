# 04 - Networking

## How traffic flows in Kubernetes

```
USER TYPES: https://myapp.example.com/api/users
         │
         │  1. DNS RESOLUTION
         │     OS asks DNS: "what is the IP of myapp.example.com?"
         │     DNS returns the IP of the cloud Load Balancer (e.g. AWS ALB/NLB)
         │
         ▼
  ┌─────────────────────────────────┐
  │  CLOUD LOAD BALANCER            │  ← AWS ALB / NLB
  │  IP: 52.10.20.30                │    Terminates TLS (HTTPS → HTTP)
  │  Port 443                       │    Does health checks on ingress pods
  └────────────────┬────────────────┘
                   │  2. REACHES CLUSTER
                   │     Load balancer forwards to one of the
                   │     Ingress Controller pods (NodePort or direct pod IP)
                   │
                   ▼
  ┌─────────────────────────────────┐
  │  INGRESS CONTROLLER POD         │  ← nginx or AWS ALB controller
  │  (runs inside the cluster)      │    Reads Ingress rules
  │                                 │
  │  Rules:                         │
  │  myapp.example.com/     → myapp-svc:80
  │  myapp.example.com/api  → api-svc:8080
  │  other.example.com/     → other-svc:80
  └────────────────┬────────────────┘
                   │  3. MATCHES RULE
                   │     host=myapp.example.com, path=/api/users
                   │     → routes to api-svc:8080
                   │
                   ▼
  ┌─────────────────────────────────┐
  │  SERVICE  (api-svc)             │  ← ClusterIP: 10.96.1.50:8080
  │  type: ClusterIP                │    Stable virtual IP — never changes
  │  selector: app=api              │    kube-proxy maintains iptables rules
  │                                 │    that map this IP to pod IPs
  │  Endpoints:                     │
  │    10.244.1.5:8080  (pod 1)     │
  │    10.244.2.3:8080  (pod 2)     │
  │    10.244.3.7:8080  (pod 3)     │
  └────────────────┬────────────────┘
                   │  4. LOAD BALANCED TO A POD
                   │     iptables picks one pod IP randomly (round-robin)
                   │     Actual routing done by Linux kernel, not a proxy
                   │
                   ▼
  ┌─────────────────────────────────┐
  │  POD  (10.244.2.3)              │  ← Your app running in a container
  │  app: api                       │    Processes the request
  │  port: 8080                     │    Returns response
  └─────────────────────────────────┘
                   │
                   │  Response travels back the same path in reverse
                   ▼
            USER GETS RESPONSE
```

### The same flow, step by step with what to check at each layer

| Step | What happens | How to debug |
|---|---|---|
| DNS | Browser resolves hostname to LB IP | `nslookup myapp.example.com` / `dig myapp.example.com` |
| Load Balancer | Forwards to ingress controller | Check LB health checks in AWS console |
| Ingress | Matches host/path, routes to Service | `kubectl describe ingress` |
| Service | Virtual IP, routes to pod endpoints | `kubectl get endpoints <svc>` |
| Pod | Container handles request | `kubectl logs <pod>` |

### Internal cluster traffic (pod to pod)

When a pod inside the cluster calls another service, DNS handles it:

```
Pod A calls: http://api-svc/users
                │
                │  CoreDNS resolves: api-svc → 10.96.1.50 (ClusterIP)
                │
                ▼
            SERVICE (api-svc)
            ClusterIP: 10.96.1.50
                │
                │  iptables routes to one of the pod IPs
                ▼
            POD B (10.244.2.3)
```

Full DNS name: `api-svc.default.svc.cluster.local`
Short name (same namespace): `api-svc`
Cross-namespace: `api-svc.production.svc.cluster.local`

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
