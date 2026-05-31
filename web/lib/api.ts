const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";
const WS_BASE = process.env.NEXT_PUBLIC_WS_BASE ?? "ws://localhost:8000";
const API_SECRET = process.env.NEXT_PUBLIC_API_SECRET ?? "";

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (API_SECRET) headers["X-API-Key"] = API_SECRET;
  const r = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!r.ok) {
    const text = await r.text();
    throw new Error(`${method} ${path} ${r.status}: ${text}`);
  }
  if (r.status === 204) return undefined as T;
  return r.json() as Promise<T>;
}

export const api = {
  // Agents
  listAgents: () => request<Agent[]>("GET", "/api/agents"),
  getAgent: (id: string) => request<Agent>("GET", `/api/agents/${id}`),
  createAgent: (data: Partial<Agent>) => request<Agent>("POST", "/api/agents", data),
  updateAgent: (id: string, data: Partial<Agent>) =>
    request<Agent>("PATCH", `/api/agents/${id}`, data),
  deleteAgent: (id: string) => request<void>("DELETE", `/api/agents/${id}`),

  // Workflows
  listWorkflows: () => request<Workflow[]>("GET", "/api/workflows"),
  getWorkflow: (id: string) => request<Workflow>("GET", `/api/workflows/${id}`),
  createWorkflow: (data: Partial<Workflow>) => request<Workflow>("POST", "/api/workflows", data),
  updateWorkflow: (id: string, data: Partial<Workflow>) =>
    request<Workflow>("PATCH", `/api/workflows/${id}`, data),
  deleteWorkflow: (id: string) => request<void>("DELETE", `/api/workflows/${id}`),

  // Runs
  listRuns: (workflowId?: string) =>
    request<Run[]>("GET", `/api/runs${workflowId ? `?workflow_id=${workflowId}` : ""}`),
  getRun: (id: string) => request<Run>("GET", `/api/runs/${id}`),
  startRun: (workflow_id: string, input: string, chat_id?: string) =>
    request<Run>("POST", "/api/runs", { workflow_id, input, chat_id }),
  cancelRun: (id: string) => request<void>("POST", `/api/runs/${id}/cancel`),
  deleteRun: (id: string) => request<void>("DELETE", `/api/runs/${id}`),
  clearFinishedRuns: () => request<{ deleted: number }>("DELETE", "/api/runs"),
  listEvents: (id: string, since = 0) =>
    request<Event[]>("GET", `/api/runs/${id}/events?since=${since}`),
  listRunMessages: (id: string) =>
    request<Message[]>("GET", `/api/runs/${id}/messages`),
  runTokens: (id: string) => request<TokenSummary>("GET", `/api/runs/${id}/tokens`),

  // Messages / channels
  listMessages: (params?: { chat_id?: string; channel?: string }) => {
    const qs = new URLSearchParams();
    if (params?.chat_id) qs.set("chat_id", params.chat_id);
    if (params?.channel) qs.set("channel", params.channel);
    const s = qs.toString();
    return request<Message[]>("GET", `/api/messages${s ? `?${s}` : ""}`);
  },
  clearMessages: (params?: { channel?: string; chat_id?: string }) => {
    const qs = new URLSearchParams();
    if (params?.channel) qs.set("channel", params.channel);
    if (params?.chat_id) qs.set("chat_id", params.chat_id);
    const s = qs.toString();
    return request<{ deleted: number }>("DELETE", `/api/messages${s ? `?${s}` : ""}`);
  },
  listOpsStaff: (activeOnly = true) =>
    request<OpsStaff[]>("GET", `/api/ops-staff?active_only=${activeOnly}`),
  clearOpsStaff: () => request<{ deleted: number }>("DELETE", "/api/ops-staff"),
  removeOpsStaff: (id: number) => request<void>("DELETE", `/api/ops-staff/${id}`),

  // Inbox
  listInboxItems: (kind?: string) =>
    request<InboxItem[]>("GET", `/api/inbox${kind ? `?kind=${kind}` : ""}`),

  // Receipts
  getReceipt: (runId: string) => request<RunReceipt>("GET", `/api/runs/${runId}/receipt`),

  // Settings
  getSettings: () => request<Settings>("GET", "/api/settings"),
  updateSettings: (data: Partial<SettingsUpdate>) =>
    request<Settings>("PATCH", "/api/settings", data),

  // WS URL helpers
  runStreamUrl: (id: string) => `${WS_BASE}/ws/runs/${id}${API_SECRET ? `?api_key=${API_SECRET}` : ""}`,
  allEventsUrl: () => `${WS_BASE}/ws/events${API_SECRET ? `?api_key=${API_SECRET}` : ""}`,
};

export type Agent = {
  id: string;
  name: string;
  role: string;
  system_prompt: string;
  model: string;
  tools: string[];
  channels: string[];
  schedule: string | null;
  memory_enabled: boolean;
  guardrails: Array<{ kind: string; value: unknown }>;
  skills: string[];
  interaction_rules: string;
  created_at: string;
  updated_at: string;
};

export type Workflow = {
  id: string;
  name: string;
  description: string;
  graph: WorkflowGraph;
  is_template: boolean;
  created_at: string;
  updated_at: string;
};

export type WorkflowGraph = {
  entry?: string;
  max_iters?: number;
  nodes?: Array<{
    id: string;
    agent_id: string;
    label?: string;
    x?: number;
    y?: number;
    config?: Record<string, unknown>;
  }>;
  edges?: Array<{
    id: string;
    source: string;
    target: string;
    label?: string;
    condition?: Record<string, unknown>;
  }>;
};

export type Run = {
  id: string;
  workflow_id: string;
  status: "pending" | "running" | "completed" | "failed" | "cancelled";
  input: Record<string, unknown>;
  output: Record<string, unknown> | null;
  error: string | null;
  trigger: string;
  temporal_workflow_id: string | null;
  started_at: string;
  finished_at: string | null;
};

export type Event = {
  id: number;
  run_id: string;
  agent_id: string | null;
  kind: string;
  payload: Record<string, any>;
  created_at: string;
};

export type Message = {
  id: number;
  run_id: string | null;
  channel: string;
  direction: "inbound" | "outbound";
  from_id: string | null;
  to_id: string | null;
  chat_id: string | null;
  content: string;
  created_at: string;
};

export type TokenSummary = {
  by_agent: Record<
    string,
    {
      run_id: string;
      agent_id: string;
      model: string;
      prompt_tokens: number;
      completion_tokens: number;
      total_tokens: number;
      cost_usd: number;
    }
  >;
  totals: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    cost_usd: number;
  };
};

export type OpsStaff = {
  id: number;
  channel: string;
  chat_id: string;
  display_name: string | null;
  username: string | null;
  active: boolean;
  paired_at: string;
};

export type Settings = {
  openrouter_api_key_set: boolean;
  telegram_bot_token_set: boolean;
  default_model: string;
  available_tools: string[];
};

export type SettingsUpdate = {
  openrouter_api_key?: string;
  telegram_bot_token?: string;
  default_model?: string;
};

export type InboxItem = {
  id: string;
  kind: "needs_approval" | "has_question" | "broke";
  run_id: string;
  workflow_id: string;
  workflow_name: string;
  agent_id: string | null;
  summary: string;
  context: string;
  created_at: string;
  run_status: string;
};

export type RunReceipt = {
  run_id: string;
  workflow_id: string;
  workflow_name: string;
  one_liner: string;
  steps_completed: number;
  tool_calls: number;
  guardrail_triggers: number;
  total_tokens: number;
  cost_usd: number;
  duration_seconds: number | null;
  started_at: string;
};
