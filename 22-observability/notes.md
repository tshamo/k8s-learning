# 22 - Observability

Observability is knowing what your system is doing without having to guess. The three pillars are metrics (Prometheus), logs (structured), and traces (Jaeger/Zipkin). This module covers the full production stack.

---

## The three pillars

```
METRICS   →  "Is something wrong?"
             Numbers over time: error rate, latency, CPU, RPS
             Tool: Prometheus + Grafana

LOGS      →  "What happened?"
             Events with context: request IDs, user IDs, stack traces
             Tool: Fluentd/Fluent Bit + Loki or Elasticsearch

TRACES    →  "Where did it go wrong?"
             Distributed call chains across services
             Tool: Jaeger or Zipkin

START WITH: Metrics → Logs → Traces (in that order of priority)
```

---

## Prometheus

Prometheus scrapes metrics from HTTP endpoints and stores them as time-series data.

### Install (Prometheus Operator / kube-prometheus-stack)

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install prometheus prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace \
  --set prometheus.prometheusSpec.retention=30d \
  --set prometheus.prometheusSpec.storageSpec.volumeClaimTemplate.spec.resources.requests.storage=50Gi
```

This installs: Prometheus, Alertmanager, Grafana, node-exporter, kube-state-metrics.

### How scraping works

```
Prometheus (pull model):
  Every 15s, Prometheus HTTP GETs each target's /metrics endpoint
  Target responds with metrics in text format:
    http_requests_total{method="GET",status="200"} 1027
    http_requests_total{method="POST",status="500"} 3
    process_cpu_seconds_total 4.12

vs. push model (e.g. StatsD):
  App pushes metrics to a collector
  Pull is better for K8s: Prometheus discovers targets dynamically
```

### ServiceMonitor — tell Prometheus what to scrape

```yaml
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: api-monitor
  namespace: monitoring
  labels:
    release: prometheus          # must match Prometheus selector
spec:
  namespaceSelector:
    matchNames:
    - production
  selector:
    matchLabels:
      app: api                   # match Service labels
  endpoints:
  - port: http                   # named port in the Service
    path: /metrics
    interval: 15s
    scrapeTimeout: 10s
```

### Instrumenting your app

```python
# Python (prometheus-client)
from prometheus_client import Counter, Histogram, Gauge, start_http_server

REQUEST_COUNT = Counter(
    'http_requests_total',
    'Total HTTP requests',
    ['method', 'endpoint', 'status']
)

REQUEST_LATENCY = Histogram(
    'http_request_duration_seconds',
    'HTTP request latency',
    ['method', 'endpoint'],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0]
)

ACTIVE_CONNECTIONS = Gauge('active_connections', 'Active connections')

# In your request handler:
with REQUEST_LATENCY.labels(method='GET', endpoint='/api/users').time():
    REQUEST_COUNT.labels(method='GET', endpoint='/api/users', status='200').inc()
    # handle request

start_http_server(8000)  # exposes /metrics on port 8000
```

---

## PromQL — Prometheus Query Language

```promql
# Rate of requests per second (5m window)
rate(http_requests_total[5m])

# Error rate (5xx / total)
sum(rate(http_requests_total{status=~"5.."}[5m]))
/
sum(rate(http_requests_total[5m]))

# p99 latency
histogram_quantile(0.99,
  sum(rate(http_request_duration_seconds_bucket[5m])) by (le)
)

# CPU usage per pod
sum(rate(container_cpu_usage_seconds_total{namespace="production"}[5m])) by (pod)

# Memory usage per pod (in bytes)
sum(container_memory_working_set_bytes{namespace="production"}) by (pod)

# Pods not ready
kube_pod_status_ready{condition="true"} == 0

# HPA current vs desired replicas
kube_horizontalpodautoscaler_status_current_replicas
  /
kube_horizontalpodautoscaler_status_desired_replicas
```

```bash
# Query Prometheus directly
kubectl port-forward -n monitoring svc/prometheus-operated 9090
# Open http://localhost:9090
```

---

## Alertmanager

Alertmanager handles routing, deduplication, and notification of alerts fired by Prometheus.

### PrometheusRule — define alerts

```yaml
apiVersion: monitoring.coreos.com/v1
kind: PrometheusRule
metadata:
  name: api-alerts
  namespace: monitoring
  labels:
    release: prometheus
spec:
  groups:
  - name: api.rules
    rules:
    - alert: HighErrorRate
      expr: |
        sum(rate(http_requests_total{status=~"5..", namespace="production"}[5m]))
        /
        sum(rate(http_requests_total{namespace="production"}[5m]))
        > 0.05
      for: 5m                 # must be true for 5 minutes before firing
      labels:
        severity: critical
        team: platform
      annotations:
        summary: "High error rate on {{ $labels.service }}"
        description: "Error rate is {{ $value | humanizePercentage }} (threshold 5%)"
        runbook_url: "https://runbook.internal/api-high-error-rate"

    - alert: PodCrashLooping
      expr: |
        rate(kube_pod_container_status_restarts_total[15m]) > 0
      for: 5m
      labels:
        severity: warning
      annotations:
        summary: "Pod {{ $labels.pod }} is crash looping"

    - alert: PVCNearFull
      expr: |
        (kubelet_volume_stats_used_bytes / kubelet_volume_stats_capacity_bytes) > 0.85
      for: 5m
      labels:
        severity: warning
      annotations:
        summary: "PVC {{ $labels.persistentvolumeclaim }} is {{ $value | humanizePercentage }} full"
```

### Alertmanager routing

```yaml
# alertmanager.yaml (as ConfigMap)
route:
  group_by: ['alertname', 'cluster', 'namespace']
  group_wait: 30s           # wait before sending first notification
  group_interval: 5m        # interval between notifications for same group
  repeat_interval: 12h      # re-notify if still firing after 12h
  receiver: 'slack-critical'
  routes:
  - match:
      severity: critical
    receiver: 'pagerduty'
  - match:
      severity: warning
    receiver: 'slack-warning'

receivers:
- name: 'pagerduty'
  pagerduty_configs:
  - service_key: '<secret>'
    send_resolved: true

- name: 'slack-critical'
  slack_configs:
  - api_url: '<webhook-url>'
    channel: '#alerts-critical'
    text: '{{ range .Alerts }}{{ .Annotations.summary }}{{ end }}'

- name: 'slack-warning'
  slack_configs:
  - api_url: '<webhook-url>'
    channel: '#alerts-warning'

inhibit_rules:
- source_match:
    severity: 'critical'
  target_match:
    severity: 'warning'
  equal: ['alertname', 'namespace']   # suppress warning if critical fires for same thing
```

---

## Grafana

```bash
# Access Grafana
kubectl port-forward -n monitoring svc/prometheus-grafana 3000:80
# Default: admin/prom-operator

# Pre-built dashboards to import (by ID from grafana.com):
# 315  - Kubernetes cluster monitoring
# 6417 - Kubernetes pods
# 3662 - Prometheus 2.0 overview
# 11074 - Node exporter full
```

### Key dashboard panels for SRE

```
Golden Signals per service:
  - Request rate (RPS)
  - Error rate (%)
  - P50 / P95 / P99 latency
  - Saturation (CPU %, memory %)

Infrastructure:
  - Node CPU/memory/disk
  - Pod restarts
  - PVC usage
  - HPA current vs desired replicas

Cluster health:
  - Pods not ready
  - Pending pods
  - OOMKilled events
  - etcd latency
```

---

## Logging

### Structured logging (the right way)

```python
import structlog
log = structlog.get_logger()

log.info("request_processed",
    request_id="abc-123",
    user_id=42,
    method="GET",
    path="/api/users",
    status=200,
    duration_ms=47
)
# Output: {"event": "request_processed", "request_id": "abc-123", "user_id": 42, ...}
```

Never log like this in production:
```python
# BAD — can't be queried, can't be parsed
print(f"Processing request for user {user_id}")
```

### Fluent Bit (log collector)

Fluent Bit runs as a DaemonSet, reads container logs from `/var/log/containers/*.log`, enriches them with K8s metadata (pod name, namespace, labels), and ships to a backend.

```yaml
apiVersion: apps/v1
kind: DaemonSet
metadata:
  name: fluent-bit
  namespace: logging
spec:
  selector:
    matchLabels:
      app: fluent-bit
  template:
    spec:
      serviceAccountName: fluent-bit
      tolerations:
      - key: node-role.kubernetes.io/control-plane
        operator: Exists
      containers:
      - name: fluent-bit
        image: fluent/fluent-bit:2.2
        volumeMounts:
        - name: varlog
          mountPath: /var/log
        - name: config
          mountPath: /fluent-bit/etc/
      volumes:
      - name: varlog
        hostPath:
          path: /var/log
      - name: config
        configMap:
          name: fluent-bit-config
```

### Loki — log aggregation (Grafana stack)

```bash
helm install loki grafana/loki-stack \
  --namespace monitoring \
  --set grafana.enabled=false \
  --set loki.persistence.enabled=true \
  --set loki.persistence.size=50Gi
```

Loki stores logs compressed with label indexes (not full-text like Elasticsearch). Much cheaper.

```
# LogQL — query language for Loki (similar to PromQL)

# All logs from production namespace
{namespace="production"}

# Error logs from api pod
{namespace="production", app="api"} |= "error"

# Parse JSON and filter
{namespace="production"} | json | status >= 500

# Rate of error logs
rate({namespace="production"} |= "error" [5m])
```

---

## SLIs, SLOs, and Error Budgets

```
SLI (Service Level Indicator) = the metric you measure
  e.g., "ratio of requests served successfully in < 500ms"

SLO (Service Level Objective) = the target
  e.g., "99.5% of requests served successfully in < 500ms over 30 days"

Error Budget = 1 - SLO
  99.5% SLO → 0.5% error budget → 216 minutes of downtime per 30 days

  If budget is exhausted: freeze feature work, focus on reliability
  If budget is healthy: can take more risks with changes
```

### Recording rules for SLOs

```yaml
groups:
- name: slo.rules
  rules:
  # SLI: successful requests / total (rate over 1h)
  - record: sli:api:availability:rate1h
    expr: |
      sum(rate(http_requests_total{status!~"5..", namespace="production"}[1h]))
      /
      sum(rate(http_requests_total{namespace="production"}[1h]))

  # Error budget remaining (%)
  - record: error_budget:api:remaining
    expr: |
      (sli:api:availability:rate1h - 0.995) / (1 - 0.995) * 100
```

---

## Interview questions

**Q: What is the difference between metrics, logs, and traces?**
Metrics are aggregated numbers over time — they tell you something is wrong (error rate is 5%). Logs are timestamped events with context — they tell you what happened (specific request that failed, with user ID, stack trace). Traces are distributed call chains — they tell you where in a multi-service request something went wrong and how long each step took. Start with metrics, use logs to investigate, use traces to pinpoint.

**Q: How does Prometheus discover what to scrape?**
In Kubernetes, Prometheus uses the Prometheus Operator's ServiceMonitor and PodMonitor CRDs. A ServiceMonitor selects Services by label and tells Prometheus which port and path to scrape. The Operator watches for ServiceMonitor objects and updates Prometheus's scrape config automatically. No manual prometheus.yml editing needed.

**Q: What is an error budget?**
1 minus the SLO. A 99.9% SLO has a 0.1% error budget — about 43 minutes per 30 days. The budget is consumed by downtime and errors. When the budget is full (plenty remaining), teams can deploy freely. When it's nearly exhausted, the rule is: freeze risky changes, focus on reliability. Error budgets align engineering incentives — reliability is a shared responsibility, not ops-only.

**Q: What is the difference between Loki and Elasticsearch for logs?**
Elasticsearch indexes the full text of every log line, making it very queryable but expensive at scale. Loki only indexes labels (namespace, pod, app) — log content is stored compressed and queried by streaming. Loki is much cheaper and integrates natively with Grafana. Use Elasticsearch if you need full-text search across log bodies. Use Loki if you have structured logs and query by labels.

**Q: What is a recording rule in Prometheus?**
A recording rule pre-computes an expensive query and saves the result as a new metric. This speeds up dashboard rendering (no need to run the full computation on every dashboard load) and enables using complex queries in alerting. Common use: compute SLI ratios, error rates, or percentile latencies as pre-computed metrics that alerts and dashboards reference.

---

## My notes
<!-- Write your observations after running the examples -->
