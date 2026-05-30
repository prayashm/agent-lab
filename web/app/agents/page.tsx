"use client";

import { useEffect, useState } from "react";
import { api, type Agent } from "@/lib/api";
import { PageHeader } from "@/components/page-header";
import { AgentForm } from "./agent-form";
import { Pencil, Plus, Trash2 } from "lucide-react";

const TOOL_LABEL: Record<string, string> = {
  web_search: "🔎 web_search",
  send_telegram: "💬 send_telegram",
  broadcast_ops: "📣 broadcast_ops",
  workspace_read: "📖 workspace_read",
  workspace_write: "✏️ workspace_write",
  memory_read: "🧠 memory_read",
  memory_write: "📝 memory_write",
  handoff_to_agent: "🤝 handoff",
};

export default function AgentsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [editing, setEditing] = useState<Agent | null>(null);
  const [creating, setCreating] = useState(false);
  const [loading, setLoading] = useState(true);

  const refresh = async () => {
    setAgents(await api.listAgents());
    setLoading(false);
  };
  useEffect(() => {
    refresh();
  }, []);

  const onSave = async (data: Partial<Agent>) => {
    if (editing) await api.updateAgent(editing.id, data);
    else await api.createAgent(data);
    setEditing(null);
    setCreating(false);
    await refresh();
  };

  const onDelete = async (id: string) => {
    if (!confirm("Delete this agent?")) return;
    await api.deleteAgent(id);
    await refresh();
  };

  return (
    <>
      <PageHeader
        title="Agents"
        subtitle={`${agents.length} configured`}
        actions={
          <button className="btn-primary" onClick={() => setCreating(true)}>
            <Plus size={14} /> New agent
          </button>
        }
      />
      <div className="flex-1 overflow-auto px-8 py-6">
        {loading ? (
          <div className="grid grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-4">
            {[1, 2, 3].map((i) => (
              <div key={i} className="card space-y-3">
                <div className="h-4 w-1/2 bg-ink-700 animate-pulse rounded" />
                <div className="h-3 w-1/3 bg-ink-700 animate-pulse rounded" />
                <div className="h-12 w-full bg-ink-700 animate-pulse rounded mt-2" />
                <div className="flex gap-1.5 mt-2">
                  <div className="h-5 w-16 bg-ink-700 animate-pulse rounded-full" />
                  <div className="h-5 w-12 bg-ink-700 animate-pulse rounded-full" />
                </div>
              </div>
            ))}
          </div>
        ) : agents.length === 0 ? (
          <div className="card text-ink-300">
            No agents yet. Run <code className="text-accent">make seed</code> or create one.
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-4">
            {agents.map((a) => (
              <div key={a.id} className="card group hover:border-ink-500 transition-colors">
                <div className="flex items-start justify-between">
                  <div>
                    <div className="font-semibold">{a.name}</div>
                    <div className="text-xs text-ink-400">{a.role || "—"}</div>
                  </div>
                  <div className="flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                    <button className="btn-ghost" onClick={() => setEditing(a)} title="Edit">
                      <Pencil size={14} />
                    </button>
                    <button
                      className="btn-ghost text-red-300"
                      onClick={() => onDelete(a.id)}
                      title="Delete"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
                <div className="mt-3 text-sm text-ink-300 line-clamp-3 min-h-[3em]">
                  {a.system_prompt || <span className="italic text-ink-400">No system prompt</span>}
                </div>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  <span className="pill font-mono text-[10px]">{a.model.split("/").slice(-1)}</span>
                  {a.channels.map((c) => (
                    <span key={c} className="pill-ok">{c}</span>
                  ))}
                  {a.schedule ? <span className="pill-warn">⏱ {a.schedule}</span> : null}
                  {a.memory_enabled ? <span className="pill">memory</span> : null}
                  {a.guardrails.length > 0 ? (
                    <span className="pill">{a.guardrails.length} guardrails</span>
                  ) : null}
                </div>
                <div className="mt-2 flex flex-wrap gap-1">
                  {a.tools.map((t) => (
                    <span key={t} className="pill text-[11px]">{TOOL_LABEL[t] ?? t}</span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
      {(creating || editing) && (
        <AgentForm
          initial={editing ?? undefined}
          onCancel={() => {
            setCreating(false);
            setEditing(null);
          }}
          onSave={onSave}
        />
      )}
    </>
  );
}
