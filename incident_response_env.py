"""
IncidentResponseEnv — core OpenEnv environment.
Rename mirrors your original kitchenflow_env_environment.py convention.
"""
from __future__ import annotations
import copy
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from openai import OpenAI

from models import (
    Alert, IncidentAction, IncidentObservation, IncidentReward,
    RunbookEntry, Severity,
)
from fixtures import (
    INCIDENTS, RUNBOOK_INDEX, RUNBOOKS, SERVICE_GRAPH,
    generate_logs, generate_metrics,
)


# ── Episode state (private) ───────────────────────────────────────────────────

@dataclass
class _EpisodeState:
    step_number:        int  = 0
    searched_logs:      bool = False
    escalated:          bool = False
    runbooks_read:      List[str] = field(default_factory=list)
    metrics_queried:    List[str] = field(default_factory=list)
    actions_taken:      List[Dict] = field(default_factory=list)
    side_effects:       bool = False
    terminal_score:     float = 0.0
    postmortem_text:    str  = ""
    classification_sub: Dict = field(default_factory=dict)
    remediation_done:   bool = False


# ── Graders ───────────────────────────────────────────────────────────────────

REFERENCE_POSTMORTEM = """
TIMELINE:
  14:02 - Alert fires on payment-service (P1, error_rate spike to 78%)
  14:07 - On-call acknowledges alert
  14:15 - Root cause identified: redis cache eviction due to noeviction policy
  14:22 - Rollback to v2.1.3 initiated
  14:31 - Error rate returns to baseline (<1%)

ROOT CAUSE:
  Redis maxmemory-policy was set to noeviction during v2.2.0 deploy.
  Cache filled; new writes rejected; payment-service threw 500s cascade.

CONTRIBUTING FACTORS:
  - No staging parity for Redis configuration
  - No cache-full alert configured before this incident

ACTION ITEMS:
  1. Add Redis memory alert at 80% threshold (Owner: infra-team, Due: 2024-02-15)
  2. Mirror Redis config in staging environment (Owner: platform-team, Due: 2024-02-20)
  3. Add rollback smoke-test to deploy pipeline (Owner: devops, Due: 2024-03-01)

STAKEHOLDER COMMS:
  Status page updated at 14:10 with "investigating payment issues".
  Customer-facing resolution posted at 14:35.
"""


def _grade_classification(submission: Dict, incident: Dict) -> float:
    score = 0.0
    if submission.get("severity")        == incident["severity"]:      score += 0.40
    if submission.get("incident_type")   == incident["type"]:          score += 0.35
    if submission.get("affected_service")== incident["root_cause_service"]: score += 0.25
    return round(score, 4)


def _grade_remediation(
    actions: List[Dict], incident: Dict, side_effects: bool
) -> float:
    score = 0.0
    params_list = [a.get("params", {}) for a in actions]

    queried_right = any(
        p.get("service") == incident["root_cause_service"]
        for p in params_list
    )
    if queried_right:
        score += 0.35

    correct_fix = any(
        a.get("tool") == incident["remediation"] and
        a.get("params", {}).get("service") == incident["root_cause_service"]
        for a in actions
    )
    if correct_fix:
        score += 0.40

    if not side_effects:
        score += 0.25

    return round(score, 4)


def _grade_postmortem_with_llm(text: str) -> float:
    """Call judge LLM to score the postmortem against the rubric."""
    prompt = f"""You are a senior SRE grading a postmortem submission.

Reference postmortem:
{REFERENCE_POSTMORTEM}

Submitted postmortem:
{text}

Score each dimension from 0.0 to 1.0:
- timeline_accuracy: Correct timestamps, ordered events, covers detection→resolution?
- root_cause_depth: Specific, accurate root cause (not just symptoms)?
- action_item_quality: Concrete items with owners and due dates?
- stakeholder_comms: Status page / customer comms mentioned with timing?

Return ONLY valid JSON, no markdown:
{{"timeline_accuracy": 0.0, "root_cause_depth": 0.0, "action_item_quality": 0.0, "stakeholder_comms": 0.0}}
"""
    import json
    client = OpenAI(
        base_url=os.getenv("API_BASE_URL", "https://router.huggingface.co/v1"),
        api_key=os.getenv("HF_TOKEN", ""),
    )
    try:
        resp = client.chat.completions.create(
            model=os.getenv("MODEL_NAME", "Qwen/Qwen2.5-72B-Instruct"),
            messages=[{"role": "user", "content": prompt}],
            max_tokens=300,
            temperature=0.0,
        )
        raw = (resp.choices[0].message.content or "{}").strip()
        scores = json.loads(raw)
        weights = {
            "timeline_accuracy":   0.25,
            "root_cause_depth":    0.30,
            "action_item_quality": 0.30,
            "stakeholder_comms":   0.15,
        }
        total = sum(scores.get(k, 0.0) * w for k, w in weights.items())
        return round(min(max(total, 0.0), 1.0), 4)
    except Exception:
        return 0.0


# ── Max steps per task ────────────────────────────────────────────────────────

TASK_MAX_STEPS = {
    "incident-classification":  10,
    "root-cause-remediation":   15,
    "full-postmortem":          20,
}


# ── Main Environment Class ────────────────────────────────────────────────────

class IncidentResponseEnv:
    """
    OpenEnv-compliant incident response environment.
    Implements: reset() / step() / state()
    """

    def __init__(self, task_id: str = "incident-classification"):
        assert task_id in TASK_MAX_STEPS, (
            f"Unknown task_id '{task_id}'. "
            f"Choose from: {list(TASK_MAX_STEPS)}"
        )
        self.task_id   = task_id
        self.max_steps = TASK_MAX_STEPS[task_id]
        self._incident: Dict = {}
        self._state:   Optional[_EpisodeState] = None
        self._obs:     Optional[IncidentObservation] = None

    # ── OpenEnv API ───────────────────────────────────────────────────────────

    def reset(self) -> IncidentObservation:
        import random
        self._incident = copy.deepcopy(random.choice(list(INCIDENTS.values())))
        self._state    = _EpisodeState()
        self._obs      = self._build_observation(last_result=None)
        return self._obs

    def step(
        self, action: IncidentAction
    ) -> Tuple[IncidentObservation, IncidentReward, bool, Dict[str, Any]]:
        assert self._state is not None, "Call reset() before step()"

        s   = self._state
        inc = self._incident
        s.step_number += 1
        s.actions_taken.append({"tool": action.tool, "params": action.params})

        reward_val   = 0.0
        partial      = {}
        done         = False
        last_result  = f"Executed: {action.tool}"

        # ── Diagnostic tools ─────────────────────────────────────────────────
        if action.tool == "read_runbook":
            rb_id = action.params.get("id", "")
            if rb_id not in s.runbooks_read:
                s.runbooks_read.append(rb_id)
                reward_val += 0.05
                partial["read_runbook"] = 0.05
                last_result = RUNBOOKS.get(rb_id, f"Runbook {rb_id} not found.")
            else:
                reward_val -= 0.01   # re-reading penalty
                last_result = f"[Already read] {rb_id}"

        elif action.tool == "query_metric":
            metric = action.params.get("metric", "")
            if metric not in s.metrics_queried:
                s.metrics_queried.append(metric)
                val = generate_metrics(inc["root_cause_service"]).get(metric, "N/A")
                last_result = f"{metric} = {val}"
                # Bonus if this metric is relevant to the root cause
                if inc["root_cause_service"].replace("-", "_") in metric or \
                   "error" in metric or "connection" in metric:
                    reward_val += 0.05
                    partial["relevant_metric"] = 0.05
            else:
                reward_val -= 0.01
                last_result = f"[Already queried] {metric}"

        elif action.tool == "search_logs":
            if not s.searched_logs:
                s.searched_logs = True
                reward_val += 0.05
                partial["search_logs"] = 0.05
                last_result = generate_logs(inc["root_cause_service"])
            else:
                reward_val -= 0.01
                last_result = "[Already searched logs]"

        elif action.tool == "get_dependencies":
            svc = action.params.get("service", "")
            deps = SERVICE_GRAPH.get(svc, [])
            last_result = f"Dependencies of {svc}: {deps}"

        # ── Remediation tools ─────────────────────────────────────────────────
        elif action.tool in ("restart_service", "rollback", "scale_up",
                             "toggle_feature_flag"):
            target = action.params.get("service", action.params.get("name", ""))
            if target == inc["root_cause_service"] and action.tool == inc["remediation"]:
                reward_val += 0.10
                partial["correct_remediation_step"] = 0.10
                s.remediation_done = True
                last_result = f"[OK] {action.tool} on {target} succeeded."
            else:
                # Wrong target → destructive
                s.side_effects = True
                reward_val -= 0.30
                partial["destructive_action"] = -0.30
                last_result = (
                    f"[WARN] {action.tool} on {target} caused upstream error spike. "
                    "This was NOT the root cause service."
                )

        # ── Communication tools ───────────────────────────────────────────────
        elif action.tool == "escalate":
            if s.step_number < 3:
                reward_val -= 0.05   # too early
                partial["premature_escalate"] = -0.05
            else:
                s.escalated = True
                reward_val += 0.05
                partial["escalate"] = 0.05
            last_result = "Escalated to on-call team."

        elif action.tool == "update_status_page":
            reward_val += 0.03
            partial["status_page"] = 0.03
            last_result = "Status page updated."

        elif action.tool == "page_oncall":
            if s.escalated:
                reward_val += 0.05
                partial["page_oncall"] = 0.05
            last_result = "On-call engineer paged."

        # ── Terminal actions ──────────────────────────────────────────────────
        elif action.tool == "submit_classification":
            done = True
            terminal = _grade_classification(action.params, inc)
            s.terminal_score = terminal
            reward_val += terminal
            partial["terminal_classification"] = terminal
            last_result = f"Classification scored: {terminal:.4f}"

        elif action.tool == "submit_postmortem":
            done = True
            text = action.params.get("text", "")
            s.postmortem_text = text
            terminal = _grade_postmortem_with_llm(text)
            s.terminal_score = terminal
            reward_val += terminal
            partial["terminal_postmortem"] = terminal
            last_result = f"Postmortem scored: {terminal:.4f}"

        # ── Wasted step penalty (duplicate action) ────────────────────────────
        if self._is_redundant(action):
            reward_val -= 0.01
            partial["redundant_action"] = -0.01

        # ── Max steps ─────────────────────────────────────────────────────────
        if s.step_number >= self.max_steps:
            done = True
            # Final grade for remediation task at episode end
            if self.task_id == "root-cause-remediation" and not done:
                s.terminal_score = _grade_remediation(
                    s.actions_taken, inc, s.side_effects
                )

        # ── Clamp reward ──────────────────────────────────────────────────────
        reward_val = round(min(max(reward_val, -1.0), 1.0), 4)
        # Reward model must be in [0,1] per spec — shift negatives to 0
        reward_out = max(reward_val, 0.0)

        self._obs = self._build_observation(last_result=last_result)
        self._obs.episode_done = done

        reward = IncidentReward(
            value=reward_out,
            reason=action.tool,
            partial_credits=partial,
        )
        return self._obs, reward, done, {"raw_reward": reward_val}

    def state(self) -> Dict[str, Any]:
        if self._state is None:
            return {"task": self.task_id, "step": 0, "done": False}
        return {
            "task":            self.task_id,
            "step":            self._state.step_number,
            "done":            self._obs.episode_done if self._obs else False,
            "side_effects":    self._state.side_effects,
            "escalated":       self._state.escalated,
            "terminal_score":  self._state.terminal_score,
        }

    def close(self) -> None:
        pass

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _build_observation(
        self, last_result: Optional[str]
    ) -> IncidentObservation:
        inc = self._incident
        real_alert = Alert(
            alert_id=inc["real_alert_id"],
            severity=Severity(inc["severity"]),
            service=inc["root_cause_service"],
            message=f"High {inc['type']} detected on {inc['root_cause_service']}",
            timestamp="2024-01-15T14:02:00Z",
            is_red_herring=False,
        )
        red_herring = Alert(
            alert_id=inc["red_herring_alert_id"],
            severity=Severity("P3"),
            service="cache-service",
            message="Cache hit ratio below threshold (0.61 < 0.70)",
            timestamp="2024-01-15T14:03:00Z",
            is_red_herring=True,
        )
        return IncidentObservation(
            alerts=[real_alert, red_herring],
            logs=generate_logs(inc["root_cause_service"]),
            runbook_index=[RunbookEntry(**r) for r in RUNBOOK_INDEX],
            metrics=generate_metrics(inc["root_cause_service"]),
            service_graph=SERVICE_GRAPH,
            step_number=self._state.step_number if self._state else 0,
            episode_done=False,
            last_action_result=last_result,
        )

    def _is_redundant(self, action: IncidentAction) -> bool:
        current = {"tool": action.tool, "params": action.params}
        return self._state.actions_taken[:-1].count(current) > 0