# Extending

## Add a workflow template

A workflow is a JSON graph. The seeder is the canonical place to add a starter template that ships pre-built.

1. Open `backend/app/seeds/run.py`.
2. Add any agents the template needs as a `*_SEED` dict and include it in the agent list inside `seed()` (`[NOC_MONITOR_SEED, COMMS_SEED, INCIDENT_WRITER_SEED, INCIDENT_CRITIC_SEED]`). Idempotent — matched by name.
3. Define a graph builder, e.g.:

   ```python
   def _support_triage_graph(agent_ids: dict[str, str]) -> dict:
       return {
           "entry": "n_classify",
           "max_iters": 6,
           "nodes": [
               {"id": "n_classify", "agent_id": agent_ids["Classifier"], "label": "Classifier"},
               {"id": "n_billing", "agent_id": agent_ids["BillingAgent"], "label": "Billing"},
               {"id": "n_tech", "agent_id": agent_ids["TechAgent"], "label": "Tech"},
           ],
           "edges": [
               {"id": "e1", "source": "n_classify", "target": "n_billing",
                "condition": {"type": "contains", "value": "BILLING"}, "label": "billing"},
               {"id": "e2", "source": "n_classify", "target": "n_tech",
                "condition": {"type": "contains", "value": "TECH"}, "label": "tech"},
           ],
       }
   ```

4. Append it to the `templates` list inside `seed()`:

   ```python
   ("Support Triage", "Classifier → Billing | Tech", _support_triage_graph(ids)),
   ```

5. Run `make seed`. Idempotent — existing rows are left alone.

You can also build a workflow from scratch in the UI: `/workflows → New workflow → drag nodes and edges`. The same graph JSON is stored either way.

### Condition types

Edges support these `condition` shapes (evaluated against the source node's latest output text):

| `type` | Extra fields | Meaning |
|---|---|---|
| `always` | — | Always fire (default) |
| `contains` | `value`, `case_sensitive?` | Substring match |
| `equals` | `value` | Exact match (after `.strip()`) |
| `regex` | `pattern` | `re.search` |
| `iter_lt` | `value: int` | Source node has run fewer than N times — use for feedback-loop entry |
| `iter_gte` | `value: int` | Source node has run at least N times — use for feedback-loop exit |

Edges are evaluated in their list order; first match wins. To exit a loop, pair an `iter_gte` edge with a non-loop target.

## Add a messaging channel

Today the only channel is Telegram. To add Slack / WhatsApp / Discord:

1. Create `backend/app/channels/<channel>_poller.py` exposing two coroutines:

   ```python
   async def start_<channel>_poller() -> asyncio.Task | None: ...
   async def stop_<channel>_poller() -> None: ...
   ```

   The poller should follow `telegram_poller.py` as the reference:
   - Read its credentials from `app.config.get_settings()`.
   - Pair senders as Ops Staff via `app.runtime.ops_roster.pair_staff(...)` (and handle `/stop`, `/who`).
   - Persist inbound messages with `await persist_message(channel="<channel>", direction="inbound", ...)`.
   - Route a normal message to the active run as a human-in-the-loop signal:
     `client.get_workflow_handle(workflow_id=f"run:{run_id}").signal(OrchestratorWorkflow.inbound_message, {"text": ...})`, where `run_id` is the most-recent running run.

   For the outbound side, mirror `broadcast_ops` (in `tools.py`) so an agent tool can fan messages out to every active member on the channel.

2. Register the poller in `backend/app/main.py`'s `lifespan` (one `await start_<channel>_poller()` + matching `stop`).

3. Add an outbound tool in `backend/app/runtime/tools.py`:

   ```python
   async def send_<channel>(chat_id: str, text: str) -> dict[str, Any]:
       ...  # SDK-specific
   ```

   And wire it inside `agent_factory.build_agent`:

   ```python
   if "send_<channel>" in allow:
       @agent.tool
       async def send_<channel>(ctx: RunContext[AgentDeps], chat_id: str, text: str):
           return await tool_impls.send_<channel>(chat_id, text)
   ```

4. Append the tool name to `KNOWN_TOOLS` in `backend/app/api/schemas.py`. The UI tool picker will surface it automatically.

5. Optionally surface the new channel in the agent form (`web/app/agents/agent-form.tsx`) by adding it to the `channels` button row.

## Add a new tool (no new channel)

The minimum diff is three places:

1. `backend/app/runtime/tools.py` — implement the async function.
2. `backend/app/runtime/agent_factory.py` — register it inside `build_agent` behind an `if "<name>" in allow:` guard.
3. `backend/app/api/schemas.py` — append the name to `KNOWN_TOOLS` for API validation + UI surfacing.

If the tool needs to be a Temporal Activity too (for durability / observability when called outside an agent loop), add an `@activity.defn` wrapper in `backend/app/temporal_app/activities.py` and include it in `worker.py`'s activity list.
