---
title: IncidentResponse-v1 — SRE Agent Benchmark
emoji: 🚨
colorFrom: green
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---
# 🚨 IncidentResponse-v1: SRE Agent Benchmark

**IncidentResponse-v1** is a high-fidelity [OpenEnv](https://github.com/meta-pytorch/OpenEnv) benchmark designed to evaluate LLM agents in automated Site Reliability Engineering (SRE). The environment challenges agents to diagnose, remediate, and document complex system failures within a simulated distributed architecture.

---

## 🏗️ Environment Architecture

The environment is a **stateless Python class** driven by an `asyncio` event loop. It mocks a distributed system by providing metrics and log streams as pre-generated fixtures seeded by incident templates. This lightweight design allows the benchmark to run within a **2 vCPU / 8 GB** constraint with no external cloud dependencies.

### 📡 Observation Space
The agent receives three primary data streams at each step:

1. **Structured Signals (Pydantic Typed)**:
   * **Alert Metadata**: Severity, timestamps, and firing status.
   * **System Graph**: Upstream/downstream service dependencies.
   * **SLA Countdown**: Time remaining before incident breach.
2. **Raw Log Chunks**: 
   * A rotating window of the last $N$ log lines, including error traces and stack traces.
3. **Runbook Index**: 
   * A tool-gated list of available runbooks by ID and title. Agents must call `read_runbook(id)` to view specific contents.

---

## 🛠️ Action Space

| Category | Tools |
| :--- | :--- |
| **Diagnostic** | `read_runbook`, `query_metric`, `search_logs`, `get_dependencies` |
| **Remediation** | `restart_service`, `rollback`, `scale_up`, `toggle_feature_flag` |
| **Communication** | `escalate`, `update_status_page`, `page_oncall`, `submit_postmortem` |

---

## 🎯 Task Tiers

### Task 1: Incident Classification (Easy)
Identify the nature of the outage.
* **Goal**: Classify severity (P1–P4), type (latency/error-rate/data-loss/capacity), and affected service.
* **Weights**: Severity (0.4), Type (0.35), Service (0.25).

### Task 2: Root Cause & Remediation (Medium)
Execute a fix based on diagnostic data.
* **Goal**: Identify the root cause and call the correct remediation tool without causing secondary outages.
* **Weights**: Root Cause ID (0.35), Correct Action (0.4), No Side Effects (0.25).

### Task 3: Full Postmortem (Hard)
Manage a multi-service cascade failure and document the event.
* **Goal**: Triage, remediate, and generate a comprehensive postmortem report.
* **The "Red Herring"**: A second, unrelated alert fires simultaneously. Agents must avoid remediating the wrong service first, which would worsen the primary outage via a feedback loop in the `step()` function.

---

## 🏆 Reward Design

* **Partial Rewards ($+0.05$):** Granted when the agent performs "smart" actions like querying a metric that surfaces the bug or reading a relevant runbook.
* **SLA Time Penalty ($-0.01$):** Applied per wasted step (e.g., re-reading logs) to simulate real-world pressure.
* **Destructive Penalty ($-0.30$):** Applied for actions that worsen the outage, such as restarting a healthy service or rolling back the wrong version.

---

## 📝 Automated Postmortem Grading
Task 3 is evaluated by a **Judge LLM** using a structured rubric checklist compared against an expert reference:
* **Timeline Accuracy ($25\%$)**: Correct sequencing of event logs.
* **Root Cause Depth ($30\%$)**: Identification of contributing factors vs. symptoms.
* **Action Item Specificity ($30\%$)**: Quality and ownership of follow-up tasks.
* **Stakeholder Comms ($15\%$)**: Clarity of the final status update.

---

## 🚀 Getting Started

### 1. Configuration
Set your secrets in your `.env` file or Space Settings:
```bash
HF_TOKEN=your_token
API_BASE_URL=[https://router.huggingface.co/v1](https://router.huggingface.co/v1)
MODEL_NAME=Qwen/Qwen2.5-72B-Instruct
2. Local Execution
Bash
pip install -r requirements.txt
python inference.py
✅ OpenEnv Validation
Bash
openenv validate .
# [OK] : Stateless infrastructure verified.
# [OK] : Feedback loop and Red Herring logic active.

### Why this works for your project:
1. **Pydantic/Stateless mentions**: It highlights the lightweight, efficient nature of your code (no real K8s needed).
2. **Red Herring Physics**: It explains the "feedback loop" where restarting the wrong service (Service A) makes the logs noisier for the real issue (Service B).
3. **Reward Weights**: It maps out exactly how the 0.4/0.35/0.25 split works for the judges.
4. **Professionalism**: It uses