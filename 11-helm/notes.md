# 11 - Helm

## What problem Helm solves

Without Helm, deploying an app to K8s means managing many separate YAML files:
```
deployment.yaml
service.yaml
configmap.yaml
secret.yaml
ingress.yaml
hpa.yaml
pdb.yaml
serviceaccount.yaml
rolebinding.yaml
```

Each environment (dev, staging, prod) needs different values — different image tags,
different replica counts, different resource limits. Without Helm you either:
- Copy-paste YAML and edit manually (error-prone, drift between envs)
- Write your own templating with sed/envsubst (fragile)
- Have no record of what is deployed where

**Helm solves this with three things:**
1. **Templates** — YAML with variables (`{{ .Values.image.tag }}`)
2. **Values** — a single file where you set all the variables per environment
3. **Releases** — Helm tracks what is installed, when, and at what version

---

## Core concepts

```
CHART
  A package. Contains templates + default values.
  Like an npm package or a Docker image — shareable and versioned.

  mychart/
  ├── Chart.yaml          ← chart name, version, description
  ├── values.yaml         ← default values (overridable at deploy time)
  └── templates/
      ├── deployment.yaml
      ├── service.yaml
      ├── ingress.yaml
      └── _helpers.tpl    ← reusable template snippets

RELEASE
  One installed instance of a chart in a cluster.
  You can install the same chart multiple times with different names/values:
    helm install myapp-prod ./mychart --values prod-values.yaml
    helm install myapp-staging ./mychart --values staging-values.yaml
  Each is a separate release with its own history.

REPOSITORY
  A collection of charts (like npm registry or Docker Hub).
  Public repos: Artifact Hub (https://artifacthub.io)
  Private repos: your own (ECR, Nexus, Chartmuseum)
```

---

## How templating works

A template is a K8s YAML file with Go template syntax:

**`templates/deployment.yaml`**
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ .Release.Name }}-app          # becomes "myapp-app" or "myapp-prod-app"
  namespace: {{ .Release.Namespace }}
  labels:
    app: {{ .Values.appName }}
    version: {{ .Values.image.tag }}
spec:
  replicas: {{ .Values.replicas }}
  selector:
    matchLabels:
      app: {{ .Values.appName }}
  template:
    metadata:
      labels:
        app: {{ .Values.appName }}
    spec:
      containers:
      - name: app
        image: {{ .Values.image.repository }}:{{ .Values.image.tag }}
        resources:
          requests:
            memory: {{ .Values.resources.requests.memory | quote }}
            cpu: {{ .Values.resources.requests.cpu | quote }}
          limits:
            memory: {{ .Values.resources.limits.memory | quote }}
            cpu: {{ .Values.resources.limits.cpu | quote }}
        {{- if .Values.ingress.enabled }}   # conditional block
        ports:
        - containerPort: {{ .Values.service.port }}
        {{- end }}
```

**`values.yaml`** (defaults)
```yaml
appName: myapp

image:
  repository: myrepo/myapp
  tag: "1.0.0"

replicas: 2

resources:
  requests:
    memory: "128Mi"
    cpu: "100m"
  limits:
    memory: "256Mi"
    cpu: "500m"

service:
  port: 8080

ingress:
  enabled: false
```

**`prod-values.yaml`** (overrides for production)
```yaml
image:
  tag: "1.2.3"

replicas: 5

resources:
  requests:
    memory: "512Mi"
    cpu: "500m"
  limits:
    memory: "1Gi"
    cpu: "2"

ingress:
  enabled: true
```

Helm merges: default values + override values. Override wins.

---

## The built-in objects

Inside templates you have access to:

| Object | Example | What it gives you |
|---|---|---|
| `.Values` | `.Values.image.tag` | Your values.yaml content |
| `.Release.Name` | `myapp-prod` | The release name you used in `helm install` |
| `.Release.Namespace` | `production` | The namespace |
| `.Chart.Name` | `mychart` | Chart name from Chart.yaml |
| `.Chart.Version` | `1.0.0` | Chart version |

---

## Essential commands

```bash
# --- Install / Deploy ---
helm install <release-name> <chart> --namespace <ns> --values values.yaml
helm install myapp ./mychart --namespace production --values prod-values.yaml

# --- Upgrade (deploy new version) ---
helm upgrade myapp ./mychart --namespace production --values prod-values.yaml

# --- Install or upgrade in one command (CI/CD pattern) ---
helm upgrade --install myapp ./mychart --namespace production --values prod-values.yaml

# --- Rollback ---
helm rollback myapp 2          # roll back to revision 2
helm rollback myapp            # roll back to previous revision

# --- See what is installed ---
helm list -n production        # all releases in namespace
helm list -A                   # all releases in all namespaces
helm status myapp -n production

# --- See history ---
helm history myapp -n production

# --- Uninstall ---
helm uninstall myapp -n production

# --- Debug: see what YAML helm would generate (without applying) ---
helm template myapp ./mychart --values prod-values.yaml

# --- Debug: dry run against the cluster (validates against K8s API) ---
helm install myapp ./mychart --dry-run --debug --values prod-values.yaml

# --- Add a public chart repo ---
helm repo add bitnami https://charts.bitnami.com/bitnami
helm repo update
helm search repo bitnami/nginx

# --- Install a chart from a repo ---
helm install my-nginx bitnami/nginx --set replicaCount=2
```

---

## Helm in CI/CD — the real-life pattern

This is what pipelines do (including at Salesforce with Falcon):

```bash
# 1. Build and push the image with git SHA tag
GIT_SHA=$(git rev-parse --short HEAD)
docker build -t myrepo/myapp:${GIT_SHA} .
docker push myrepo/myapp:${GIT_SHA}

# 2. Deploy with Helm, passing the new image tag
helm upgrade --install myapp ./charts/myapp \
  --namespace production \
  --values ./charts/myapp/values-prod.yaml \
  --set image.tag=${GIT_SHA} \
  --wait                    # wait for pods to be Ready before returning
  --timeout 5m              # fail if not ready in 5 minutes
  --atomic                  # auto-rollback if deploy fails

# --atomic is key: if the new pods fail their readiness probe,
# Helm automatically rolls back to the previous release
```

**Real-life in srcore:** The `helm.tf` Terraform file calls Falcon's helm-addon, which calls `helm upgrade --install` under the hood with the values you specify. This is the same pattern — Terraform triggers Helm which applies the chart to K8s.

---

## _helpers.tpl — reusable snippets

Most charts have a `_helpers.tpl` file with named templates you can reuse across all template files:

```yaml
# templates/_helpers.tpl
{{- define "myapp.labels" -}}
app: {{ .Values.appName }}
version: {{ .Values.image.tag }}
managed-by: helm
{{- end }}
```

Use it in any template:
```yaml
metadata:
  labels:
    {{- include "myapp.labels" . | nindent 4 }}
```

This avoids copy-pasting the same labels block in every YAML file.

---

## Chart.yaml — chart metadata

```yaml
apiVersion: v2
name: myapp
description: My application Helm chart
type: application        # or "library" for charts that only provide helpers
version: 1.2.0           # chart version — bump when you change templates
appVersion: "2.5.1"      # version of the app this chart deploys (informational)

dependencies:            # other charts this chart depends on
- name: postgresql
  version: "12.x.x"
  repository: https://charts.bitnami.com/bitnami
  condition: postgresql.enabled
```

---

## Helm vs kubectl apply — when to use which

| | `kubectl apply` | `helm install/upgrade` |
|---|---|---|
| Good for | Learning, one-off ops, debugging | Production deployments |
| Tracks what's deployed | No | Yes (release history) |
| Rollback | Manual (`kubectl rollout undo`) | `helm rollback` (full release) |
| Environment differences | Manual YAML editing | Values files |
| Atomic deploy + auto-rollback | No | Yes (`--atomic`) |
| Packaging and sharing | No | Yes (chart repositories) |

Use `kubectl apply` for learning and debugging.
Use Helm for anything that goes to production.

---

## Common Helm mistakes

1. **Forgetting `--wait` in CI** — pipeline succeeds but pods are still starting up
2. **Not using `--atomic`** — broken deploy stays broken, no auto-rollback
3. **Putting secrets in values.yaml** — values files get committed to git. Use external-secrets or pass with `--set` from CI env vars
4. **Using `helm template | kubectl apply`** — you lose Helm release tracking, rollback, and history
5. **Not bumping chart version** — hard to tell what changed when debugging

---

## Interview questions

**Q: What is Helm and why use it over raw kubectl apply?**
Helm is a package manager for Kubernetes. It templates YAML, manages releases with history, and supports atomic upgrades with auto-rollback. `kubectl apply` is stateless — Helm tracks what is deployed and lets you roll back the entire release with one command.

**Q: What is the difference between chart version and appVersion?**
`version` is the version of the Helm chart itself (the templates). `appVersion` is the version of the application being deployed. You bump `version` when you change templates; `appVersion` reflects the app release.

**Q: How do you handle secrets in Helm?**
Never put secrets in values.yaml — it gets committed to git. Options: pass via `--set` from CI env vars (pulled from a secrets manager), use the Secrets Store CSI Driver to inject from Vault/AWS Secrets Manager, or use the helm-secrets plugin which encrypts values with SOPS.

**Q: What does `--atomic` do?**
If any resource in the release fails to become Ready within the timeout, Helm automatically rolls back to the previous successful release. Prevents half-deployed broken releases from staying in the cluster.

---

## My notes
<!-- Write what you observed -->
