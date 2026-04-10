"""
Root app.py — FastAPI application exposing OpenEnv HTTP endpoints.
Matches the structure your server/app.py previously had, now at root level.
"""
from __future__ import annotations
from fastapi.responses import RedirectResponse
import os
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from models import IncidentAction, IncidentObservation, IncidentReward
from incident_response_env import IncidentResponseEnv

app = FastAPI(
    title="Incident Response OpenEnv",
    description="OpenEnv-compliant SRE incident response training environment.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# One env instance per process (stateless between resets per OpenEnv spec)
_TASK_ID = os.getenv("TASK_ID", "incident-classification")
_env: Optional[IncidentResponseEnv] = None


def _get_env() -> IncidentResponseEnv:
    global _env
    if _env is None:
        _env = IncidentResponseEnv(task_id=_TASK_ID)
    return _env


# ── OpenEnv endpoints ─────────────────────────────────────────────────────────

@app.post("/reset", response_model=IncidentObservation)
def reset():
    """Reset the environment and return the initial observation."""
    env = _get_env()
    obs = env.reset()
    return obs


@app.post("/step")
def step(action: IncidentAction):
    """
    Take one action. Returns observation, reward, done, info.
    Raises 400 if reset() has not been called first.
    """
    env = _get_env()
    try:
        obs, reward, done, info = env.step(action)
    except AssertionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "observation": obs.model_dump(),
        "reward":      reward.model_dump(),
        "done":        done,
        "info":        info,
    }


@app.get("/state")
def state():
    """Return current environment state (task, step, done, etc.)."""
    env = _get_env()
    return env.state()


@app.get("/tasks")
def list_tasks():
    """List all available tasks."""
    return {
        "tasks": [
            {
                "id":         "incident-classification",
                "difficulty": "easy",
                "max_steps":  10,
                "description": (
                    "Classify the incident: severity (P1–P4), type "
                    "(latency/error_rate/data_loss/capacity), and affected service."
                ),
            },
            {
                "id":         "root-cause-remediation",
                "difficulty": "medium",
                "max_steps":  15,
                "description": (
                    "Identify root cause from logs/metrics and execute the correct "
                    "remediation without causing a secondary outage."
                ),
            },
            {
                "id":         "full-postmortem",
                "difficulty": "hard",
                "max_steps":  20,
                "description": (
                    "After a multi-service cascade failure, produce a complete postmortem: "
                    "timeline, root cause, contributing factors, action items with owners."
                ),
            },
        ]
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse(url="/docs")