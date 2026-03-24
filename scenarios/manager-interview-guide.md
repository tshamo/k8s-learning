# Manager Interview — Hold a Conversation Guide

Each section covers: what the interviewer is really checking, the core logic to know,
and what a strong answer sounds like. Learn the logic, not the script.

---

## 1. Kubernetes at Scale

### What they are really asking
"Have you run this in production under real pressure, or just tutorials?"

### The core logic
Kubernetes is a desired-state engine. You declare what you want, it figures out
how to get there and keeps it that way. At scale, the problems are:
- Pods crashing without you noticing → need probes + alerts
- Traffic going to broken pods → need readiness probes
- Resources fighting each other → need requests/limits
- One bad deploy taking down the app → need rolling updates + PDB
- Load spikes → need HPA

### The mental model to say out loud
```
Deployment → manages ReplicaSet → creates Pods
Service    → stable endpoint → routes to healthy pods via selector
HPA        → watches CPU/memory → adds/removes pods automatically
PDB        → sets a floor → cluster cannot take below N pods during maintenance
```

### What a strong answer sounds like
"In a production environment I think about three layers: traffic, availability,
and capacity. For traffic — services route to pods via label selectors, and
readiness probes gate which pods actually receive traffic. For availability —
rolling updates with maxUnavailable: 0 and a PDB ensure maintenance or a bad
deploy doesn't cause a full outage. For capacity — HPA handles load spikes
automatically, but you need resource requests set correctly or the scheduler
makes bad decisions."

### Key terms to use naturally
- Readiness probe, liveness probe, startupProbe
- HPA, PDB, rolling update, maxSurge, maxUnavailable
- Selector/label matching, endpoints
- Resource requests vs limits (scheduler vs runtime enforcement)
- kubectl describe, kubectl logs, kubectl rollout

### If they ask to debug something
Always start with: get → describe → logs → exec
```
What is the pod status?         kubectl get pods
What does Kubernetes say?       kubectl describe pod <name>
What does the app say?          kubectl logs <name>
Is the app responding inside?   kubectl exec -it <name> -- curl localhost
```

---

## 2. AWS + Networking

### What they are really asking
"Do you understand how traffic actually flows from the internet into a container?
Do you understand isolation and security at each layer?"

### The core logic

Traffic flow in AWS/EKS:
```
Internet
  → Route 53 (DNS)
  → Internet Gateway
  → Load Balancer (ALB) — in public subnet
  → Target Group (pod IPs)
  → Pod — in private subnet (node in private subnet)
```

Network isolation:
```
VPC          = your private data center in AWS (IP range: 10.0.0.0/16)
Subnet       = smaller IP range inside VPC (public vs private)
Security Group = stateful firewall attached to an EC2 instance or pod
NACL         = stateless firewall at subnet level
TGW          = Transit Gateway — connects multiple VPCs
```

IAM flow:
```
Human/service → assumes IAM Role → gets temporary credentials → calls AWS API
IRSA: pod → ServiceAccount annotated with Role ARN → EKS injects token → AWS SDK
uses token → assumes role → makes API calls
```

### What a strong answer sounds like
"The key insight with AWS networking is layers — you have VPC-level isolation,
subnet-level (public vs private), security group rules at the instance or pod,
and then IAM at the API level. For EKS specifically, nodes sit in private
subnets. Traffic comes in through an ALB in a public subnet. For pod permissions,
IRSA gives each pod its own IAM role — no shared node credentials, no hardcoded
secrets. That is least privilege at the pod level."

### Key terms to use naturally
- VPC, subnet (public/private), CIDR, Internet Gateway
- Security Group (stateful, instance/pod level)
- ALB, NLB, Target Group
- IAM Role, trust policy, assume role, temporary credentials
- IRSA, ServiceAccount annotation, OIDC provider
- TGW (Transit Gateway) for multi-VPC routing
- Private endpoint (keeps traffic off public internet)

### GovCloud note to mention
"In GovCloud, IRSA matters even more because hardcoded credentials are a
compliance violation. Every pod should assume a role, and CloudTrail logs every
API call."

---

## 3. IaC + CI/CD

### What they are really asking
"Do you treat infrastructure like code — versioned, reviewed, tested, reproducible?
Can you ship changes safely without breaking production?"

### The core logic

Terraform:
```
You write .tf files → terraform plan (shows what will change) →
terraform apply (makes it real) → state file records what exists
```

Why modules matter:
```
Without modules: copy-paste the same 200 lines across 10 services
With modules:    one module, 10 calls with different variables
Change the module once → all 10 services get the fix
```

Safe deploy pipeline:
```
Code commit
  → lint/test (fail fast, catch obvious errors)
  → terraform plan (show what infra will change — requires human review)
  → deploy to staging
  → automated tests / smoke tests
  → gate: manual approval or automated quality check
  → deploy to production
  → monitor for 10-15 min
  → done (or rollback)
```

### What a strong answer sounds like
"The principle I follow is: infrastructure changes should go through the same
review process as application code. With Terraform, that means the plan output is
reviewed before apply, state is stored remotely in S3 with locking via DynamoDB,
and no one runs apply directly from a laptop in production. For CI/CD pipelines I
care about two things: fail fast (lint, test, security scan early) and safe
deploys (canary or rolling with the ability to roll back in under 5 minutes)."

### Key terms to use naturally
- Terraform: plan, apply, state, backend (S3 + DynamoDB lock), modules, variables
- DRY principle — modules eliminate copy-paste
- Idempotent — run terraform apply twice, same result
- Pipeline stages: lint → test → plan → staging → gate → prod
- Canary deploy, blue/green, rolling update
- Rollback strategy — know how before you deploy
- GitOps — git is the source of truth, pipeline applies from git

### If asked about CI/CD tools
"The tool matters less than the pattern. Whether it is GitHub Actions, Jenkins,
or CircleCI, the pattern is the same: automate what can be automated, gate what
requires judgment, and always have a rollback path."

---

## 4. Security and Compliance

### What they are really asking
"Do you build security in from the start, or bolt it on at the end?
Do you understand what 'least privilege' actually means in practice?"

### The core logic

Three layers of security:
```
Identity:      who can do what — IAM roles, RBAC, OIDC
Secrets:       credentials never in code, never in env vars if avoidable
Guardrails:    policy-as-code catches misconfigs before they reach production
```

Least privilege in practice:
```
Not: give the dev team Admin access because it is easier
Yes: each service has exactly the IAM permissions it needs for its job
     S3 reader role can read one bucket, nothing else
     No wildcard * on Actions unless justified and documented
```

Secrets management:
```
Bad:  API keys in environment variables in a Deployment YAML checked into git
OK:   Kubernetes Secrets (base64 only, needs KMS encryption enabled)
Good: AWS Secrets Manager → Secrets Store CSI Driver mounts into pod
Best: Short-lived credentials via IRSA (no secret to store or rotate)
```

Policy-as-code:
```
OPA/Gatekeeper: Kubernetes admission controller — blocks non-compliant resources
Checkov:        scans Terraform and Kubernetes YAML before apply
Result: you catch "container running as root" or "no resource limits" before
        it ever reaches the cluster
```

### What a strong answer sounds like
"Security has to be in the pipeline, not a post-deploy audit. For access
control — every pod uses IRSA, every human uses role assumption, no long-lived
keys. For secrets — AWS Secrets Manager with automatic rotation, mounted via
CSI driver. For infrastructure — Checkov runs in the PR pipeline and blocks
anything that violates policy. In GovCloud, this is not optional: you need an
audit trail for every credential access, every API call, every change."

### Key terms to use naturally
- IAM least privilege, no wildcard permissions
- IRSA, short-lived tokens, no hardcoded credentials
- KMS envelope encryption — K8s secrets at rest encrypted with your key
- Secrets Manager, secret rotation, CSI driver
- OPA/Gatekeeper, Checkov, admission controller
- RBAC — who can do what in Kubernetes
- PKI / TLS — cert-manager, ACM, mutual TLS between services
- FedRAMP, GovCloud, CloudTrail (audit every action)

### One concrete story to have ready
"We had a service that was using a shared IAM role on the node. I moved it to
IRSA — each pod now assumes its own role with only the S3 bucket and KMS key
it actually needs. That also gave us per-pod CloudTrail logs so we could trace
exactly which service called what."

---

## 5. Observability

### What they are really asking
"When something breaks at 3am, can you find it? Do you know what data to look
at and in what order?"

### The core logic

Observability has three pillars:
```
Metrics:  numbers over time (CPU%, error rate, latency p99, pod count)
Logs:     text records of what happened (app logs, K8s events)
Traces:   end-to-end path of one request through multiple services
```

Debugging workflow (what you actually do when paged):
```
1. Alert fires → what is the symptom? (high error rate? latency spike? pod crash?)
2. Dashboard → which service, which region, which pod?
3. Metrics → when did it start? did anything change at that time?
4. Logs → what is the app actually saying?
5. Kubernetes events → what is the cluster doing? (OOMKilled? evictions?)
6. Trace → which downstream call is slow or failing?
7. Fix or rollback
```

Splunk/ELK mental model:
```
Application writes logs to stdout
Container runtime captures stdout
Log shipper (Fluentd/Filebeat) picks up and ships to Splunk or Elasticsearch
You query: index=prod service=api level=ERROR | stats count by pod_name
```

### What a strong answer sounds like
"Good observability means you can answer three questions quickly: is my service
up, where is it slow, and what is it complaining about? Metrics tell you what is
happening at a number level. Logs tell you why. Traces tell you where in a
distributed call chain the problem is. In practice, when something breaks I
start with the dashboard to narrow down the blast radius, then jump to logs to
read what the app is saying, then look at K8s events if I think the platform
itself is the problem — things like OOMKilled or pod evictions."

### Key terms to use naturally
- Metrics, logs, traces (the three pillars)
- RED method: Rate, Errors, Duration — the three things to measure for every service
- SLI, SLO, error budget — what you agreed to and how much runway you have
- Alerting on symptoms not causes (page on high error rate, not "disk at 70%")
- Fluentd, Filebeat — log shippers that run as DaemonSets
- Splunk, Elasticsearch/Kibana (ELK) — log aggregation and search
- CloudWatch Container Insights — built-in EKS metrics
- Distributed tracing — X-Ray, Jaeger, Zipkin

### The key insight interviewers love to hear
"I try to instrument before I need it. Waiting until something breaks to add
logging is too late. Every service should have a health endpoint, emit structured
logs, and have a dashboard with at minimum error rate and latency before it goes
to production."

---

## How to hold the conversation on Monday

You do not need to know everything. You need to show you understand the logic.

When they ask about something you have not done:
> "I haven't operated that specific tool at scale, but the pattern I would apply
> is X. Have you seen that work well in your environment?"

When you do not know an answer:
> "I would check X to rule out Y. I haven't dealt with that exact failure mode
> but that is how I would start."

Structure every answer:
```
1. What problem does this solve?
2. How does it work at a high level?
3. What have you done with it or how would you apply it?
```

The manager interviewer wants to know:
- Can you think in systems?
- Do you understand why the tools exist?
- Would I trust you to own an on-call rotation?
