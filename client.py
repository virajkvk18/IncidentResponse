"""
client.py — Lightweight HTTP client for the Incident Response OpenEnv server.
Use this in tests or as an alternative to the direct Python import.
"""
from __future__ import annotations
from typing import Any, Dict, Optional
import httpx

class IncidentResponseClient:
    def __init__(self, base_url: str = "http://localhost:7860"):
        self.base_url = base_url.rstrip("/")
        self._client  = httpx.Client(timeout=30.0)

    def reset(self) -> Dict[str, Any]:
        r = self._client.post(f"{self.base_url}/reset", json={})
        r.raise_for_status()
        return r.json()

    def step(self, tool: str, params: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        payload = {"tool": tool, "params": params or {}}
        r = self._client.post(f"{self.base_url}/step", json=payload)
        r.raise_for_status()
        return r.json()

    def state(self) -> Dict[str, Any]:
        r = self._client.get(f"{self.base_url}/state")
        r.raise_for_status()
        return r.json()

    def tasks(self) -> Dict[str, Any]:
        r = self._client.get(f"{self.base_url}/tasks")
        r.raise_for_status()
        return r.json()

    def health(self) -> Dict[str, Any]:
        r = self._client.get(f"{self.base_url}/health")
        r.raise_for_status()
        return r.json()

    def close(self) -> None:
        self._client.close()

    def __enter__(self): return self
    def __exit__(self, *_): self.close()