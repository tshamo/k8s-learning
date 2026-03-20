# 05 - EKS Patterns

## What EKS gives you on top of Kubernetes

| Concern | Raw Kubernetes | EKS |
|---|---|---|
| Control plane | Self-managed | AWS-managed (you do not touch etcd, API server) |
| Node groups | Manual EC2 setup | Managed node groups via Auto Scaling Groups |
| IAM for pods | Not built-in | IRSA (IAM Roles for Service Accounts) |
| Ingress | Need to install controller | AWS ALB Ingress Controller |
| Container registry | Any | ECR (Elastic Container Registry) |
| Secrets | K8s Secrets only | Secrets Manager + KMS integration |
| Logging | Manual | CloudWatch Container Insights |

## IRSA — the most important EKS concept for GovCloud

### Why it matters
Without IRSA, the only way to give a pod AWS permissions is:
- Hardcode credentials (terrible)
- Give the entire node an IAM role (too broad — all pods on node share permissions)

With IRSA, each pod gets its own IAM role. This is least privilege at the pod level.

### How it works
```
EKS cluster has an OIDC identity provider registered in AWS IAM
    ↓
You create an IAM Role with a trust policy:
  "Allow this specific Kubernetes service account to assume this role"
    ↓
You annotate the Kubernetes ServiceAccount with the role ARN
    ↓
EKS injects a token into the pod automatically
    ↓
AWS SDK in the pod uses that token to assume the role
    ↓
Pod calls AWS APIs with that role's permissions
```

### IAM trust policy for IRSA (what it looks like in AWS)
```json
{
  "Effect": "Allow",
  "Principal": {
    "Federated": "arn:aws:iam::123456789012:oidc-provider/oidc.eks.us-east-1.amazonaws.com/id/EXAMPLED539D4633E53DE1B716D3041E"
  },
  "Action": "sts:AssumeRoleWithWebIdentity",
  "Condition": {
    "StringEquals": {
      "oidc.eks.us-east-1.amazonaws.com/id/EXAMPLED539D4633E53DE1B716D3041E:sub": "system:serviceaccount:default:s3-reader"
    }
  }
}
```

The condition locks it to a specific namespace + service account name.

## EKS Node Groups

### Managed node groups (most common)
- AWS manages the EC2 instances
- AWS handles node drains during updates
- You define instance type, size, min/max count
- Nodes are in your VPC (you control networking)

### Fargate
- No nodes to manage
- Each pod runs in an isolated micro-VM
- Good for variable workloads, batch jobs
- Limitations: no DaemonSets, no stateful workloads, slower cold start

### When to use which
- Managed node groups: most production workloads
- Fargate: batch processing, event-driven workloads, strict isolation requirements

## ALB Ingress Controller (AWS Load Balancer Controller)

In EKS, you use the AWS Load Balancer Controller instead of nginx-ingress.

Annotations that matter:
```yaml
annotations:
  kubernetes.io/ingress.class: alb
  alb.ingress.kubernetes.io/scheme: internet-facing    # or internal
  alb.ingress.kubernetes.io/target-type: ip            # route to pod IPs directly
  alb.ingress.kubernetes.io/certificate-arn: arn:aws:acm:...  # TLS cert from ACM
```

## Secrets in EKS (GovCloud relevant)

Option 1: Kubernetes Secrets (base64 encoded, not encrypted by default)
- Enable envelope encryption with KMS in EKS for security
- All secrets at rest encrypted with your KMS key

Option 2: AWS Secrets Manager + Secrets Store CSI Driver
- Secrets live in AWS Secrets Manager (audited, rotatable)
- CSI driver mounts them into pods as files or env vars
- Best practice for GovCloud / FedRAMP

Option 3: Vault (HashiCorp)
- Full secrets management platform
- Agent sidecar injects secrets at runtime

## Key commands for EKS

```bash
# Update kubeconfig to connect to an EKS cluster
aws eks update-kubeconfig --name my-cluster --region us-east-1

# List node groups
aws eks list-nodegroups --cluster-name my-cluster

# Describe a node group
aws eks describe-nodegroup --cluster-name my-cluster --nodegroup-name my-nodegroup

# Check IRSA is working (from inside a pod)
aws sts get-caller-identity    # should show the assumed role ARN

# Check what role a pod is using
kubectl describe pod <name>    # look for AWS_ROLE_ARN env var
```

## GovCloud notes

GovCloud (us-gov-east-1, us-gov-west-1) has the same services but:
- FedRAMP High authorized
- Stricter audit logging requirements (CloudTrail everything)
- IRSA is more important because manual credential management is riskier
- Secrets Manager rotation is expected, not optional
- KMS encryption required for data at rest

## My notes
<!-- Write your own observations here -->
