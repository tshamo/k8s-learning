# 14 - Ingress: Create, Update, and Manage Rules

How to actually work with Ingress day-to-day — not just what it is, but how to create it, change it, debug it, and manage TLS.

---

## Prerequisites: Install an Ingress Controller

An Ingress resource without a controller does nothing. Install one first.

### Local (kind)
```bash
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/main/deploy/static/provider/kind/deploy.yaml

# Wait for it to be ready
kubectl wait --namespace ingress-nginx \
  --for=condition=ready pod \
  --selector=app.kubernetes.io/component=controller \
  --timeout=90s

# Verify
kubectl get pods -n ingress-nginx
```

### EKS (AWS Load Balancer Controller)
```bash
# The controller is installed via Helm (usually by your platform team)
helm repo add eks https://aws.github.io/eks-charts
helm install aws-load-balancer-controller eks/aws-load-balancer-controller \
  -n kube-system \
  --set clusterName=my-cluster \
  --set serviceAccount.create=false \
  --set serviceAccount.name=aws-load-balancer-controller
```

---

## Create a basic Ingress

### Step 1 — Have a Service to route to

```yaml
# api-service.yaml
apiVersion: v1
kind: Service
metadata:
  name: api-svc
  namespace: production
spec:
  selector:
    app: api
  ports:
  - port: 8080
    targetPort: 8080
---
apiVersion: v1
kind: Service
metadata:
  name: frontend-svc
  namespace: production
spec:
  selector:
    app: frontend
  ports:
  - port: 80
    targetPort: 3000
```

### Step 2 — Create the Ingress

```yaml
# ingress.yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: myapp-ingress
  namespace: production
  annotations:
    nginx.ingress.kubernetes.io/rewrite-target: /
spec:
  ingressClassName: nginx          # which controller handles this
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

```bash
kubectl apply -f ingress.yaml
kubectl get ingress -n production
# NAME             CLASS   HOSTS               ADDRESS          PORTS   AGE
# myapp-ingress    nginx   myapp.example.com   192.168.1.100   80      5s
```

---

## pathType — exact vs prefix vs ImplementationSpecific

```yaml
# Prefix: /api matches /api, /api/users, /api/v2/orders
- path: /api
  pathType: Prefix

# Exact: /api matches ONLY /api — not /api/users
- path: /api
  pathType: Exact

# ImplementationSpecific: regex or controller-specific rules
- path: /api(/|$)(.*)
  pathType: ImplementationSpecific
```

**Common mistake:** Using `Exact` when you want `Prefix`. `/api` Exact won't match `/api/users`.

---

## Add a new route (update an existing Ingress)

### Option 1 — Edit the file and re-apply

```yaml
# Add a new path to the existing ingress.yaml
      paths:
      - path: /api
        pathType: Prefix
        backend:
          service:
            name: api-svc
            port:
              number: 8080
      - path: /admin          # ← new route
        pathType: Prefix
        backend:
          service:
            name: admin-svc
            port:
              number: 9000
      - path: /
        pathType: Prefix
        backend:
          service:
            name: frontend-svc
            port:
              number: 80
```

```bash
kubectl apply -f ingress.yaml     # K8s diffs and applies only the change
```

### Option 2 — Patch directly without editing the file

```bash
# Add a new path using JSON patch
kubectl patch ingress myapp-ingress -n production \
  --type=json \
  -p='[{
    "op": "add",
    "path": "/spec/rules/0/http/paths/-",
    "value": {
      "path": "/admin",
      "pathType": "Prefix",
      "backend": {
        "service": {
          "name": "admin-svc",
          "port": {"number": 9000}
        }
      }
    }
  }]'
```

### Option 3 — Edit live (quick interactive change)

```bash
kubectl edit ingress myapp-ingress -n production
# Opens the resource in $EDITOR — save to apply immediately
# Good for quick fixes, bad for production (bypasses version control)
```

---

## Add a second hostname

```yaml
spec:
  ingressClassName: nginx
  rules:
  - host: myapp.example.com         # existing
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            name: frontend-svc
            port:
              number: 80

  - host: api.example.com           # new hostname
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            name: api-svc
            port:
              number: 8080
```

```bash
kubectl apply -f ingress.yaml
kubectl get ingress myapp-ingress -n production
# ADDRESS column shows both hosts once DNS is pointed correctly
```

---

## Add TLS (HTTPS)

### Step 1 — Create a TLS secret

```bash
# Option A: self-signed (for testing)
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout tls.key \
  -out tls.crt \
  -subj "/CN=myapp.example.com"

kubectl create secret tls myapp-tls \
  --cert=tls.crt \
  --key=tls.key \
  -n production

# Option B: from cert-manager (production — auto-renews Let's Encrypt certs)
# cert-manager creates the secret automatically when you add the annotation
```

### Step 2 — Reference the secret in Ingress

```yaml
spec:
  ingressClassName: nginx
  tls:
  - hosts:
    - myapp.example.com
    secretName: myapp-tls       # must be in same namespace as Ingress
  rules:
  - host: myapp.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            name: frontend-svc
            port:
              number: 80
```

```bash
kubectl apply -f ingress.yaml
kubectl get ingress myapp-ingress -n production
# PORTS column now shows: 80, 443
```

### Force HTTPS redirect

```yaml
metadata:
  annotations:
    nginx.ingress.kubernetes.io/ssl-redirect: "true"    # nginx
    # or for AWS ALB:
    # alb.ingress.kubernetes.io/ssl-redirect: "443"
```

---

## cert-manager — automatic TLS certificates

cert-manager watches Ingress resources and automatically requests Let's Encrypt certs.

```bash
# Install cert-manager
kubectl apply -f https://github.com/cert-manager/cert-manager/releases/latest/download/cert-manager.yaml

# Create a ClusterIssuer (one time)
kubectl apply -f - <<EOF
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata:
  name: letsencrypt-prod
spec:
  acme:
    server: https://acme-v02.api.letsencrypt.org/directory
    email: your-email@example.com
    privateKeySecretRef:
      name: letsencrypt-prod
    solvers:
    - http01:
        ingress:
          class: nginx
EOF
```

Now add one annotation to your Ingress — cert-manager does the rest:

```yaml
metadata:
  annotations:
    cert-manager.io/cluster-issuer: letsencrypt-prod    # ← this is all you need
spec:
  tls:
  - hosts:
    - myapp.example.com
    secretName: myapp-tls      # cert-manager will create/renew this secret
```

```bash
# Check certificate status
kubectl get certificate -n production
kubectl describe certificate myapp-tls -n production
```

---

## Common annotations (nginx vs AWS ALB)

### nginx-ingress

```yaml
metadata:
  annotations:
    # Redirect HTTP → HTTPS
    nginx.ingress.kubernetes.io/ssl-redirect: "true"

    # Rewrite URL path before sending to backend
    # /api/users → /users (strips the /api prefix)
    nginx.ingress.kubernetes.io/rewrite-target: /$2
    # with path: /api(/|$)(.*)  pathType: ImplementationSpecific

    # Rate limiting
    nginx.ingress.kubernetes.io/limit-rps: "10"

    # Increase timeout (for slow backends)
    nginx.ingress.kubernetes.io/proxy-read-timeout: "300"

    # Enable CORS
    nginx.ingress.kubernetes.io/enable-cors: "true"

    # Custom backend for 404/503
    nginx.ingress.kubernetes.io/default-backend: default-backend-svc

    # Whitelist IPs
    nginx.ingress.kubernetes.io/whitelist-source-range: "10.0.0.0/8"
```

### AWS ALB (EKS)

```yaml
metadata:
  annotations:
    # Required — tells the controller to use ALB
    kubernetes.io/ingress.class: alb

    # Internet-facing or internal
    alb.ingress.kubernetes.io/scheme: internet-facing

    # Target type: ip = directly to pod IPs (recommended); instance = via NodePort
    alb.ingress.kubernetes.io/target-type: ip

    # TLS certificate ARN from ACM
    alb.ingress.kubernetes.io/certificate-arn: arn:aws:acm:us-east-1:123456789:certificate/abc123

    # Redirect HTTP to HTTPS
    alb.ingress.kubernetes.io/ssl-redirect: "443"

    # Health check path
    alb.ingress.kubernetes.io/healthcheck-path: /health/ready

    # Subnets to place the ALB in
    alb.ingress.kubernetes.io/subnets: subnet-abc123,subnet-def456

    # Security groups
    alb.ingress.kubernetes.io/security-groups: sg-abc123
```

---

## Remove a route from an Ingress

Edit the file, delete the path entry, re-apply:

```bash
kubectl apply -f ingress.yaml    # K8s removes the route

# Or delete the entire Ingress
kubectl delete ingress myapp-ingress -n production
```

---

## Debug Ingress

```bash
# 1. See what Ingress exists and its address
kubectl get ingress -n production
kubectl get ingress myapp-ingress -n production -o yaml    # full spec

# 2. Check events (why is there no address? why is TLS not working?)
kubectl describe ingress myapp-ingress -n production

# 3. Check the Ingress Controller logs
kubectl logs -n ingress-nginx -l app.kubernetes.io/component=controller --tail=50
# For ALB controller:
kubectl logs -n kube-system -l app.kubernetes.io/name=aws-load-balancer-controller

# 4. Test from inside the cluster (bypass DNS/LB issues)
kubectl run curl-test --image=curlimages/curl --rm -it -- \
  curl -H "Host: myapp.example.com" http://<ingress-controller-cluster-ip>/api/users

# 5. Check if backend service has endpoints
kubectl get endpoints api-svc -n production
# Empty endpoints = pods not ready or selector mismatch
```

### Common Ingress failures

| Symptom | Check |
|---|---|
| Ingress has no ADDRESS | Controller not installed, or wrong `ingressClassName` |
| 404 from Ingress | Path not matched — check pathType (Prefix vs Exact) |
| 503 from Ingress | Backend service has no endpoints — check pod readiness |
| TLS certificate not working | Check `kubectl get certificate` and `kubectl describe certificate` |
| Redirect loop (HTTP → HTTPS → HTTP) | App behind proxy returns HTTP, but Ingress sends HTTPS — set `X-Forwarded-Proto` header handling in app |
| ALB not created in EKS | IAM permissions missing on ALB controller ServiceAccount (IRSA) |

---

## Interview questions

**Q: What is the difference between an Ingress and an Ingress Controller?**
An Ingress is a K8s API object — just rules (host X routes to service Y). The Ingress Controller is a pod running in the cluster that reads those rules and implements them. Without a controller, an Ingress resource does nothing. nginx-ingress runs nginx; AWS ALB Controller creates real ALBs.

**Q: How would you add a new route to an existing Ingress without downtime?**
Edit the Ingress YAML to add the new path and `kubectl apply`. K8s patches only the changed fields — no restart, no downtime. The Ingress Controller picks up the change within seconds and updates its routing config.

**Q: How do you handle TLS in Kubernetes Ingress?**
Create a TLS secret with the cert and key, reference it in `spec.tls` with the hostname and secret name. In production, use cert-manager with a Let's Encrypt ClusterIssuer — add one annotation to the Ingress and cert-manager handles issuance and auto-renewal.

**Q: What is `pathType: Prefix` vs `pathType: Exact`?**
`Prefix` matches the path and any sub-path — `/api` matches `/api`, `/api/users`, `/api/v2`. `Exact` matches only that exact path — `/api` does not match `/api/users`. Most real-world routing uses `Prefix`.

---

## My notes
<!-- Write what you observed after running the examples -->
