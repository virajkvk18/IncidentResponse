"""
Pre-generated incident fixtures, runbooks, service graph, and log/metric generators.
No external dependencies — pure Python dicts/functions so the env runs on 2 vCPU / 8 GB.
"""
from __future__ import annotations
import random
from typing import Dict, List

# ── Incident templates ────────────────────────────────────────────────────────

INCIDENTS: Dict[str, Dict] = {
    "db_connection_pool": {
        "root_cause_service":    "postgres-primary",
        "real_alert_id":         "ALT-001",
        "red_herring_alert_id":  "ALT-002",
        "severity":              "P1",
        "type":                  "error_rate",
        "remediation":           "restart_service",
    },
    "api_memory_leak": {
        "root_cause_service":    "api-gateway",
        "real_alert_id":         "ALT-003",
        "red_herring_alert_id":  "ALT-004",
        "severity":              "P2",
        "type":                  "capacity",
        "remediation":           "scale_up",
    },
    "payment_bad_deploy": {
        "root_cause_service":    "payment-service",
        "real_alert_id":         "ALT-005",
        "red_herring_alert_id":  "ALT-006",
        "severity":              "P1",
        "type":                  "error_rate",
        "remediation":           "rollback",
    },
}

# ── Runbook index (agent sees titles, must call read_runbook to get body) ──────

RUNBOOK_INDEX: List[Dict[str, str]] = [
    {"id": "RB-01", "title": "High CPU on API gateway — diagnosis steps"},
    {"id": "RB-02", "title": "Database replication lag — recovery procedure"},
    {"id": "RB-03", "title": "Postgres connection pool exhaustion"},
    {"id": "RB-04", "title": "Redis OOM / eviction policy change"},
    {"id": "RB-05", "title": "Network partition between availability zones"},
    {"id": "RB-06", "title": "Payment service 5xx surge — rollback guide"},
    {"id": "RB-07", "title": "API gateway memory leak — scale-out procedure"},
]

RUNBOOKS: Dict[str, str] = {
    "RB-01": (
        "1. SSH to api-gateway host. 2. Run `top` — check if a single process is >80% CPU. "
        "3. If yes, collect thread dump. 4. Consider scale_up(api-gateway, 2) to shed load. "
        "5. Open ticket with app team."
    ),
    "RB-02": (
        "1. Check replication lag: SELECT now() - pg_last_xact_replay_timestamp(). "
        "2. If >30s, pause non-critical read traffic. "
        "3. Monitor until lag recovers. 4. If >5min, failover to replica."
    ),
    "RB-03": (
        "Root cause: connection pool exhausted (connections >= max_connections). "
        "Fix: restart_service(postgres-primary) to flush idle connections, "
        "then increase max_connections in postgresql.conf and reload."
    ),
    "RB-04": (
        "Redis maxmemory-policy set to noeviction causes write failures when full. "
        "Fix: toggle_feature_flag(redis-noeviction-off) or restart Redis with allkeys-lru. "
        "Monitor memory_used_mb after change."
    ),
    "RB-05": (
        "Check VPC flow logs for packet loss between zones. "
        "If confirmed, failover affected services to healthy zone via DNS update. "
        "Notify network team immediately."
    ),
    "RB-06": (
        "Payment service 5xx surge usually caused by bad deploy. "
        "1. Identify last deploy: check deploy log. "
        "2. rollback(payment-service) to last stable version. "
        "3. Monitor error_rate for 5 minutes post-rollback."
    ),
    "RB-07": (
        "API gateway memory leak mitigation: "
        "1. scale_up(api-gateway, 2) to shed load from leaking instance. "
        "2. rollback(api-gateway) to prior stable version. "
        "3. Monitor RSS metric every 60s. Expected RSS < 512 MB per instance."
    ),
}

# ── Service dependency graph ───────────────────────────────────────────────────

SERVICE_GRAPH: Dict[str, List[str]] = {
    "api-gateway":       ["auth-service", "payment-service", "postgres-primary"],
    "auth-service":      ["postgres-primary", "redis-cache"],
    "payment-service":   ["postgres-primary", "redis-cache"],
    "postgres-primary":  [],
    "redis-cache":       [],
    "cache-service":     ["redis-cache"],   # the red-herring service
}

# ── Log generator ─────────────────────────────────────────────────────────────

_LOG_TEMPLATES: Dict[str, List[str]] = {
    "postgres-primary": [
        "[14:01:55] INFO  api-gateway: upstream latency p99=120ms",
        "[14:02:01] ERROR postgres-primary: connection timeout after 5000ms",
        "[14:02:03] ERROR postgres-primary: FATAL max_connections reached (100/100)",
        "[14:02:07] WARN  api-gateway: upstream postgres-primary returning 503",
        "[14:02:12] INFO  cache-service: hit_ratio=0.61 (below threshold 0.70)",
        "[14:02:15] ERROR postgres-primary: remaining connection slots reserved for superuser",
        "[14:02:20] ERROR api-gateway: circuit breaker OPEN for postgres-primary",
    ],
    "api-gateway": [
        "[14:01:40] INFO  api-gateway: RSS=1.1GB (+220MB vs 1h ago)",
        "[14:02:00] WARN  api-gateway: memory pressure, GC pause 800ms",
        "[14:02:10] ERROR api-gateway: OOMKiller triggered on worker pid=4821",
        "[14:02:15] INFO  cache-service: hit_ratio=0.62 (below threshold)",
        "[14:02:18] ERROR api-gateway: worker restart loop detected (5 restarts in 2min)",
        "[14:02:25] WARN  nginx: upstream api-gateway connection refused",
    ],
    "payment-service": [
        "[14:01:50] INFO  payment-service: deploy v2.2.0 completed",
        "[14:02:00] ERROR payment-service: NullPointerException in PaymentProcessor.charge()",
        "[14:02:05] ERROR payment-service: 500 on POST /v1/charge (rate=78%)",
        "[14:02:10] INFO  cache-service: hit_ratio=0.60 (below threshold)",
        "[14:02:12] ERROR payment-service: Redis WRITE failed — noeviction policy, cache full",
        "[14:02:18] WARN  api-gateway: circuit breaker OPEN for payment-service",
    ],
}

_DEFAULT_LOGS = [
    "[14:02:00] INFO  monitoring: alert evaluation cycle start",
    "[14:02:05] WARN  cache-service: hit_ratio degraded (0.61)",
    "[14:02:10] ERROR unknown-service: connection refused",
]


def generate_logs(root_service: str) -> str:
    lines = _LOG_TEMPLATES.get(root_service, _DEFAULT_LOGS)
    # Small random jitter to vary between episodes
    extra = random.randint(0, 1)
    return "\n".join(lines[:len(lines) - extra if extra else len(lines)])


# ── Metric generator ──────────────────────────────────────────────────────────

def generate_metrics(root_service: str) -> Dict[str, float]:
    base: Dict[str, float] = {
        "api-gateway.latency_p99_ms":       float(random.randint(800, 2000)),
        "api-gateway.error_rate":           round(random.uniform(0.15, 0.45), 3),
        "api-gateway.rss_mb":               float(random.randint(900, 1400)),
        "auth-service.error_rate":          round(random.uniform(0.01, 0.05), 3),
        "payment-service.error_rate":       round(random.uniform(0.02, 0.08), 3),
        "postgres-primary.error_rate":      round(random.uniform(0.02, 0.08), 3),
        "postgres-primary.connections":     float(random.randint(70, 100)),
        "redis-cache.memory_used_mb":       float(random.randint(200, 512)),
        "cache-service.hit_ratio":          round(random.uniform(0.55, 0.69), 3),
    }
    # Spike metrics for the real root cause service
    if root_service == "postgres-primary":
        base["postgres-primary.error_rate"]  = round(random.uniform(0.55, 0.90), 3)
        base["postgres-primary.connections"] = float(random.randint(96, 100))
    elif root_service == "api-gateway":
        base["api-gateway.rss_mb"]           = float(random.randint(1300, 2048))
        base["api-gateway.error_rate"]       = round(random.uniform(0.40, 0.75), 3)
    elif root_service == "payment-service":
        base["payment-service.error_rate"]   = round(random.uniform(0.60, 0.90), 3)
    return base