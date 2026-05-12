# 21 - Service Mesh Deep Dive

Module 12 introduced the service mesh concept. This module goes deep: Istio architecture, traffic management, mTLS, observability, and when to actually use it.

---

## Architecture — Istio

```
DATA PLANE (runs in every namespace)
  Every pod gets an Envoy sidecar injected automatically.
  All traffic in/out of the pod goes through Envoy, not the app.

CONTROL PLANE (runs in istio-system namespace)
  istiod: single control plane component
    - Pilot:   pushes routing config to Envoy sidecars (xDS API)
    - Citadel: manages certificates (mTLS)
    - Galley:  validates config

┌─────────────── NODE ────────────────────┐
│  ┌──────────────────────────────────┐   │
│  │  POD A                           │   │
│  │  ┌──────────┐  ┌──────────────┐  │   │
│  │  │  app     │  │ envoy sidecar│  │   │
│  │  │  :8080   │←→│ :15001 proxy │  │   │
│  │  └──────────┘  └──────┬───────┘  │   │
│  └─────────────────────── │ ────────┘   │
│                           │ mTLS        │
│  ┌──────────────────────── │ ────────┐  │
│  │  POD B                  │        │  │
│  │  ┌──────────┐  ┌──────────────┐  │  │
│  │  │  app     │  │ envoy sidecar│  │  │
│  │  │  :8080   │←→│ :15001 proxy │  │  │
│  │  └──────────┘  └──────────────┘  │  │
│  └──────────────────────────────────┘  │
└─────────────────────────────────────────┘
```

---

## Install Istio

```bash
# Download istioctl
curl -L https://istio.io/downloadIstio | sh -

# Install with default profile
istioctl install --set profile=default

# Enable sidecar injection for a namespace
kubectl label namespace production istio-injection=enabled

# Verify installation
istioctl verify-install
kubectl get pods -n istio-system

# Check if sidecars are injected
kubectl get pods -n production -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{range .spec.containers[*]}{.name}{","}{end}{"\n"}{end}'
# Should show: my-pod  app,istio-proxy
```

---

## mTLS — Mutual TLS

Without mesh: traffic between pods is plaintext. With Istio: all pod-to-pod traffic is automatically encrypted and both sides authenticate.

```
STRICT mode: all traffic must use mTLS (enforces zero-trust)
PERMISSIVE mode: accepts both mTLS and plaintext (migration mode)
DISABLED: no mTLS

Best practice: use PERMISSIVE during migration, then switch to STRICT.
```

```yaml
# Enforce STRICT mTLS for the entire namespace
apiVersion: security.istio.io/v1beta1
kind: PeerAuthentication
metadata:
  name: default
  namespace: production
spec:
  mtls:
    mode: STRICT
```

```yaml
# Or cluster-wide (in istio-system namespace)
apiVersion: security.istio.io/v1beta1
kind: PeerAuthentication
metadata:
  name: default
  namespace: istio-system
spec:
  mtls:
    mode: STRICT
```

```bash
# Verify mTLS is working
istioctl x authz check <pod-name> -n production

# Check certificate on a pod
istioctl proxy-config secret <pod-name> -n production
```

---

## Traffic management

Istio's traffic management is the key reason teams adopt it beyond mTLS.

### VirtualService — routing rules

```yaml
apiVersion: networking.istio.io/v1beta1
kind: VirtualService
metadata:
  name: api
  namespace: production
spec:
  hosts:
  - api                         # matches Service name
  http:
  - match:
    - headers:
        x-user-type:
          exact: premium        # route premium users to v2
    route:
    - destination:
        host: api
        subset: v2
  - route:                      # default: 90% v1, 10% v2 (canary)
    - destination:
        host: api
        subset: v1
      weight: 90
    - destination:
        host: api
        subset: v2
      weight: 10
    timeout: 10s
    retries:
      attempts: 3
      perTryTimeout: 3s
      retryOn: 5xx,connect-failure
```

### DestinationRule — define subsets (versions)

```yaml
apiVersion: networking.istio.io/v1beta1
kind: DestinationRule
metadata:
  name: api
  namespace: production
spec:
  host: api
  trafficPolicy:
    connectionPool:
      http:
        http1MaxPendingRequests: 100
        http2MaxRequests: 1000
    outlierDetection:              # circuit breaker
      consecutive5xxErrors: 5      # eject after 5 consecutive 5xx
      interval: 30s
      baseEjectionTime: 30s
      maxEjectionPercent: 50       # never eject more than 50% of endpoints
  subsets:
  - name: v1
    labels:
      version: v1
  - name: v2
    labels:
      version: v2
    trafficPolicy:
      connectionPool:
        http:
          http1MaxPendingRequests: 50   # v2 gets smaller connection pool
```

### Circuit breaking in action

```
Request →  envoy  →  backend pod
                     ↑ returns 503

5 consecutive 503s from pod-A
Envoy marks pod-A as "ejected"
Traffic routes only to pod-B and pod-C
After 30s, pod-A gets 1 test request
If it succeeds → pod-A re-enters rotation
If not → ejection period doubles
```

### Fault injection — chaos testing

```yaml
apiVersion: networking.istio.io/v1beta1
kind: VirtualService
metadata:
  name: api
spec:
  hosts:
  - api
  http:
  - fault:
      delay:
        percentage:
          value: 10.0         # inject 500ms delay on 10% of requests
        fixedDelay: 500ms
      abort:
        percentage:
          value: 5.0          # return 503 on 5% of requests
        httpStatus: 503
    route:
    - destination:
        host: api
```

Use this to test whether your retry logic, timeouts, and circuit breakers actually work.

---

## Authorization Policy — identity-based access control

NetworkPolicy is IP-based. Istio AuthorizationPolicy is identity-based (mTLS certificate identity).

```yaml
# Allow only the frontend service to call the api service
apiVersion: security.istio.io/v1beta1
kind: AuthorizationPolicy
metadata:
  name: api-allow
  namespace: production
spec:
  selector:
    matchLabels:
      app: api
  action: ALLOW
  rules:
  - from:
    - source:
        principals:                        # SPIFFE identity from mTLS cert
        - cluster.local/ns/production/sa/frontend-sa
    to:
    - operation:
        methods: ["GET", "POST"]
        paths: ["/api/*"]
```

```yaml
# Deny all by default (then use ALLOW policies to open up)
apiVersion: security.istio.io/v1beta1
kind: AuthorizationPolicy
metadata:
  name: deny-all
  namespace: production
spec:
  {}    # no selector = applies to all pods, no rules = deny all
```

---

## Observability — the golden signals for free

With Istio, you get metrics, traces, and access logs for every service without changing app code.

### Built-in metrics (via Prometheus)

```
istio_requests_total                    # request count by status code
istio_request_duration_milliseconds     # latency histogram
istio_request_bytes_sum                 # request payload size
istio_response_bytes_sum               # response payload size
```

```bash
# In Prometheus:
# Error rate for api service:
sum(rate(istio_requests_total{destination_service="api.production.svc.cluster.local",response_code=~"5.."}[5m]))
/
sum(rate(istio_requests_total{destination_service="api.production.svc.cluster.local"}[5m]))

# p99 latency:
histogram_quantile(0.99, 
  sum(rate(istio_request_duration_milliseconds_bucket{destination_service="api.production.svc.cluster.local"}[5m])) 
  by (le)
)
```

### Distributed tracing (Jaeger / Zipkin)

Istio propagates trace headers automatically. You just need to forward them in your app.

```python
# Your app must forward these headers on outbound calls:
headers_to_propagate = [
    'x-request-id',
    'x-b3-traceid',
    'x-b3-spanid',
    'x-b3-parentspanid',
    'x-b3-sampled',
    'x-b3-flags',
    'b3'
]
```

```bash
# Access Kiali (service graph UI)
kubectl port-forward svc/kiali -n istio-system 20001:20001
# Open http://localhost:20001

# Access Jaeger (traces)
kubectl port-forward svc/tracing -n istio-system 16686:80
```

---

## Gateway — Ingress via Istio

Replace your nginx Ingress controller with Istio Gateway for unified traffic management.

```yaml
# Gateway — equivalent to Ingress class
apiVersion: networking.istio.io/v1beta1
kind: Gateway
metadata:
  name: production-gateway
  namespace: istio-system
spec:
  selector:
    istio: ingressgateway       # use the default ingressgateway
  servers:
  - port:
      number: 443
      name: https
      protocol: HTTPS
    tls:
      mode: SIMPLE
      credentialName: myapp-tls  # K8s secret with cert
    hosts:
    - "*.example.com"

---
# VirtualService — binds routes to the Gateway
apiVersion: networking.istio.io/v1beta1
kind: VirtualService
metadata:
  name: myapp
  namespace: production
spec:
  hosts:
  - myapp.example.com
  gateways:
  - istio-system/production-gateway
  http:
  - route:
    - destination:
        host: api
        port:
          number: 8080
```

---

## Linkerd (lightweight alternative)

Linkerd is simpler and lighter than Istio. Use it when you want mTLS + observability without Istio's complexity.

```bash
# Install Linkerd
curl --proto '=https' --tlsv1.2 -sSfL https://run.linkerd.io/install | sh
linkerd install --crds | kubectl apply -f -
linkerd install | kubectl apply -f -
linkerd check

# Inject into a namespace (annotation, not label like Istio)
kubectl annotate namespace production linkerd.io/inject=enabled

# Check mTLS
linkerd viz tap deploy/api -n production

# Dashboard
linkerd viz dashboard
```

### Linkerd vs Istio

| | Linkerd | Istio |
|---|---|---|
| Proxy | linkerd-proxy (Rust) | Envoy (C++) |
| Resource usage | ~10MB/pod | ~50MB/pod |
| Config complexity | Low (minimal CRDs) | High (VirtualService, DR, etc.) |
| Traffic management | Basic (SMI compatible) | Advanced (weights, fault injection) |
| mTLS | Automatic, always-on | Configurable, opt-in strict |
| Maturity | Stable, CNCF graduated | Stable, CNCF graduated |
| Choose when | You want simplicity + mTLS | You need advanced traffic control |

---

## When to use a service mesh (and when not to)

**Use it when:**
- Compliance requires mTLS between all internal services
- You need canary deployments at the service level (not just ingress)
- You want unified observability without code changes
- You need circuit breaking / retries as config, not code

**Don't use it when:**
- Your cluster is small (< 10 services) — overhead isn't worth it
- Your team doesn't have the expertise to operate it
- You only need basic L7 routing (use Ingress instead)
- Latency budget is very tight — each proxy hop adds ~1ms

---

## Interview questions

**Q: How does Istio inject sidecars?**
Istio uses a MutatingAdmissionWebhook. When a pod is created in a namespace labeled `istio-injection: enabled`, the webhook intercepts the request and injects the `istio-proxy` (Envoy) container and an `istio-init` init container (which sets up iptables rules to redirect all traffic through the proxy). The app container never knows the proxy exists.

**Q: How does Istio mTLS differ from NetworkPolicy?**
NetworkPolicy is IP-based — it allows/denies traffic based on pod labels (which map to IPs). An attacker who compromises a pod's IP can bypass it. Istio mTLS is identity-based — each pod gets a SPIFFE certificate with its service account identity. AuthorizationPolicy rules say "only the SA frontend-sa can call this service" — no IP spoofing can fake a certificate.

**Q: What is a VirtualService and DestinationRule?**
VirtualService defines routing rules — which subset of endpoints to send traffic to, retries, timeouts, fault injection. DestinationRule defines the subsets themselves (labels that identify v1 vs v2 pods) and traffic policies (circuit breaker, connection pool). They work together: VS says "send 10% to v2", DR defines what "v2" means (pods with label version=v2).

**Q: What is circuit breaking in Istio?**
Configured in DestinationRule's `outlierDetection`. When a pod returns too many 5xx errors (or connection failures), Envoy ejects it from the load balancing pool for a period. This prevents the "thundering herd" where a failing pod keeps getting requests and makes things worse. Ejected pods get a test request after the ejection period — if they recover, they re-enter rotation.

**Q: How does distributed tracing work with Istio if it's automatic?**
Istio automatically creates trace spans for each request that passes through the sidecar. But for traces to connect across services (showing the full call chain), the app must forward the Zipkin/B3 headers (x-b3-traceid, x-b3-spanid, etc.) on outbound calls. Istio handles the span creation; your code just needs to pass through the headers it receives.

---

## My notes
<!-- Write your observations after running the examples -->
