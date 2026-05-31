# Future Work

Ideas not yet built, layered on top of the current agent-orchestration core. The
theme is reframing the platform from an "automation builder" toward a **workforce
management** surface — the operator manages a team of AI coworkers (hire, approve
exceptions, read reports) rather than wiring graphs by hand. The node graph stays as
config/visualization.

> Already shipped: the **Exception Inbox** (`/inbox`, categorizes runs as broke /
> has-question / needs-approval) and **Run Receipts** (`GET /api/runs/{id}/receipt`,
> one-liner + step/cost/token summary powering the standup digest).

## Approvals as conversation
When an agent needs sign-off, render it as a natural-language DM rather than a form.
Store the operator's reasoning back on the agent as a few-shot example so it learns
the policy over time.

## Team roster / org chart
Replace the flat agent list with roster cards (workload, throughput, reports-to,
permissions). Reframe the agent profile: system prompt as "job description," tools as
"skills," guardrails as "policies."

## Inter-agent thread view
Render agent-to-agent handoffs (the `agent_messages` bus) as a Slack-style chat rather
than a JSON event trace. Click a message to expand its tool calls / tokens / cost.

## Team templates ("hire a squad")
Hireable, pre-wired squads (e.g. a Refund Resolution squad, a Chargeback Defense crew).
"Hire this team" provisions all agents, memory, tools, and reporting structure at once —
an extension of today's single-workflow templates.

## Hire-an-agent flow
A conversational recruiter meta-agent: it asks what role you need, drafts a job
description, suggests tools/guardrails, and creates the agent for you.

## Generative UI per case type
Let the agent choose the right interface per inbox item — e.g. a refund shows policy +
order history + customer LTV; suspicious activity shows a risk timeline.

## Memory as queryable knowledge
Make the shared memory searchable and editable. Agents cite precedent ("last time we
saw this, we did X"); operators can browse and correct what agents have learned.

---

Platform/infra-level future work (durable child workflows, Redis pub/sub for
multi-replica fan-out, Alembic migrations, Temporal Schedules, a LangGraph backend)
is listed in the README's **Future work** section.
