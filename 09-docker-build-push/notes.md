# 09 - Build an Image, Push to Registry, Deploy to K8s

## The full real-life flow

```
  Write code
      │
  docker build     ← create image locally
      │
  docker push      ← upload to registry (ECR, Docker Hub, GCR)
      │
  kubectl apply    ← K8s pulls image from registry and runs it
```

This is exactly what happens in your CI/CD pipeline at Salesforce:
developer pushes code → pipeline builds image → pushes to sfci registry → Helm chart deploys new image to K8s.

---

## Step 1 — Write a simple app

Create a minimal Python Flask app to containerize:

**`app.py`**
```python
from flask import Flask, jsonify
import os

app = Flask(__name__)

@app.route("/")
def hello():
    return jsonify({
        "message": "Hello from K8s",
        "env": os.environ.get("APP_ENV", "unknown"),
        "version": os.environ.get("APP_VERSION", "1.0")
    })

@app.route("/health/ready")
def ready():
    return jsonify({"status": "ready"}), 200

@app.route("/health/live")
def live():
    return jsonify({"status": "alive"}), 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8081)
```

**`requirements.txt`**
```
flask==3.0.0
```

---

## Step 2 — Write a Dockerfile

**`Dockerfile`**
```dockerfile
# Stage 1: build dependencies
FROM python:3.11-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# Stage 2: runtime image (smaller — no build tools)
FROM python:3.11-slim
WORKDIR /app

# Security: run as non-root
RUN adduser --disabled-password --gecos '' appuser
USER appuser

# Copy installed packages from builder
COPY --from=builder /install /usr/local
COPY app.py .

EXPOSE 8081
CMD ["python", "app.py"]
```

### Why multi-stage?
- Builder stage installs dependencies (has pip, build tools).
- Final stage copies only the installed packages — no pip, no build tools, smaller attack surface.
- Result: image is often 3-5x smaller.

---

## Step 3 — Build the image

```bash
# Build for your local machine
docker build -t myapp:1.0 .

# Build for a specific platform (important for M1/M2 Mac deploying to Linux K8s)
docker build --platform=linux/amd64 -t myapp:1.0 .

# Verify it works locally
docker run -p 8081:8081 -e APP_ENV=local myapp:1.0
curl http://localhost:8081/
curl http://localhost:8081/health/ready
```

---

## Step 4 — Push to a registry

### Option A: Docker Hub (simplest for learning)
```bash
# Login
docker login

# Tag the image with your Docker Hub username
docker tag myapp:1.0 taulantshamo146/myapp:1.0

# Push
docker push taulantshamo146/myapp:1.0
```

### Option B: AWS ECR (what you use at Salesforce / AWS environments)
```bash
# Login to ECR
aws ecr get-login-password --region us-east-1 | \
  docker login --username AWS --password-stdin \
  123456789.dkr.ecr.us-east-1.amazonaws.com

# Create the repo (one time)
aws ecr create-repository --repository-name myapp --region us-east-1

# Tag with ECR URL
docker tag myapp:1.0 123456789.dkr.ecr.us-east-1.amazonaws.com/myapp:1.0

# Push
docker push 123456789.dkr.ecr.us-east-1.amazonaws.com/myapp:1.0
```

### Option C: Local registry with kind (best for learning without cloud)
```bash
# Create a local registry + kind cluster wired together
cat <<EOF | kind create cluster --config=-
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
containerdConfigPatches:
- |-
  [plugins."io.containerd.grpc.v1.cri".registry.mirrors."localhost:5001"]
    endpoint = ["http://kind-registry:5001"]
EOF

# Start a local registry
docker run -d --restart=always -p 5001:5000 --name kind-registry registry:2
docker network connect kind kind-registry

# Push to local registry
docker tag myapp:1.0 localhost:5001/myapp:1.0
docker push localhost:5001/myapp:1.0
```

---

## Step 5 — Deploy to K8s using your image

```yaml
# deployment-myapp.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: myapp
spec:
  replicas: 2
  selector:
    matchLabels:
      app: myapp
  template:
    metadata:
      labels:
        app: myapp
    spec:
      containers:
      - name: myapp
        image: localhost:5001/myapp:1.0   # or your ECR/DockerHub URL
        ports:
        - containerPort: 8081
        env:
        - name: APP_ENV
          value: "production"
        - name: APP_VERSION
          value: "1.0"
        readinessProbe:
          httpGet:
            path: /health/ready
            port: 8081
          initialDelaySeconds: 5
          periodSeconds: 5
        livenessProbe:
          httpGet:
            path: /health/live
            port: 8081
          initialDelaySeconds: 10
          periodSeconds: 10
        resources:
          requests:
            memory: "64Mi"
            cpu: "100m"
          limits:
            memory: "128Mi"
            cpu: "200m"
---
apiVersion: v1
kind: Service
metadata:
  name: myapp
spec:
  selector:
    app: myapp
  ports:
  - port: 80
    targetPort: 8081
```

```bash
kubectl apply -f deployment-myapp.yaml
kubectl get pods
kubectl logs <pod-name>

# Port-forward to test locally
kubectl port-forward svc/myapp 8080:80
curl http://localhost:8080/
```

---

## Step 6 — Deploy a new version (rolling update)

```bash
# Build and push new version
docker build --platform=linux/amd64 -t taulantshamo146/myapp:1.1 .
docker push taulantshamo146/myapp:1.1

# Update the image in K8s
kubectl set image deployment/myapp myapp=taulantshamo146/myapp:1.1

# Watch the rolling update
kubectl rollout status deployment/myapp

# If something is wrong, roll back instantly
kubectl rollout undo deployment/myapp

# Check history
kubectl rollout history deployment/myapp
```

---

## Real-life patterns (what CI/CD pipelines do)

```bash
# 1. Use git commit SHA as the image tag — fully traceable
GIT_SHA=$(git rev-parse --short HEAD)
docker build -t taulantshamo146/myapp:${GIT_SHA} .
docker push taulantshamo146/myapp:${GIT_SHA}

# 2. Update K8s deployment with the new SHA
kubectl set image deployment/myapp myapp=taulantshamo146/myapp:${GIT_SHA}

# 3. Verify rollout succeeded
kubectl rollout status deployment/myapp --timeout=5m
```

At Salesforce this is exactly what happens: every merge to master triggers a build, the image is tagged with the commit SHA, pushed to sfci registry, and the Helm chart deploys it to the cluster with that tag.

---

## Troubleshooting image issues

```bash
# Pod stuck in ImagePullBackOff?
kubectl describe pod <pod>     # check Events — exact pull error

# Common causes:
# 1. Wrong image name/tag
# 2. Registry requires auth — check imagePullSecret
# 3. Network policy blocking registry access

# For private registries, create an imagePullSecret:
kubectl create secret docker-registry regcred \
  --docker-server=<registry-url> \
  --docker-username=<username> \
  --docker-password=<password>

# Reference it in the deployment:
spec:
  imagePullSecrets:
  - name: regcred
```

---

## Interview questions this section covers

**Q: How do you do a zero-downtime deployment?**
Build new image with new tag (never reuse a tag — it breaks reproducibility), push to registry, `kubectl set image` or update Helm values, K8s does a rolling update with `maxUnavailable=0`.

**Q: How do you roll back a bad deployment?**
`kubectl rollout undo deployment/<name>` — instantly switches back to previous ReplicaSet. Or `kubectl rollout undo --to-revision=2` for a specific version.

**Q: Why not use the `latest` tag?**
Non-deterministic — different nodes may pull different images. No traceability — you can't tell what code is running. Can't roll back — `latest` is overwritten on each build. Use commit SHA or semantic version.

**Q: What is a multi-stage Docker build and why use it?**
Split build (compile/install dependencies) and runtime stages. Final image only contains what the app needs to run — no compilers, no pip, no build tools. Smaller image = faster pulls, smaller attack surface.

---

## My notes
<!-- Write what you observed -->
