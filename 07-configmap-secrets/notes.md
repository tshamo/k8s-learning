# 07 - ConfigMap and Secrets

## What they are

| | ConfigMap | Secret |
|---|---|---|
| Purpose | Non-sensitive config (URLs, feature flags, config files) | Sensitive data (passwords, tokens, certs) |
| Storage | Plain text in etcd | Base64-encoded in etcd (not encrypted by default — same risk as ConfigMap unless you enable etcd encryption at rest) |
| Size limit | 1MB | 1MB |
| Use in pod | env var, volume mount, or envFrom | env var, volume mount, or envFrom |

```
Base64 is NOT encryption. Anyone with cluster access can decode it.
Real security comes from RBAC + etcd encryption at rest + tools like Vault.
```

---

## Three ways to inject into a pod

### 1. Single env var from ConfigMap or Secret
```yaml
env:
- name: APP_ENV
  valueFrom:
    configMapKeyRef:
      name: app-config      # ConfigMap name
      key: environment      # key inside the ConfigMap
- name: DB_PASSWORD
  valueFrom:
    secretKeyRef:
      name: app-secret      # Secret name
      key: db-password      # key inside the Secret
```

### 2. All keys as env vars (envFrom)
```yaml
envFrom:
- configMapRef:
    name: app-config        # every key becomes an env var
- secretRef:
    name: app-secret        # every key becomes an env var
```

### 3. Volume mount (best for config files and certs)
```yaml
volumes:
- name: config-volume
  configMap:
    name: app-config
- name: secret-volume
  secret:
    secretName: app-secret

containers:
- name: app
  volumeMounts:
  - name: config-volume
    mountPath: /etc/config     # each key becomes a file at this path
  - name: secret-volume
    mountPath: /etc/secrets
    readOnly: true             # always readOnly for secrets
```

Volume mounts are better for:
- Large config files (nginx.conf, application.properties)
- Certificates and private keys
- Configs that change — volume-mounted ConfigMaps update automatically (env vars do not)

---

## When do changes take effect?

| Injection method | Auto-updates when ConfigMap changes? |
|---|---|
| env var (valueFrom) | No — pod must restart |
| envFrom | No — pod must restart |
| Volume mount | Yes — kubelet syncs changes (~1min delay) |

---

## Apply the examples

```bash
# Create the ConfigMap and Secret
kubectl apply -f configmap.yaml
kubectl apply -f secret.yaml

# Deploy the app that uses them
kubectl apply -f deployment-with-config.yaml

# Verify env vars are injected
kubectl exec -it <pod-name> -- env | grep -E "APP_ENV|DB_HOST|DB_PASSWORD"

# Verify volume mount
kubectl exec -it <pod-name> -- cat /etc/config/app.properties
kubectl exec -it <pod-name> -- cat /etc/secrets/db-password  # should show plaintext

# Inspect the Secret (base64 encoded at rest)
kubectl get secret app-secret -o yaml
# Decode manually:
kubectl get secret app-secret -o jsonpath='{.data.db-password}' | base64 --decode

# Watch ConfigMap volume update (edit the configmap, wait ~60s, check file)
kubectl edit configmap app-config
kubectl exec -it <pod-name> -- cat /etc/config/environment
```

---

## Common mistakes

1. **Secret data must be base64 encoded in YAML** — use `stringData` to avoid this
2. **Referencing a key that doesn't exist** causes pod to fail with `CreateContainerConfigError`
3. **Forgetting readOnly on secret volume mounts** — security best practice
4. **Using env vars for certs** — use volume mounts, certs are multiline and large
5. **Assuming etcd encrypts secrets** — it doesn't by default

---

## My notes
<!-- Write what you observed -->
