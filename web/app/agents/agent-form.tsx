"use client";

import { useEffect, useState } from "react";
import { api, type Agent, type Settings } from "@/lib/api";
import { X } from "lucide-react";

const ALL_TOOLS = [
  "web_search",
  "send_telegram",
  "broadcast_ops",
  "workspace_read",
  "workspace_write",
  "memory_read",
  "memory_write",
  "handoff_to_agent",
  "lookup_merchant",
  "search_transactions",
  "provider_status",
];

const GUARDRAIL_KINDS = [
  { value: "max_words", label: "Max words" },
  { value: "forbid_substring", label: "Forbid substring" },
  { value: "regex_must_match", label: "Regex must match" },
  { value: "regex_forbid", label: "Regex forbid" },
];

type Tab = "identity" | "model" | "capabilities" | "behavior";

const TABS: { id: Tab; label: string }[] = [
  { id: "identity", label: "Identity" },
  { id: "model", label: "Model & Schedule" },
  { id: "capabilities", label: "Capabilities" },
  { id: "behavior", label: "Behavior" },
];

type Draft = {
  name: string;
  role: string;
  system_prompt: string;
  model: string;
  tools: string[];
  channels: string[];
  schedule: string;
  memory_enabled: boolean;
  guardrails: Array<{ kind: string; value: string | number }>;
  interaction_rules: string;
};

const empty: Draft = {
  name: "",
  role: "",
  system_prompt: "",
  model: "openrouter/moonshotai/kimi-k2",
  tools: [],
  channels: [],
  schedule: "",
  memory_enabled: true,
  guardrails: [],
  interaction_rules: "",
};

function toDraft(a?: Agent): Draft {
  if (!a) return { ...empty };
  return {
    name: a.name,
    role: a.role,
    system_prompt: a.system_prompt,
    model: a.model,
    tools: a.tools,
    channels: a.channels,
    schedule: a.schedule ?? "",
    memory_enabled: a.memory_enabled,
    guardrails: a.guardrails.map((g) => ({
      kind: String(g.kind),
      value: g.value != null ? (g.value as string | number) : "",
    })),
    interaction_rules: a.interaction_rules,
  };
}

export function AgentForm({
  initial,
  onCancel,
  onSave,
}: {
  initial?: Agent;
  onCancel: () => void;
  onSave: (data: Partial<Agent>) => Promise<void> | void;
}) {
  const [d, setD] = useState<Draft>(toDraft(initial));
  const [settings, setSettings] = useState<Settings | null>(null);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("identity");
  const availableTools = settings?.available_tools ?? ALL_TOOLS;

  useEffect(() => {
    api.getSettings().then(setSettings).catch(() => {});
  }, []);

  const toggleTool = (t: string) =>
    setD((s) => ({
      ...s,
      tools: s.tools.includes(t) ? s.tools.filter((x) => x !== t) : [...s.tools, t],
    }));

  const toggleChannel = (c: string) =>
    setD((s) => ({
      ...s,
      channels: s.channels.includes(c) ? s.channels.filter((x) => x !== c) : [...s.channels, c],
    }));

  const submit = async () => {
    setSaving(true);
    setErr(null);
    try {
      await onSave({
        ...d,
        schedule: d.schedule || null,
        guardrails: d.guardrails.filter((g) => g.kind && g.value !== ""),
      });
    } catch (e: any) {
      setErr(String(e?.message ?? e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
      <div className="w-full max-w-3xl max-h-[90vh] overflow-auto rounded-xl border border-ink-700 bg-ink-900 shadow-2xl">
        <div className="sticky top-0 z-10 border-b border-ink-700 bg-ink-900 px-6 pt-4 pb-0">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-lg font-semibold">
              {initial ? `Edit ${initial.name}` : "Create agent"}
            </h2>
            <button className="btn-ghost" onClick={onCancel} aria-label="Close">
              <X size={16} />
            </button>
          </div>
          <div className="flex gap-1">
            {TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className={
                  "px-3 py-1.5 text-sm rounded-t-md border-b-2 transition-colors " +
                  (tab === t.id
                    ? "border-accent text-accent-soft font-medium"
                    : "border-transparent text-ink-400 hover:text-ink-200")
                }
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>

        <div className="px-6 py-5 space-y-5">
          {tab === "identity" && (
            <>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="label">Name</label>
                  <input
                    className="input"
                    value={d.name}
                    onChange={(e) => setD({ ...d, name: e.target.value })}
                    placeholder="Payment Investigator"
                  />
                </div>
                <div>
                  <label className="label">Role</label>
                  <input
                    className="input"
                    value={d.role}
                    onChange={(e) => setD({ ...d, role: e.target.value })}
                    placeholder="Web researcher"
                  />
                </div>
              </div>
              <div>
                <label className="label">System prompt</label>
                <textarea
                  className="input min-h-[200px] font-mono text-[12px]"
                  value={d.system_prompt}
                  onChange={(e) => setD({ ...d, system_prompt: e.target.value })}
                  placeholder="You are…"
                />
              </div>
            </>
          )}

          {tab === "model" && (
            <>
              <div>
                <label className="label">Model (LiteLLM string)</label>
                <input
                  className="input font-mono text-xs"
                  value={d.model}
                  onChange={(e) => setD({ ...d, model: e.target.value })}
                />
                {settings ? (
                  <div className="mt-1 text-[11px] text-ink-400">
                    Default: <code>{settings.default_model}</code>
                  </div>
                ) : null}
              </div>
              <div>
                <label className="label">Schedule (cron, optional)</label>
                <input
                  className="input font-mono"
                  placeholder="*/30 * * * *"
                  value={d.schedule}
                  onChange={(e) => setD({ ...d, schedule: e.target.value })}
                />
                <div className="mt-1 text-[11px] text-ink-400">
                  Leave blank to disable scheduled runs. Uses standard 5-field cron syntax.
                </div>
              </div>
            </>
          )}

          {tab === "capabilities" && (
            <>
              <div>
                <label className="label">Tools</label>
                <div className="flex flex-wrap gap-2">
                  {availableTools.map((t) => {
                    const on = d.tools.includes(t);
                    return (
                      <button
                        key={t}
                        type="button"
                        onClick={() => toggleTool(t)}
                        className={
                          "rounded-md border px-2.5 py-1 text-xs font-mono transition-colors " +
                          (on
                            ? "border-accent bg-accent/20 text-accent-soft"
                            : "border-ink-600 text-ink-300 hover:border-ink-500")
                        }
                      >
                        {t}
                      </button>
                    );
                  })}
                </div>
              </div>
              <div>
                <label className="label">Channels</label>
                <div className="flex gap-2">
                  {["telegram"].map((c) => {
                    const on = d.channels.includes(c);
                    return (
                      <button
                        key={c}
                        type="button"
                        onClick={() => toggleChannel(c)}
                        className={
                          "rounded-md border px-2.5 py-1 text-xs transition-colors " +
                          (on
                            ? "border-accent bg-accent/20 text-accent-soft"
                            : "border-ink-600 text-ink-300 hover:border-ink-500")
                        }
                      >
                        {c}
                      </button>
                    );
                  })}
                </div>
              </div>
              <div>
                <label className="label">Memory</label>
                <label className="inline-flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={d.memory_enabled}
                    onChange={(e) => setD({ ...d, memory_enabled: e.target.checked })}
                  />
                  Enable long-term memory tools (memory_read / memory_write)
                </label>
              </div>
            </>
          )}

          {tab === "behavior" && (
            <>
              <div>
                <label className="label">Interaction rules</label>
                <textarea
                  className="input min-h-[80px] text-[12px]"
                  value={d.interaction_rules}
                  onChange={(e) => setD({ ...d, interaction_rules: e.target.value })}
                  placeholder="Always include source URLs. Never invent citations."
                />
              </div>
              <div>
                <label className="label">Guardrails</label>
                <div className="space-y-2">
                  {d.guardrails.map((g, i) => (
                    <div key={i} className="flex items-center gap-2">
                      <select
                        className="input w-44! shrink-0"
                        value={g.kind}
                        onChange={(e) => {
                          const next = [...d.guardrails];
                          next[i] = { ...next[i], kind: e.target.value };
                          setD({ ...d, guardrails: next });
                        }}
                      >
                        {GUARDRAIL_KINDS.map((k) => (
                          <option key={k.value} value={k.value}>
                            {k.label}
                          </option>
                        ))}
                      </select>
                      <input
                        className="input flex-1 min-w-0 font-mono text-xs"
                        type={g.kind === "max_words" ? "number" : "text"}
                        min={g.kind === "max_words" ? 0 : undefined}
                        placeholder={g.kind === "max_words" ? "300" : "value"}
                        value={
                          g.kind === "max_words"
                            ? (Number(g.value) || "")
                            : String(g.value ?? "")
                        }
                        onChange={(e) => {
                          const next = [...d.guardrails];
                          next[i] = {
                            ...next[i],
                            value:
                              g.kind === "max_words"
                                ? Number(e.target.value) || 0
                                : e.target.value,
                          };
                          setD({ ...d, guardrails: next });
                        }}
                      />
                      <button
                        type="button"
                        className="btn-ghost"
                        onClick={() =>
                          setD({ ...d, guardrails: d.guardrails.filter((_, j) => j !== i) })
                        }
                      >
                        Remove
                      </button>
                    </div>
                  ))}
                  <button
                    type="button"
                    className="btn-ghost"
                    onClick={() =>
                      setD({
                        ...d,
                        guardrails: [...d.guardrails, { kind: "max_words", value: 300 }],
                      })
                    }
                  >
                    + Add guardrail
                  </button>
                </div>
              </div>
            </>
          )}
        </div>

        {err ? <div className="px-6 pb-2 text-sm text-red-300">{err}</div> : null}
        <div className="sticky bottom-0 flex justify-end gap-2 border-t border-ink-700 bg-ink-900 px-6 py-3">
          <button className="btn" onClick={onCancel}>
            Cancel
          </button>
          <button className="btn-primary" onClick={submit} disabled={saving || !d.name}>
            {saving ? "Saving…" : initial ? "Save" : "Create"}
          </button>
        </div>
      </div>
    </div>
  );
}
