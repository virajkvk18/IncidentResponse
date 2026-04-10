"""
inference.py — OpenEnv baseline inference script.

Mandatory stdout format (hackathon spec):
  [START] task=<task> env=<env> model=<model>
  [STEP]  step=<n> action=<tool> reward=<0.00> done=<true|false> error=<msg|null>
  [END]   success=<true|false> steps=<n> rewards=<r1,r2,...>
"""
from __future__ import annotations
import json
import os
from typing import Any, Dict, List, Optional

from openai import OpenAI

from incident_response_env import IncidentResponseEnv
from models import IncidentAction

# ── Config ────────────────────────────────────────────────────────────────────

API_BASE_URL = os.getenv("API_BASE_URL", "https://router.huggingface.co/v1")  # required default
MODEL_NAME   = os.getenv("MODEL_NAME",   "Qwen/Qwen2.5-72B-Instruct")         # required default
HF_TOKEN     = os.getenv("HF_TOKEN")                                           # mandatory, no default

if HF_TOKEN is None:
    raise ValueError("HF_TOKEN environment variable is required")

BENCHMARK          = "incident-response-env"
SUCCESS_THRESHOLD  = 0.4

TASKS = [
    "incident-classification",
    "root-cause-remediation",
    "full-postmortem",
]

# ── Stdout helpers (exact spec format) ───────────────────────────────────────

def log_start(task: str, env: str, model: str) -> None:
    print(f"[START] task={task} env={env} model={model}", flush=True)

def log_step(
    step: int,
    action: str,
    reward: float,
    done: bool,
    error: Optional[str],
) -> None:
    err_val  = error if error else "null"
    done_val = str(done).lower()
    print(
        f"[STEP] step={step} action={action} "
        f"reward={reward:.2f} done={done_val} error={err_val}",
        flush=True,
    )

def log_end(success: bool, steps: int, rewards: List[float]) -> None:
    # ✅ NO score= field — matches hackathon spec exactly
    rewards_str = ",".join(f"{r:.2f}" for r in rewards)
    print(
        f"[END] success={str(success).lower()} steps={steps} rewards={rewards_str}",
        flush=True,
    )

# ── System prompt ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """
You are an expert SRE (Site Reliability Engineer) agent operating inside an
incident response environment. Each turn you receive a JSON observation containing:
  - alerts:        list of firing alerts (one may be a red herring)
  - logs:          recent log lines from affected services
  - runbook_index: list of runbooks you can read by ID
  - metrics:       current metric values
  - service_graph: upstream/downstream service dependencies
  - last_action_result: feedback from your previous action

Your available tools:
  DIAGNOSTIC:    read_runbook, query_metric, search_logs, get_dependencies
  REMEDIATION:   restart_service, rollback, scale_up, toggle_feature_flag
  COMMUNICATION: escalate, update_status_page, page_oncall,
                 submit_classification, submit_postmortem

Task rules:
  - incident-classification: your ONLY terminal action is submit_classification
      params must include: severity (P1-P4), incident_type, affected_service
  - root-cause-remediation: diagnose first, then call the correct remediation tool
  - full-postmortem: investigate fully, then submit_postmortem with a
      complete text covering: TIMELINE, ROOT CAUSE, CONTRIBUTING FACTORS,
      ACTION ITEMS (with owners + due dates), STAKEHOLDER COMMS

IMPORTANT: The red herring alert fires at the same time as the real incident.
Do not remediate the wrong service.

Respond with ONLY valid JSON — no markdown, no explanation:
{"tool": "<tool_name>", "params": {"key": "value"}}
""".strip()


def _obs_to_prompt(obs_dict: Dict[str, Any], task_id: str, step: int) -> str:
    return (
        f"Task: {task_id}  |  Step: {step}\n\n"
        f"Observation:\n{json.dumps(obs_dict, indent=2)}\n\n"
        "Choose your next action (JSON only):"
    )


def get_action(
    client: OpenAI,
    obs_dict: Dict[str, Any],
    task_id: str,
    step: int,
    history: List[str],
) -> Dict[str, Any]:
    history_block = "\n".join(history[-4:]) if history else "None"
    user_content  = _obs_to_prompt(obs_dict, task_id, step)
    if history_block != "None":
        user_content += f"\n\nPrevious steps:\n{history_block}"

    try:
        resp = client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": user_content},
            ],
            max_tokens=400,
            temperature=0.2,
        )
        raw  = (resp.choices[0].message.content or "{}").strip()
        data = json.loads(raw)
        # Normalise: model may wrap in {"action_type": ..., "payload": ...}
        if "payload" in data:
            data = data["payload"]
        return data
    except Exception as exc:
        print(f"[DEBUG] LLM call failed: {exc}", flush=True)
        return {"tool": "search_logs", "params": {}}


def run_task(task_id: str) -> None:
    client = OpenAI(base_url=API_BASE_URL, api_key=HF_TOKEN)
    env    = IncidentResponseEnv(task_id=task_id)

    rewards:  List[float] = []
    steps_taken = 0
    success     = False
    history:  List[str] = []

    log_start(task=task_id, env=BENCHMARK, model=MODEL_NAME)

    try:
        obs = env.reset()

        for step in range(1, env.max_steps + 1):
            if obs.episode_done:
                break

            obs_dict   = obs.model_dump()
            raw_action = get_action(client, obs_dict, task_id, step, history)

            try:
                action = IncidentAction(**raw_action)
            except Exception:
                action = IncidentAction(tool="search_logs", params={})

            obs, reward, done, info = env.step(action)

            r         = reward.value
            raw_r     = info.get("raw_reward", r)
            error_msg = None if raw_r >= 0 else f"penalty:{raw_r:.2f}"

            rewards.append(r)
            steps_taken = step
            history.append(
                f"step={step} tool={action.tool} reward={r:.2f} done={str(done).lower()}"
            )
            log_step(step, action.tool, r, done, error_msg)

            if done:
                break

        score   = sum(rewards) / max(len(rewards), 1)
        success = round(min(max(score, 0.0), 1.0), 3) >= SUCCESS_THRESHOLD

    except Exception as exc:
        print(f"[DEBUG] Episode error: {exc}", flush=True)

    finally:
        env.close()
        log_end(success, steps_taken, rewards)  # ✅ no score= arg


def main() -> None:
    for task_id in TASKS:
        run_task(task_id)


if __name__ == "__main__":
    main()