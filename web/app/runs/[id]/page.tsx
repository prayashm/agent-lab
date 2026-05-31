"use client";

import { useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import { api, type Agent, type Message, type Run, type TokenSummary } from "@/lib/api";
import { PageHeader } from "@/components/page-header";
import { Ban, RefreshCw } from "lucide-react";

const KIND_COLOR: Record<string, string> = {
  agent_start: "text-sky-300",
  agent_finish: "text-emerald-300",
  agent_message: "text-violet-300",
  tool_call: "text-amber-300",
  guardrail_failed: "text-red-300",
  error: "text-red-300",
  log: "text-ink-400",
  run_status: "text-accent",
  message: "text-cyan-300",
};

export default function RunDetail() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<any[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [tokens, setTokens] = useState<TokenSummary | null>(null);
  const [agents, setAgents] = useState<Record<string, Agent>>({});
  const evRef = useRef<HTMLDivElement>(null);

  const reload = async () => {
    const [r, evts, msgs, toks, ags] = await Promise.all([
      api.getRun(id),
      api.listEvents(id),
      api.listRunMessages(id),
      api.runTokens(id),
      api.listAgents(),
    ]);
    setRun(r);
    setEvents(evts);
    setMessages(msgs);
    setTokens(toks);
    const map: Record<string, Agent> = {};
    for (const a of ags) map[a.id] = a;
    setAgents(map);
  };

  useEffect(() => {
    reload();
    const ws = new WebSocket(api.runStreamUrl(id));
    // Reconcile on (re)connect: re-fetch once so any events emitted in the gap
    // between the initial load and the WS subscription aren't missed.
    ws.onopen = () => {
      ws.send("hello");
      reload();
    };
    ws.onmessage = (m) => {
      try {
        const data = JSON.parse(m.data);
        if (data.kind === "run_status") {
          setRun((r) => (r ? { ...r, status: data.payload.status } : r));
        } else if (data.kind === "message") {
          // Refresh messages on inbound/outbound chatter
          api.listRunMessages(id).then(setMessages);
        } else {
          // Dedupe by event id (reconcile + live stream can overlap).
          setEvents((e) =>
            data.id != null && e.some((x) => x.id === data.id) ? e : [...e, data],
          );
        }
        // Refresh token summary lazily
        if (data.kind === "agent_finish") {
          api.runTokens(id).then(setTokens);
        }
      } catch {}
    };
    return () => ws.close();
  }, [id]);

  useEffect(() => {
    evRef.current?.scrollTo({ top: evRef.current.scrollHeight });
  }, [events.length]);

  const cancel = async () => {
    await api.cancelRun(id);
    await reload();
  };

  const agentName = (aid: string | null) => (aid ? agents[aid]?.name ?? aid.slice(0, 6) : "—");

  if (!run) return <div className="p-8 text-ink-400">Loading…</div>;

  return (
    <>
      <PageHeader
        title={`Activity ${run.id.slice(0, 8)}`}
        subtitle={`${run.status} · trigger: ${run.trigger}`}
        actions={
          <>
            <button className="btn" onClick={reload}>
              <RefreshCw size={14} /> Refresh
            </button>
            {run.status === "running" || run.status === "pending" ? (
              <button className="btn text-red-300" onClick={cancel}>
                <Ban size={14} /> Cancel
              </button>
            ) : null}
          </>
        }
      />
      <div className="flex-1 grid grid-cols-3 min-h-0 overflow-hidden">
        <section className="col-span-2 border-r border-ink-700 flex flex-col min-h-0">
          <div className="px-6 py-3 border-b border-ink-700 text-xs uppercase tracking-widest text-ink-400">
            Event timeline
          </div>
          <div ref={evRef} className="flex-1 overflow-auto px-6 py-3 space-y-1 font-mono text-[12px]">
            {events.length === 0 ? (
              <div className="text-ink-500">Waiting for events…</div>
            ) : (
              events.map((ev, i) => (
                <div key={ev.id ?? i} className="flex gap-2">
                  <span className="text-ink-500">{new Date(ev.created_at).toLocaleTimeString()}</span>
                  <span className={KIND_COLOR[ev.kind] ?? "text-ink-200"}>{ev.kind}</span>
                  <span className="text-ink-400">{agentName(ev.agent_id)}</span>
                  <span className="text-ink-200 truncate">
                    {ev.kind === "agent_finish"
                      ? (ev.payload?.output ?? "").slice(0, 200)
                      : ev.kind === "agent_message"
                      ? `→ ${ev.payload?.to_node}: ${String(ev.payload?.content ?? "").slice(0, 160)}`
                      : ev.kind === "message"
                      ? `${ev.payload?.direction} ${ev.payload?.channel}: ${ev.payload?.content?.slice(0, 160)}`
                      : ev.kind === "tool_call"
                      ? `${ev.payload?.tool_name}(${(() => {
                          const a = ev.payload?.args;
                          const s = a == null ? "" : typeof a === "string" ? a : JSON.stringify(a);
                          return s.slice(0, 120);
                        })()})`
                      : JSON.stringify(ev.payload ?? {}).slice(0, 200)}
                  </span>
                </div>
              ))
            )}
          </div>
        </section>
        <aside className="overflow-auto p-6 space-y-5 bg-ink-900/40">
          <div>
            <div className="text-xs uppercase tracking-widest text-ink-400 mb-2">Token / cost</div>
            <div className="card text-sm space-y-2">
              <div className="flex justify-between">
                <span className="text-ink-400">prompt</span>
                <span>{tokens?.totals.prompt_tokens ?? 0}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-400">completion</span>
                <span>{tokens?.totals.completion_tokens ?? 0}</span>
              </div>
              <div className="flex justify-between font-semibold border-t border-ink-700 pt-2">
                <span>total</span>
                <span>{tokens?.totals.total_tokens ?? 0}</span>
              </div>
              <div className="flex justify-between text-accent font-mono">
                <span>cost</span>
                <span>${(tokens?.totals.cost_usd ?? 0).toFixed(5)}</span>
              </div>
            </div>
            {tokens && Object.keys(tokens.by_agent).length > 0 && (
              <div className="mt-3 space-y-1 text-xs">
                {Object.values(tokens.by_agent).map((row) => (
                  <div key={row.agent_id} className="flex justify-between text-ink-300">
                    <span>{agentName(row.agent_id)}</span>
                    <span className="font-mono">
                      {row.total_tokens} · ${row.cost_usd.toFixed(5)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
          <div>
            <div className="text-xs uppercase tracking-widest text-ink-400 mb-2">Messages</div>
            <div className="card space-y-2 max-h-80 overflow-auto text-sm">
              {messages.length === 0 ? (
                <div className="text-ink-500">No messages yet.</div>
              ) : (
                messages.map((m) => (
                  <div key={m.id} className="border-b border-ink-700/70 pb-2 last:border-0 last:pb-0">
                    <div className="text-[10px] uppercase tracking-widest text-ink-400">
                      {m.channel} · {m.direction}
                    </div>
                    <div className="whitespace-pre-wrap text-ink-200">{m.content}</div>
                  </div>
                ))
              )}
            </div>
          </div>
          <div>
            <div className="text-xs uppercase tracking-widest text-ink-400 mb-2">Final output</div>
            <div className="card text-sm whitespace-pre-wrap">
              {(run.output as any)?.final_output ?? <span className="text-ink-500">Pending…</span>}
            </div>
          </div>
        </aside>
      </div>
    </>
  );
}
