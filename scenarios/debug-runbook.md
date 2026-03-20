# Debugging Runbook — Interview Scenarios

Practice these out loud. Talk through your reasoning step by step.
The interviewer wants to see how you think, not just the answer.

---

## Scenario 1: Pods are running but service returns 503

```
Start here:
kubectl get pods                          # are pods actually Running?
kubectl get endpoints <service-name>      # are pods registered as endpoints?
```

If endpoints are empty:
```
kubectl describe service <service-name>   # check the selector labels
kubectl get pods --show-labels            # do pod labels match the selector?
```

If endpoints exist but still 503:
```
kubectl describe pod <pod-name>           # is readiness probe passing?
kubectl logs <pod-name>                   # is the app healthy?
kubectl exec -it <pod-name> -- curl localhost:80   # does the app respond locally?
```

Root causes:
- Service selector does not match pod labels
- Readiness probe failing (pod excluded from endpoints)
- App is up but returning errors on the health path
- Wrong targetPort in service config

---

## Scenario 2: Intermittent 5xx errors after a deploy

```
Start here:
kubectl rollout history deployment/<name>   # what changed?
kubectl get pods                            # are all pods Running and Ready?
kubectl logs <pod> --previous               # did any pods crash during rollout?
```

If some pods are crashing:
```
kubectl describe pod <pod-name>             # check OOMKilled, probe failures
kubectl rollout undo deployment/<name>      # rollback if needed
```

If pods are healthy but errors continue:
```
kubectl top pods                            # are pods under resource pressure?
kubectl describe pod <pod-name>             # check resource limits
```

Check: did the new version have any config changes?
```
kubectl describe deployment <name>          # look at env vars, volumes, image
```

Root causes:
- Memory limit too low → OOMKilled under load
- Readiness probe too aggressive → traffic sent before app ready
- New version has a bug under certain conditions
- Config change broke something (wrong env var, missing secret)

---

## Scenario 3: Latency spike in one AZ

```
Start here:
kubectl get pods -o wide                    # which nodes are pods on?
kubectl top pods                            # which pods are consuming most resources?
kubectl top nodes                           # is one node overloaded?
```

Check node health:
```
kubectl describe node <node-name>           # look at Conditions + resource pressure
kubectl get events --field-selector involvedObject.name=<node-name>
```

If one node is the issue:
```
kubectl cordon <node-name>                  # stop scheduling new pods there
kubectl drain <node-name> --ignore-daemonsets   # move pods off
```

Root causes:
- Noisy neighbor on the same node consuming CPU/memory
- Node hardware issue (disk pressure, network saturation)
- All pods ended up on same node (no anti-affinity rules)
- External dependency in that AZ is slow

---

## Scenario 4: Auth failures after IAM / role change

```
Start here:
kubectl describe pod <pod-name>             # check AWS_ROLE_ARN env var
kubectl exec -it <pod-name> -- aws sts get-caller-identity   # what role is it using?
```

If the role is wrong or missing:
```
kubectl describe serviceaccount <name>      # check the eks.amazonaws.com/role-arn annotation
```

If the annotation is correct but still failing:
```
# Check the IAM Role trust policy in AWS console or CLI:
aws iam get-role --role-name <role-name>
# Look at the AssumeRolePolicyDocument
# Verify: OIDC provider ARN is correct, namespace and service account name match
```

If trust policy is correct:
```
# Check role permissions
aws iam list-role-policies --role-name <role-name>
aws iam get-role-policy --role-name <role-name> --policy-name <policy-name>
# Is the specific action (e.g., s3:GetObject) allowed?
```

Root causes:
- ServiceAccount annotation missing or wrong role ARN
- IAM Role trust policy does not match namespace/serviceaccount name
- Role permissions changed and removed the needed action
- OIDC provider not registered in IAM (EKS setup issue)
- Token expired (rare, tokens are rotated automatically)

---

## Scenario 5: Certificate expired / secret rotation issue

```
Start here:
kubectl get secret <tls-secret-name> -o yaml   # check the cert data
# Decode and inspect:
kubectl get secret <tls-secret-name> -o jsonpath='{.data.tls\.crt}' | base64 -d | openssl x509 -noout -dates
```

If cert is expired:
```
# Determine how the cert is managed:
# Option A: cert-manager → check Certificate resource
kubectl get certificate
kubectl describe certificate <name>     # look at status and last renewal time

# Option B: manual → update the secret with new cert data
kubectl create secret tls <name> --cert=new.crt --key=new.key --dry-run=client -o yaml | kubectl apply -f -
```

For secrets rotation issues:
```
kubectl describe pod <pod-name>         # was the secret mounted as a volume or env var?
# Volumes: updates propagate automatically (with delay)
# Env vars: pod must be restarted to pick up new secret value
kubectl rollout restart deployment/<name>
```

Root causes:
- cert-manager not running or not renewing (check cert-manager pod logs)
- Manual cert not rotated before expiry
- Secret updated but pod not restarted (env var injection)
- Wrong secret name referenced in deployment

---

## Interview tips

1. Always say what you are checking and why before running a command
2. If you are not sure, say "I would check X to rule out Y"
3. Think out loud — the interviewer wants your reasoning
4. Rollback is always a valid option — do not be afraid to suggest it
5. "I have not seen that specific error before but here is how I would approach it" is a strong answer
