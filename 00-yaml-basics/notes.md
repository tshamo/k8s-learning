# 00 - How to Read Kubernetes YAML

Start here before touching any other section.
Every K8s file follows the same structure. Once you understand it, all YAML becomes readable.

---

## Every K8s YAML has the same 4 top-level fields

```yaml
apiVersion: apps/v1     # which K8s API handles this resource
kind: Deployment        # what type of object you are creating
metadata:               # name, namespace, labels for this object
  name: nginx
spec:                   # what you want — the desired state
  ...
```

That is it. Four fields. Everything else lives inside `spec`.

---

## How to read a Deployment YAML line by line

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: nginx           # the Deployment is called "nginx"
  labels:
    app: nginx          # label on the Deployment itself (not the pods)

spec:
  replicas: 2           # "I want 2 pods running at all times"

  selector:
    matchLabels:
      app: nginx        # "I own pods that have this label"
                        # THIS MUST MATCH template.metadata.labels below

  template:             # blueprint for every pod this Deployment creates
    metadata:
      labels:
        app: nginx      # every pod gets this label — MUST match selector above
    spec:
      containers:
      - name: nginx     # name of the container inside the pod
        image: nginx:1.25  # what Docker image to run
        ports:
        - containerPort: 80  # container listens on port 80
        resources:
          requests:
            memory: "64Mi"   # reserve 64MB on the node for scheduling
            cpu: "100m"      # reserve 0.1 CPU (100 millicores)
          limits:
            memory: "128Mi"  # hard cap — exceed this = pod is OOMKilled
            cpu: "200m"      # soft cap — CPU is throttled, not killed
```

### The critical rule
```
selector.matchLabels.app: nginx
        MUST EQUAL
template.metadata.labels.app: nginx
```
If they do not match, the Deployment cannot find or manage its own pods.

---

## How to read a Service YAML

```yaml
apiVersion: v1
kind: Service
metadata:
  name: nginx           # Service DNS: nginx.default.svc.cluster.local

spec:
  selector:
    app: nginx          # "send traffic to pods with this label"
                        # connects to Deployment template.metadata.labels

  ports:
  - port: 80            # port THIS SERVICE listens on
    targetPort: 80      # port on the POD to forward traffic to

  type: ClusterIP       # only reachable inside the cluster
```

---

## How the three objects connect visually

```
┌──────────────────────────────────────────────┐
│  DEPLOYMENT                                  │
│  name: nginx                                 │
│  replicas: 2                                 │
│                                              │
│  selector ──► app: nginx ─────────────┐     │
│                                       │     │
│  template:                            │     │
│    labels ──► app: nginx ◄────────────┘     │
│    containers:                              │
│      image: nginx:1.25                      │
│      containerPort: 80 ──────────────┐      │
└──────────────────────────────────────│──────┘
                                       │
┌──────────────────────────────────────│──────┐
│  SERVICE                             │      │
│  name: nginx                         │      │
│                                      │      │
│  selector ──► app: nginx (finds pods above) │
│  port: 80                            │      │
│  targetPort: 80 ◄────────────────────┘      │
└─────────────────────────────────────────────┘
           ↓
  DNS: nginx.default.svc.cluster.local:80
  Any pod inside the cluster can call: http://nginx
```

---

## The three questions to ask about any YAML file

**1. What kind of object is this?**
```yaml
kind: Deployment    # manages pods
kind: Service       # routes traffic to pods
kind: Pod           # a single workload (rarely used directly)
kind: Ingress       # HTTP routing rules
kind: ConfigMap     # non-sensitive config
kind: Secret        # sensitive config (passwords, tokens)
```

**2. What is it called and where does it live?**
```yaml
metadata:
  name: nginx           # object name — used in kubectl commands
  namespace: default    # which namespace (default if not set)
  labels:               # optional key-value tags for filtering
    app: nginx
    env: production
```

**3. What does the spec want?**
```yaml
spec:                   # Deployment: replicas + selector + pod template
spec:                   # Service: selector + ports + type
spec:                   # Pod: containers + volumes
```

---

## The `---` separator — multiple objects in one file

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: nginx
spec:
  ...

---                     # separator — new object starts here

apiVersion: v1
kind: Service
metadata:
  name: nginx
spec:
  ...
```

`kubectl apply -f file.yaml` creates both objects at once.

---

## YAML indentation rules

YAML uses spaces (not tabs) for nesting. The indent level defines the hierarchy.

```yaml
spec:               # level 1
  replicas: 2       # level 2 — belongs to spec
  template:         # level 2 — belongs to spec
    metadata:       # level 3 — belongs to template
      labels:       # level 4 — belongs to metadata
        app: nginx  # level 5 — belongs to labels
```

Common mistake: mixing tabs and spaces = YAML parse error.

Lists use `-`:
```yaml
containers:         # this is a map key
- name: nginx       # this is the first item in a list
  image: nginx:1.25
- name: sidecar     # this is the second item in the list
  image: busybox
```

---

## requests vs limits explained simply

```
requests = what you ask for at scheduling time
           scheduler uses this to find a node with enough room

limits   = the hard enforcement at runtime
           memory: pod is killed if it exceeds this (OOMKilled)
           cpu:    pod is throttled if it exceeds this (not killed)
```

Rule of thumb:
- Always set requests — without them the scheduler is flying blind
- Set memory limits carefully — too low and your pod dies under load
- CPU limits are optional — throttling is less harmful than killing

---

## Run this to see the connection live

```bash
cd /Users/taulant.shamo/repos/k8s-learning

kubectl apply -f 01-basics/nginx-deployment.yaml
kubectl apply -f 01-basics/service.yaml

# See all objects and how they connect
kubectl get deployment nginx
kubectl get replicaset
kubectl get pods --show-labels       # see the app=nginx label on every pod
kubectl get service nginx
kubectl get endpoints nginx          # pod IPs that matched the Service selector
```

The `--show-labels` output is the key thing to observe.
The label on the pod, the Deployment selector, and the Service selector all say
`app=nginx` — that is the thread connecting all three objects.

---

## My notes
<!-- Write your own observations here -->
