# 23 - Admission Controllers

Admission controllers are the gatekeepers of the Kubernetes API. Every create/update request passes through them before being written to etcd. They can validate, mutate, or reject objects. This is where you enforce policy, inject sidecars, set defaults, and prevent misconfigurations.

---

## Request lifecycle

```
kubectl apply -f pod.yaml
         │
         ▼
  kube-apiserver
         │
    Authentication  (who are you?)
         │
    Authorization   (RBAC — are you allowed?)
         │
    Admission Controllers
         │
    ┌────┴──────────────────────────────────────────┐
    │  Mutating Admission Webhooks                   │
    │  (can modify the object — add fields, inject)  │
    └────┬──────────────────────────────────────────┘
         │
    ┌────┴──────────────────────────────────────────┐
    │  Object Schema Validation                      │
    └────┬──────────────────────────────────────────┘
         │
    ┌────┴──────────────────────────────────────────┐
    │  Validating Admission Webhooks                 │
    │  (can ONLY approve or reject — no modification)│
    └────┬──────────────────────────────────────────┘
         │
    Written to etcd
```

Mutating runs first (so validators see the final mutated object). Webhooks run in parallel within each phase.

---

## Built-in admission controllers

These run inside the API server. You don't configure webhooks for them.

| Controller | What it does |
|---|---|
| `NamespaceLifecycle` | Rejects resources in terminating namespaces |
| `LimitRanger` | Enforces LimitRange defaults and limits |
| `ResourceQuota` | Enforces ResourceQuota (can't exceed namespace budget) |
| `ServiceAccount` | Auto-assigns default SA to pods |
| `NodeRestriction` | Prevents kubelets from modifying objects they don't own |
| `PodSecurity` | Enforces Pod Security Standards (since 1.25) |
| `MutatingAdmissionWebhook` | Calls external mutating webhooks |
| `ValidatingAdmissionWebhook` | Calls external validating webhooks |

---

## Pod Security Standards (PSS)

PSS replaced Pod Security Policy (PSP) in K8s 1.25. Three levels:

| Level | What's allowed |
|---|---|
| `privileged` | Everything — no restrictions |
| `baseline` | Most workloads. No host networking, no privileged containers, no hostPath for sensitive dirs |
| `restricted` | Hardened. Must be non-root, no privilege escalation, seccomp required |

```yaml
# Label a namespace to enforce PSS
apiVersion: v1
kind: Namespace
metadata:
  name: production
  labels:
    pod-security.kubernetes.io/enforce: restricted     # reject non-compliant pods
    pod-security.kubernetes.io/warn: restricted        # warn but don't reject
    pod-security.kubernetes.io/audit: restricted       # log violations
```

```yaml
# A pod that passes restricted profile:
spec:
  securityContext:
    runAsNonRoot: true
    runAsUser: 1000
    seccompProfile:
      type: RuntimeDefault
  containers:
  - name: app
    image: myapp:v1
    securityContext:
      allowPrivilegeEscalation: false
      readOnlyRootFilesystem: true
      capabilities:
        drop: ["ALL"]
```

---

## LimitRange — default requests/limits

If a pod doesn't specify resource requests, the scheduler can't place it properly. LimitRange sets defaults.

```yaml
apiVersion: v1
kind: LimitRange
metadata:
  name: default-limits
  namespace: production
spec:
  limits:
  - type: Container
    default:              # applied if container has no limits
      cpu: 500m
      memory: 512Mi
    defaultRequest:       # applied if container has no requests
      cpu: 100m
      memory: 128Mi
    max:                  # hard ceiling — exceeding this is rejected
      cpu: 4
      memory: 4Gi
    min:                  # floor
      cpu: 50m
      memory: 64Mi
```

---

## ResourceQuota — namespace budget

```yaml
apiVersion: v1
kind: ResourceQuota
metadata:
  name: production-quota
  namespace: production
spec:
  hard:
    requests.cpu: "20"          # total CPU requests across all pods
    requests.memory: 40Gi
    limits.cpu: "40"
    limits.memory: 80Gi
    pods: "100"                 # max number of pods
    services: "20"
    persistentvolumeclaims: "30"
    secrets: "50"
    configmaps: "50"
    count/deployments.apps: "20"
```

```bash
# Check quota usage
kubectl describe resourcequota -n production
```

---

## Validating Admission Webhook

A webhook is an HTTPS server you run. K8s sends it a JSON review request; your server returns allow/deny.

### The webhook flow

```
1. User: kubectl apply -f pod.yaml
2. API server sends AdmissionReview to your webhook URL
3. Your server evaluates the object
4. Returns: allowed=true or allowed=false + message
```

### Webhook registration

```yaml
apiVersion: admissionregistration.k8s.io/v1
kind: ValidatingWebhookConfiguration
metadata:
  name: pod-policy
webhooks:
- name: pod-policy.example.com
  admissionReviewVersions: ["v1"]
  clientConfig:
    service:
      name: webhook-server
      namespace: admission-control
      path: /validate-pod
    caBundle: <base64-encoded-CA>   # trust this CA to verify the webhook server TLS
  rules:
  - apiGroups: [""]
    apiVersions: ["v1"]
    operations: ["CREATE", "UPDATE"]
    resources: ["pods"]
    scope: "Namespaced"
  namespaceSelector:
    matchLabels:
      admission-control: enabled
  failurePolicy: Fail              # Fail | Ignore (what happens if webhook is unreachable)
  timeoutSeconds: 5
  sideEffects: None
```

### Webhook server (Python example)

```python
from flask import Flask, request, jsonify
import base64

app = Flask(__name__)

@app.route('/validate-pod', methods=['POST'])
def validate_pod():
    review = request.json
    pod = review['request']['object']
    
    # Policy: require resource limits on all containers
    violations = []
    for container in pod['spec']['containers']:
        if 'limits' not in container.get('resources', {}):
            violations.append(f"Container '{container['name']}' has no resource limits")
    
    if violations:
        return jsonify({
            "apiVersion": "admission.k8s.io/v1",
            "kind": "AdmissionReview",
            "response": {
                "uid": review['request']['uid'],
                "allowed": False,
                "status": {
                    "code": 422,
                    "message": "; ".join(violations)
                }
            }
        })
    
    return jsonify({
        "apiVersion": "admission.k8s.io/v1",
        "kind": "AdmissionReview",
        "response": {
            "uid": review['request']['uid'],
            "allowed": True
        }
    })
```

---

## Mutating Admission Webhook

Mutating webhooks return a JSON Patch that modifies the object before it's saved.

```yaml
apiVersion: admissionregistration.k8s.io/v1
kind: MutatingWebhookConfiguration
metadata:
  name: pod-defaults
webhooks:
- name: pod-defaults.example.com
  admissionReviewVersions: ["v1"]
  clientConfig:
    service:
      name: webhook-server
      namespace: admission-control
      path: /mutate-pod
    caBundle: <base64-encoded-CA>
  rules:
  - operations: ["CREATE"]
    resources: ["pods"]
  sideEffects: None
```

```python
import json, base64

@app.route('/mutate-pod', methods=['POST'])
def mutate_pod():
    review = request.json
    pod = review['request']['object']
    
    patches = []
    
    # Add default label if missing
    if 'labels' not in pod['metadata']:
        patches.append({"op": "add", "path": "/metadata/labels", "value": {}})
    
    if 'managed-by' not in pod['metadata'].get('labels', {}):
        patches.append({
            "op": "add",
            "path": "/metadata/labels/managed-by",
            "value": "platform-team"
        })
    
    # Inject default securityContext if missing
    if 'securityContext' not in pod['spec']:
        patches.append({
            "op": "add",
            "path": "/spec/securityContext",
            "value": {"runAsNonRoot": True, "runAsUser": 1000}
        })
    
    patch_bytes = base64.b64encode(json.dumps(patches).encode()).decode()
    
    return jsonify({
        "apiVersion": "admission.k8s.io/v1",
        "kind": "AdmissionReview",
        "response": {
            "uid": review['request']['uid'],
            "allowed": True,
            "patchType": "JSONPatch",
            "patch": patch_bytes
        }
    })
```

---

## OPA / Gatekeeper — policy as code

Writing and operating custom webhook servers is complex. OPA Gatekeeper provides a policy framework using Rego language — you write policies, Gatekeeper handles the webhook infrastructure.

### Install

```bash
helm repo add gatekeeper https://open-policy-agent.github.io/gatekeeper/charts
helm install gatekeeper gatekeeper/gatekeeper --namespace gatekeeper-system --create-namespace
```

### ConstraintTemplate — define a policy type

```yaml
apiVersion: templates.gatekeeper.sh/v1
kind: ConstraintTemplate
metadata:
  name: k8srequiredlabels
spec:
  crd:
    spec:
      names:
        kind: K8sRequiredLabels
      validation:
        openAPIV3Schema:
          type: object
          properties:
            labels:
              type: array
              items:
                type: string
  targets:
  - target: admission.k8s.gatekeeper.sh
    rego: |
      package k8srequiredlabels
      
      violation[{"msg": msg}] {
        provided := {label | input.review.object.metadata.labels[label]}
        required := {label | label := input.parameters.labels[_]}
        missing := required - provided
        count(missing) > 0
        msg := sprintf("Missing required labels: %v", [missing])
      }
```

### Constraint — apply the policy

```yaml
apiVersion: constraints.gatekeeper.sh/v1beta1
kind: K8sRequiredLabels
metadata:
  name: require-team-label
spec:
  enforcementAction: deny       # deny | warn | dryrun
  match:
    kinds:
    - apiGroups: ["apps"]
      kinds: ["Deployment"]
    namespaces: ["production"]
  parameters:
    labels: ["team", "env"]
```

```bash
# Test: deploy without labels
kubectl apply -f deployment-no-labels.yaml
# Error: Missing required labels: {"team", "env"}

# See all constraints
kubectl get constraints

# Audit existing resources that violate policies
kubectl describe k8srequiredlabels require-team-label
# Look at: Violations section
```

---

## Kyverno — policy-as-YAML (simpler than OPA)

Kyverno policies are written in YAML, not Rego. Lower learning curve.

```yaml
apiVersion: kyverno.io/v1
kind: ClusterPolicy
metadata:
  name: require-resource-limits
spec:
  validationFailureAction: Enforce   # Enforce | Audit
  rules:
  - name: check-limits
    match:
      resources:
        kinds: ["Pod"]
    validate:
      message: "Resource limits are required for all containers"
      pattern:
        spec:
          containers:
          - resources:
              limits:
                cpu: "?*"
                memory: "?*"

---
# Mutate: add label automatically
apiVersion: kyverno.io/v1
kind: ClusterPolicy
metadata:
  name: add-env-label
spec:
  rules:
  - name: add-label
    match:
      resources:
        kinds: ["Pod"]
    mutate:
      patchStrategicMerge:
        metadata:
          labels:
            managed-by: kyverno
```

---

## Debugging admission controllers

```bash
# Why was my resource rejected?
kubectl apply -f my-pod.yaml
# Error message comes from the webhook response — read it carefully

# Test your webhook without deploying
curl -X POST https://webhook-server/validate-pod \
  -H "Content-Type: application/json" \
  -d @test-admission-review.json

# Check webhook configurations
kubectl get mutatingwebhookconfigurations
kubectl get validatingwebhookconfigurations

# Webhook unreachable? Check:
kubectl get pods -n admission-control
kubectl logs -n admission-control deployment/webhook-server

# failurePolicy: Fail means if webhook is down, all matching creates fail
# failurePolicy: Ignore means if webhook is down, it passes (less safe)
# Monitor your webhook server as carefully as the API server

# Gatekeeper audit results
kubectl get constraintpodstatuses -A
```

---

## Interview questions

**Q: What is the difference between a MutatingWebhook and a ValidatingWebhook?**
Mutating webhooks run first and can modify the object — they return a JSON patch. Common uses: inject sidecars (Istio does this), set default labels, add securityContext. Validating webhooks run after mutation and can only approve or reject — they cannot change the object. They see the final mutated form. Common uses: enforce policies (require labels, resource limits, non-root containers).

**Q: What happens if an admission webhook is down?**
Depends on `failurePolicy`. `Fail`: if the webhook is unreachable or times out, the request is rejected. This is safe (nothing gets through unchecked) but dangerous if your webhook has an outage — suddenly no pods can be created. `Ignore`: if unreachable, the request proceeds as if the webhook approved it. Use `Ignore` during initial rollout, then move to `Fail` once stable.

**Q: What are Pod Security Standards and how do you enforce them?**
PSS replaced PSP in K8s 1.25. Three levels: privileged (anything goes), baseline (no host networking/pid/ipc, no privileged containers), restricted (must run as non-root, drop all capabilities, seccomp required). You enforce them by labeling namespaces with `pod-security.kubernetes.io/enforce: restricted`. The built-in PodSecurity admission controller validates pods against the level.

**Q: What is OPA Gatekeeper?**
Gatekeeper is a validating webhook server + a policy framework. You write policies in Rego language as ConstraintTemplates. Constraints are instances of those templates applied to specific resources/namespaces. Gatekeeper also audits existing resources against policies (not just on create) and shows violations via `kubectl describe constraint`. It's more powerful than PSS for custom policies.

**Q: What is the difference between LimitRange and ResourceQuota?**
LimitRange sets defaults and per-resource limits for individual containers/pods — it mutates pods without limits to add defaults and rejects pods that exceed the max. ResourceQuota sets a budget for the entire namespace — total CPU, memory, pod count, service count across all resources. They work together: LimitRange ensures every pod has requests/limits so ResourceQuota can track usage.

---

## My notes
<!-- Write your observations after running the examples -->
