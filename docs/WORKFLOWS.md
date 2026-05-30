# Payments Ops Workflow Templates

This repo ships three deterministic payments-ops demo workflows. They run locally on static in-repo mock data, OpenRouter-backed reasoning, Temporal orchestration, and Telegram for human-in-the-loop and incident broadcast. No real payment systems are contacted.

`make seed` loads them (idempotent). The seeded agent roster is: **NOC Monitor**, **Comms & Reporting**, **Incident Writer**, **Incident Critic**.

## Jobs To Be Done

### Incident Detection & Response

The NOC Monitor scans PSP approval rates every cycle, raises an incident when a provider drops >20% below its baseline, and hands off asynchronously to Comms, which broadcasts the alert to all on-call Ops Staff over Telegram and handles their follow-up replies until the incident is resolved.

### Scheduled Daily Health Report

On a schedule, the NOC Monitor scans PSP health and Comms compiles a 24h digest and broadcasts it to on-call Ops Staff.

### Incident Brief Review

A writer ↔ critic feedback loop: the Incident Writer drafts an incident brief, the Incident Critic returns `APPROVED` or `REVISE: <reason>`, and the loop repeats (bounded by `max_iters`) until approved — then Comms broadcasts the brief.

## Mock Data Assumptions

The demo fixtures live in `backend/app/runtime/payments_mock.py`.

PSP health (what the NOC Monitor reads via `get_psp_health` / `get_transaction_window`):

| PSP | baseline_rate | approval_rate | status |
|---|---|---|---|
| PSP_A | 91.0% | 91.4% | healthy |
| **PSP_B** | **92.0%** | **61.2%** | **degraded (33% drop → incident)** |
| PSP_C | 88.0% | 88.7% | healthy |

So a fresh **Incident Detection & Response** run deterministically raises one incident on PSP_B.

The file also contains merchant/provider fixtures (`Globo Bistro`, `PixHub`, etc.) backing the optional payments tools `lookup_merchant`, `search_transactions`, `provider_status` — available to any agent you build, though the seeded demos don't use them.

## Workflow Diagrams

### Incident Detection & Response

```mermaid
flowchart LR
  M[NOC Monitor] -->|output contains INCIDENT_RAISED| N[Comms: broadcast to ops staff]
  M -.->|ALL_NOMINAL → no edge matches| X[clean stop]
  N --> A[Await human reply<br/>wait_for_input]
  A -->|reply contains '?'| A
  A -->|reply contains 'resolved'| P[Comms: write postmortem]
```

Agents:
- `NOC Monitor` calls `get_psp_health`, `detect_anomaly`, `raise_incident`; ends its reply with `INCIDENT_RAISED: <id>` or `ALL_NOMINAL`.
- `Comms & Reporting` loads the incident, drafts an ops note, `broadcast_ops` to all paired staff, writes a postmortem.
- The await node has `wait_for_input=true`, so Temporal blocks until an Ops Staff member replies (a signal from the Telegram poller).

### Scheduled Daily Health Report

```mermaid
flowchart LR
  S[NOC Monitor: scheduled scan] --> R[Comms: compile_health_report + broadcast_ops]
```

### Incident Brief Review

```mermaid
flowchart LR
  W[Incident Writer] --> C[Incident Critic]
  C -->|REVISE| W
  C -->|APPROVED| P[Comms: broadcast brief]
```

Agents:
- `Incident Writer` drafts a concise incident brief; revises against critic feedback.
- `Incident Critic` returns only `APPROVED` or `REVISE: <reason>`.
- `Comms & Reporting` broadcasts the approved brief to on-call staff.

## Telegram — Ops Staff

Anyone who messages the bot is an on-call Ops Staff member (not a workflow trigger):

- `/start` pairs the sender (row in `ops_staff`), `/stop` unpairs, `/who` shows the roster.
- `broadcast_ops` fans an alert out to every active member; each delivery is mirrored in the **Ops Comms** page.
- A normal reply routes as a human-in-the-loop Temporal signal to the most-recent in-flight run.

## Sample Runs

Trigger **Incident Detection & Response** from the UI (Run) or via the welcome banner. Expected: the monitor flags PSP_B, raises an incident, and Comms broadcasts something like:

```text
[OPS ALERT] PSP_B approval_rate degradation.
Current: 61.2% vs baseline 92.0%. Severity: medium.
Team is on it. Updates every 15 min or on resolution.
```

Then reply in Telegram (e.g. "what's the suspected cause?") to drive the HITL loop, and "resolved" to finish with a postmortem.

## Demo Notes

```bash
make dev    # start everything locally
make seed   # load/refresh the 4 agents + 3 templates (idempotent)
```

The seeder syncs the demo agents and refreshes the template graphs on each run; it never deletes user-created agents or workflows.
