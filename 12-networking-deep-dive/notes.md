# 12 - Networking Deep Dive

How packets actually move inside a Kubernetes cluster — from the kernel up.

---

## The three networking problems K8s solves

```
1. POD-TO-POD
   Every pod gets its own IP. Any pod can reach any other pod by IP
   across any node — no NAT.

2. POD-TO-SERVICE
   Services get a stable virtual IP (ClusterIP). Pods use this IP
   or the DNS name to reach a group of pods regardless of pod restarts.

3. EXTERNAL-TO-SERVICE
   Traffic from outside the cluster reaches services via NodePort,
   LoadBalancer, or Ingress.
```

K8s defines the rules. It does not implement them. The CNI plugin (Calico, Cilium, Flannel, VPC CNI) implements pod-to-pod. kube-proxy implements pod-to-service.

---

## Pod networking — how pods get IPs

```
EACH NODE has a CIDR block (e.g. node-1: 10.244.1.0/24, node-2: 10.244.2.0/24)
Pods on that node get IPs from that block.

  NODE-1 (10.244.1.0/24)          NODE-2 (10.244.2.0/24)
  ┌───────────────────────┐        ┌───────────────────────┐
  │  pod-a  10.244.1.5    │        │  pod-c  10.244.2.3    │
  │  pod-b  10.244.1.6    │        │  pod-d  10.244.2.4    │
  └──────────┬────────────┘        └──────────┬────────────┘
             │                                │
        veth pair                        veth pair
             │                                │
        cni0 bridge                      cni0 bridge
             │                                │
          eth0 (node NIC)               eth0 (node NIC)
             │                                │
             └────────── overlay / underlay ──┘
```

### The veth pair

When a pod starts, the CNI plugin creates a **virtual ethernet pair** (veth):
- One end lives in the pod's network namespace — this is the `eth0` you see inside the pod
- The other end lives on the node — plugged into a bridge (e.g. `cni0`)

```bash
# On the node, list veth interfaces
ip link show type veth

# Inside a pod
ip addr show eth0   # pod's IP
ip route show       # default route → 169.254.1.1 (or node gateway)
```

### Cross-node routing

For pod-a (10.244.1.5) to reach pod-c (10.244.2.3) on a different node:

1. Packet leaves pod-a → veth → cni0 bridge → node-1's routing table
2. Node-1 knows: 10.244.2.0/24 is on node-2 (learned via CNI)
3. Packet goes to node-2 via:
   - **Overlay (VXLAN/Geneve)**: Flannel, Calico VXLAN mode — encapsulates packet in UDP
   - **Underlay (BGP)**: Calico BGP mode, AWS VPC CNI — native routing, no encapsulation, faster
4. Node-2 receives, routes to pod-c's veth

**AWS VPC CNI** (used in EKS): pods get real VPC IPs — no overlay, no encapsulation. Pod IPs are routable from anywhere in the VPC. This is why you see pod IPs with the same subnet as your EC2 instances.

---

## kube-proxy — how Services work under the hood

### The ClusterIP is a virtual IP

A ClusterIP (e.g. 10.96.1.50) does not exist on any interface. It is a "virtual" IP — a shortcut in the kernel's netfilter/iptables rules.

```
Pod sends packet to:  10.96.1.50:8080
                           │
                    iptables PREROUTING
                           │
                    DNAT rule: 10.96.1.50:8080 → randomly pick one of:
                                10.244.1.5:8080  (pod 1)
                                10.244.2.3:8080  (pod 2)
                                10.244.3.7:8080  (pod 3)
                           │
              Packet now has real pod IP as destination
                           │
                    Routes to the pod (cross-node if needed)
```

### kube-proxy modes

| Mode | How it works | Performance | Default |
|---|---|---|---|
| iptables | Chains of DNAT rules, random selection | OK for < ~1000 services | Yes (most clusters) |
| IPVS | Linux Virtual Server kernel module, hash tables | O(1) lookup, better at scale | No (opt-in) |
| eBPF | Cilium replaces kube-proxy entirely with eBPF programs | Fastest, full observability | No (Cilium only) |

### See the iptables rules yourself

```bash
# On a node:
iptables -t nat -L KUBE-SERVICES -n --line-numbers
iptables -t nat -L KUBE-SVC-<hash> -n    # per-service chain
iptables -t nat -L KUBE-SEP-<hash> -n    # per-endpoint (pod) rule

# Count rules (large clusters have thousands)
iptables -t nat -L | wc -l
```

**Why iptables is slow at scale:** iptables rules are evaluated linearly. 10,000 services = 10,000+ rules checked on every packet. IPVS uses a hash table — O(1) regardless of service count.

---

## CoreDNS — how service discovery works

Every service gets a DNS name automatically. CoreDNS answers these queries.

```
Service: api-svc in namespace production
DNS name: api-svc.production.svc.cluster.local

Pods in same namespace can use short name: api-svc
Pods in other namespaces: api-svc.production.svc.cluster.local
```

### How a pod resolves a name

```bash
# Inside a pod:
cat /etc/resolv.conf
# nameserver 10.96.0.10           ← CoreDNS ClusterIP
# search default.svc.cluster.local svc.cluster.local cluster.local
# options ndots:5
```

The `ndots:5` + search path means:
1. Pod calls `http://api-svc/users`
2. OS tries `api-svc.default.svc.cluster.local` → CoreDNS answers with ClusterIP
3. If not found, tries `api-svc.svc.cluster.local`, then `api-svc.cluster.local`, then bare `api-svc`

### What CoreDNS knows

CoreDNS watches the K8s API for Service and Endpoints changes. When you create a Service, CoreDNS is updated in milliseconds.

```bash
# Check CoreDNS pods
kubectl get pods -n kube-system -l k8s-app=kube-dns

# View CoreDNS config
kubectl get configmap coredns -n kube-system -o yaml

# Test DNS from inside a pod
kubectl run dns-test --image=busybox --rm -it -- \
  nslookup api-svc.production.svc.cluster.local

# DNS debug — temporarily increase CoreDNS log level
kubectl edit configmap coredns -n kube-system
# add: log   (under .:53 { block)
```

### Common DNS issues

| Symptom | Likely cause | Fix |
|---|---|---|
| Pod can't resolve service name | Wrong namespace in DNS query | Use full name or check namespace |
| DNS very slow (5s delay) | `ndots:5` causing 5 search path lookups | Use FQDN with trailing dot: `api-svc.production.svc.cluster.local.` |
| `NXDOMAIN` for valid service | Service in different namespace | Use cross-namespace full name |
| DNS works intermittently | CoreDNS pod overloaded | Scale CoreDNS replicas, add resource limits |

---

## Service types — when to use which

### ClusterIP (default)
```yaml
apiVersion: v1
kind: Service
metadata:
  name: api-svc
spec:
  type: ClusterIP      # only reachable inside cluster
  selector:
    app: api
  ports:
  - port: 8080
    targetPort: 8080
```
Use for: pod-to-pod communication. Never expose directly to internet.

### NodePort
```yaml
spec:
  type: NodePort
  ports:
  - port: 8080          # ClusterIP port (internal)
    targetPort: 8080    # pod port
    nodePort: 30080     # node port (30000-32767) — external access
```
Traffic reaches: `<any-node-IP>:30080` → Service → Pod.

Use for: local dev/testing, on-prem clusters without a cloud LB. Not for production — exposes a port on every node, bypasses cloud LB features.

### LoadBalancer
```yaml
spec:
  type: LoadBalancer
  ports:
  - port: 80
    targetPort: 8080
```
Creates a cloud load balancer (AWS NLB/ALB, GCP LB) automatically. Gets an external IP.

Use for: production services that need direct external access (not HTTP-routed). More expensive than Ingress if you have many services.

### ExternalName
```yaml
spec:
  type: ExternalName
  externalName: my-rds.abc123.us-east-1.rds.amazonaws.com
```
DNS CNAME alias — no proxying. Pod calls `my-db-svc` → DNS returns RDS hostname.

Use for: abstracting external dependencies (RDS, third-party APIs) so you can swap them without changing app config.

### Headless Service
```yaml
spec:
  clusterIP: None    # headless
  selector:
    app: postgres
```
Returns pod IPs directly from DNS instead of a ClusterIP. Used by StatefulSets — each pod gets its own DNS name: `postgres-0.postgres-svc.default.svc.cluster.local`.

---

## Ingress vs Gateway API

### Ingress (current standard)

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: myapp-ingress
  annotations:
    nginx.ingress.kubernetes.io/rewrite-target: /
    nginx.ingress.kubernetes.io/ssl-redirect: "true"
spec:
  ingressClassName: nginx
  tls:
  - hosts:
    - myapp.example.com
    secretName: myapp-tls
  rules:
  - host: myapp.example.com
    http:
      paths:
      - path: /api
        pathType: Prefix
        backend:
          service:
            name: api-svc
            port:
              number: 8080
      - path: /
        pathType: Prefix
        backend:
          service:
            name: frontend-svc
            port:
              number: 80
```

Ingress is just a spec. The **Ingress Controller** does the actual work:
- **nginx-ingress**: most common, runs nginx in a pod
- **AWS ALB Controller**: creates real AWS ALBs from Ingress rules — used in EKS

### Gateway API (the future)

Gateway API is the successor to Ingress — more powerful, more explicit.

```yaml
# Gateway = the load balancer
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: prod-gateway
spec:
  gatewayClassName: nginx
  listeners:
  - name: https
    port: 443
    protocol: HTTPS
    tls:
      certificateRefs:
      - name: myapp-tls

---
# HTTPRoute = routing rules
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: myapp-route
spec:
  parentRefs:
  - name: prod-gateway
  hostnames: ["myapp.example.com"]
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /api
    backendRefs:
    - name: api-svc
      port: 8080
```

| | Ingress | Gateway API |
|---|---|---|
| Status | Stable, widely used | Stable (GA in 1.28+) |
| Role separation | One resource for everything | Gateway (infra) + Route (app) split |
| Advanced routing | Annotation hacks | First-class (header-based, weight-based) |
| Multi-team | Hard (one Ingress per namespace) | Gateway shared, HTTPRoutes per team |
| Traffic splitting | Vendor-specific annotations | Built-in weight-based routing |

---

## NetworkPolicy — pod firewall rules

By default: all pods can talk to all pods. NetworkPolicy restricts this.

**Important:** NetworkPolicy only works if your CNI supports it (Calico, Cilium do; Flannel does not by default).

### Deny all (start locked down, then open up)

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: deny-all
  namespace: production
spec:
  podSelector: {}      # matches ALL pods in namespace
  policyTypes:
  - Ingress
  - Egress
  # No ingress/egress rules = nothing allowed
```

### Allow specific traffic

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: api-netpol
  namespace: production
spec:
  podSelector:
    matchLabels:
      app: api           # this policy applies to api pods
  policyTypes:
  - Ingress
  - Egress

  ingress:
  - from:
    - podSelector:
        matchLabels:
          app: frontend  # only frontend pods can reach api
    - namespaceSelector:
        matchLabels:
          kubernetes.io/metadata.name: monitoring  # + monitoring namespace
    ports:
    - port: 8080

  egress:
  - to:
    - podSelector:
        matchLabels:
          app: postgres  # api can only call postgres
    ports:
    - port: 5432
  - to:                  # allow DNS (always needed)
    - namespaceSelector:
        matchLabels:
          kubernetes.io/metadata.name: kube-system
    ports:
    - port: 53
      protocol: UDP
    - port: 53
      protocol: TCP
```

### Selector combinations (AND vs OR)

```yaml
# AND — must have BOTH labels
from:
- podSelector:
    matchLabels:
      app: frontend
  namespaceSelector:       # same list item = AND
    matchLabels:
      env: production

# OR — either selector matches
from:
- podSelector:             # separate list items = OR
    matchLabels:
      app: frontend
- namespaceSelector:
    matchLabels:
      env: production
```

This is one of the most confusing parts of NetworkPolicy. Different list items = OR. Same list item with multiple selectors = AND.

---

## How traffic flows end to end (packet tracing)

Tracing a request from your browser to a pod:

```
1. BROWSER: GET https://myapp.example.com/api/users

2. DNS: OS resolves myapp.example.com
   → AWS Route53 returns IP of ALB: 52.10.20.30

3. TLS: Browser connects to ALB on port 443
   → ALB terminates TLS (has the certificate)
   → Forwards plain HTTP to Ingress Controller pod on port 80

4. INGRESS CONTROLLER (nginx pod, IP 10.244.1.2):
   → Reads Ingress rules
   → Matches: host=myapp.example.com, path=/api → api-svc:8080
   → Makes HTTP request to api-svc:8080

5. KUBE-PROXY (iptables):
   → Packet to 10.96.1.50:8080 (ClusterIP of api-svc)
   → iptables DNAT: rewrites destination to 10.244.2.3:8080 (pod)

6. ROUTING:
   → Source pod is on node-1, destination pod is on node-2
   → Node-1 routes packet through overlay (VXLAN) or VPC routing to node-2

7. POD (10.244.2.3):
   → Container receives HTTP request on port 8080
   → Processes, returns response

8. RESPONSE travels back the same path
```

```bash
# Debug each layer:

# Layer 2 (DNS): what IP does the hostname resolve to?
dig myapp.example.com

# Layer 3 (Service): does the service have endpoints?
kubectl get endpoints api-svc -n production

# Layer 4 (Pod): is the pod receiving traffic?
kubectl exec -it <pod> -- netstat -tlnp

# Layer 5 (App): is the app responding?
kubectl exec -it <debug-pod> -- curl http://api-svc:8080/health

# Full packet trace with tcpdump (needs NET_ADMIN capability or debug container)
kubectl debug -it <pod> --image=nicolaka/netshoot -- tcpdump -i eth0 port 8080
```

---

## Service mesh basics (Istio / Linkerd)

A service mesh adds a **sidecar proxy** (Envoy in Istio, linkerd-proxy in Linkerd) to every pod. All traffic goes through the proxy.

```
Without mesh:                With mesh:
pod-a → pod-b               pod-a → [envoy sidecar] → [envoy sidecar] → pod-b
                                         (mTLS)
```

### What you get

| Feature | Without mesh | With mesh |
|---|---|---|
| Encryption | You implement TLS | Automatic mTLS pod-to-pod |
| Traffic split | Ingress only | Any service, any percent |
| Circuit breaking | App code | Config in mesh |
| Retries | App code | Automatic |
| Observability | Manual instrumentation | Golden signals for every service |
| Authorization | NetworkPolicy (IP-based) | Identity-based (SPIFFE/mTLS) |

### When to use

Use a service mesh when you need:
- Mutual TLS between all internal services (compliance requirement)
- Fine-grained traffic splitting for canary deployments
- Detailed per-service metrics without code changes

**Cost:** Every pod gets a sidecar, adding ~50MB RAM and latency per hop. For most apps the overhead is acceptable. For very latency-sensitive services, evaluate carefully.

**Real-life at Salesforce:** Falcon injects Istio sidecars automatically. The `istio-injection: enabled` label on a namespace means every pod in it gets an Envoy sidecar injected at creation time.

---

## Troubleshooting network issues — decision tree

```
Pod can't reach another service?
│
├─ Can it reach by IP?  →  No  →  Check NetworkPolicy (deny-all blocking egress?)
│                                  Check if pods are on different nodes (CNI issue?)
│                                  Run: kubectl exec pod -- ping <pod-ip>
│
├─ Can it reach by IP but not by name?
│  → DNS issue
│  → Check: kubectl exec pod -- nslookup api-svc
│  → Check: cat /etc/resolv.conf inside pod
│  → Check CoreDNS pods: kubectl get pods -n kube-system
│
└─ Can it reach the service but getting 503?
   → Service has no endpoints
   → Check: kubectl get endpoints api-svc
   → Labels mismatch between Service selector and pod labels?
   → Readiness probe failing?
   → Run: kubectl describe service api-svc
```

```bash
# The netshoot debugging pod — has all networking tools
kubectl run debug --image=nicolaka/netshoot --rm -it -- bash
# Inside: curl, dig, nslookup, tcpdump, netstat, ss, ip, traceroute all available

# Test from inside the cluster without deploying anything
kubectl run curl-test --image=curlimages/curl --rm -it -- \
  curl -v http://api-svc.production.svc.cluster.local:8080/health

# Check if NetworkPolicy is blocking
kubectl describe networkpolicy -n production

# See all endpoints (which pods are behind which services)
kubectl get endpoints -n production
```

---

## Interview questions

**Q: What is the difference between ClusterIP, NodePort, and LoadBalancer?**
ClusterIP is only accessible inside the cluster — it's the virtual IP kube-proxy creates for pod-to-pod. NodePort opens a port on every node that forwards to the ClusterIP. LoadBalancer provisions a cloud load balancer that forwards to NodePort. They are layers on top of each other.

**Q: How does a pod resolve a service DNS name?**
Every pod has `/etc/resolv.conf` pointing to CoreDNS (the cluster DNS). When a pod calls `api-svc`, the OS appends the search domain: `api-svc.default.svc.cluster.local`. CoreDNS watches the K8s API and returns the ClusterIP for that service name.

**Q: What is kube-proxy and what does it actually do?**
kube-proxy runs on every node and programs iptables (or IPVS) rules. When a pod sends a packet to a ClusterIP, iptables intercepts it and rewrites (DNAT) the destination to a real pod IP. kube-proxy doesn't proxy actual traffic — the kernel does the routing via iptables rules.

**Q: What is a CNI plugin and why do you need one?**
K8s defines the pod networking model (every pod has a unique IP, pods can reach each other without NAT) but doesn't implement it. The CNI plugin is the implementation. In EKS, AWS VPC CNI assigns real VPC IPs to pods. Calico or Cilium handle routing between nodes in other environments.

**Q: How does NetworkPolicy work and what is the AND vs OR selector trap?**
NetworkPolicy uses iptables/eBPF rules managed by the CNI. It's additive — if no policy selects a pod, all traffic is allowed. Once one policy selects a pod, only explicitly allowed traffic passes. The AND/OR trap: multiple selectors in the **same** `from` list entry are AND (both must match). Separate list entries are OR (either matches).

**Q: What is a service mesh and when would you use it over NetworkPolicy?**
NetworkPolicy is IP-based — it allows/blocks based on pod labels (which map to IPs). A service mesh uses mTLS with SPIFFE identities — each pod has a cryptographic identity. With a mesh you can enforce "only pods with identity X can call service Y" regardless of IP. Use a mesh when you need mTLS everywhere, fine-grained traffic control, or detailed observability without changing app code.

---

## My notes
<!-- Write what you observed after running the examples -->
