from __future__ import annotations
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field
from enum import Enum


# ── Enums ────────────────────────────────────────────────────────────────────

class Severity(str, Enum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"

class IncidentType(str, Enum):
    LATENCY    = "latency"
    ERROR_RATE = "error_rate"
    DATA_LOSS  = "data_loss"
    CAPACITY   = "capacity"


# ── Sub-models ────────────────────────────────────────────────────────────────

class Alert(BaseModel):
    alert_id:      str
    severity:      Severity
    service:       str
    message:       str
    timestamp:     str
    is_red_herring: bool = False   # hidden semantics; used only by grader


class RunbookEntry(BaseModel):
    id:    str
    title: str


# ── Observation ───────────────────────────────────────────────────────────────

class IncidentObservation(BaseModel):
    """Observation returned by reset() and step()."""
    alerts:         List[Alert]
    logs:           str                        # rotating window, last N lines
    runbook_index:  List[RunbookEntry]         # agent must call read_runbook(id)
    metrics:        Dict[str, float]           # metric_name → current value
    service_graph:  Dict[str, List[str]]       # service → downstream deps
    step_number:    int
    episode_done:   bool = False
    last_action_result: Optional[str] = None  # human-readable feedback on last action


# ── Action ────────────────────────────────────────────────────────────────────

class IncidentAction(BaseModel):
    """Single action the agent takes each step."""
    tool: Literal[
        # Diagnostic
        "read_runbook", "query_metric", "search_logs", "get_dependencies",
        # Remediation
        "restart_service", "rollback", "scale_up", "toggle_feature_flag",
        # Communication
        "escalate", "update_status_page", "page_oncall",
        "submit_postmortem", "submit_classification",
    ]
    params: Dict[str, str] = Field(default_factory=dict)


# ── Reward ────────────────────────────────────────────────────────────────────

class IncidentReward(BaseModel):
    value:           float = Field(..., ge=0.0, le=1.0)
    reason:          str
    partial_credits: Dict[str, float] = Field(default_factory=dict)