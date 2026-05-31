"use client";

import { useEffect, useState } from "react";
import { api, type Message, type OpsStaff } from "@/lib/api";
import { PageHeader } from "@/components/page-header";
import { Trash2, X } from "lucide-react";

export default function ChatPage() {
  const [staff, setStaff] = useState<OpsStaff[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(false);

  const refresh = async () => {
    const roster = await api.listOpsStaff(true);
    setStaff(roster);
    setSelected((cur) =>
      cur && roster.some((m) => m.chat_id === cur)
        ? cur
        : roster.length > 0
          ? roster[0].chat_id
          : null,
    );
  };

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 5000);
    return () => clearInterval(t);
  }, []);

  const loadMessages = () =>
    selected
      ? api.listMessages({ chat_id: selected, channel: "telegram" }).then(setMessages)
      : Promise.resolve(setMessages([]));

  useEffect(() => {
    if (!selected) {
      setMessages([]);
      return;
    }
    loadMessages();
    const t = setInterval(loadMessages, 3000);
    const ws = new WebSocket(api.allEventsUrl());
    ws.onopen = () => ws.send("hi");
    ws.onmessage = () => loadMessages();
    return () => {
      clearInterval(t);
      ws.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);

  const clearMessages = async () => {
    if (!confirm("Clear all Telegram message history? The on-call roster is kept.")) return;
    setBusy(true);
    try {
      await api.clearMessages({ channel: "telegram" });
      await loadMessages();
    } finally {
      setBusy(false);
    }
  };

  const clearRoster = async () => {
    if (!confirm("Unpair everyone? Members will need to /start the bot again to receive alerts."))
      return;
    setBusy(true);
    try {
      await api.clearOpsStaff();
      setSelected(null);
      await refresh();
    } finally {
      setBusy(false);
    }
  };

  const removeMember = async (m: OpsStaff) => {
    if (!confirm(`Remove ${m.display_name || m.chat_id} from the on-call roster?`)) return;
    setBusy(true);
    try {
      await api.removeOpsStaff(m.id);
      await refresh();
    } finally {
      setBusy(false);
    }
  };

  const selectedStaff = staff.find((m) => m.chat_id === selected);

  return (
    <>
      <PageHeader
        title="Ops Comms"
        subtitle="On-call roster + the incident alerts broadcast to each member over Telegram"
        actions={
          <>
            <button className="btn" onClick={clearMessages} disabled={busy}>
              <Trash2 size={14} /> Clear messages
            </button>
            <button
              className="btn text-red-300"
              onClick={clearRoster}
              disabled={busy || staff.length === 0}
            >
              <Trash2 size={14} /> Clear roster
            </button>
          </>
        }
      />
      <div className="flex-1 grid grid-cols-4 min-h-0 overflow-hidden">
        <aside className="border-r border-ink-700 overflow-auto p-3 space-y-1">
          <div className="flex items-center justify-between px-2 py-1">
            <span className="text-xs uppercase tracking-widest text-ink-400">On call</span>
            <span className="pill text-[11px]">{staff.length}</span>
          </div>
          {staff.length === 0 ? (
            <div className="text-ink-500 text-sm p-3">
              No one is on call yet. Send <span className="font-mono">/start</span> to the Telegram
              bot to pair as Ops Staff.
            </div>
          ) : (
            staff.map((m) => (
              <div
                key={m.id}
                className={
                  "group flex items-center rounded-md transition-colors " +
                  (selected === m.chat_id ? "bg-ink-700" : "hover:bg-ink-800")
                }
              >
                <button
                  onClick={() => setSelected(m.chat_id)}
                  className="flex-1 text-left px-3 py-2 text-sm min-w-0"
                >
                  <div className="flex items-center gap-2">
                    <span className="h-2 w-2 rounded-full bg-emerald-400 shrink-0" />
                    <span className="text-ink-100 truncate">
                      {m.display_name || `chat ${m.chat_id}`}
                    </span>
                  </div>
                  <div className="text-[11px] text-ink-500 font-mono pl-4 truncate">
                    {m.username ? `@${m.username}` : m.chat_id}
                  </div>
                </button>
                <button
                  onClick={() => removeMember(m)}
                  disabled={busy}
                  title="Remove from roster"
                  className="px-2 text-ink-500 hover:text-red-300 opacity-0 group-hover:opacity-100"
                >
                  <X size={14} />
                </button>
              </div>
            ))
          )}
        </aside>
        <section className="col-span-3 flex flex-col min-h-0">
          {selectedStaff && (
            <div className="border-b border-ink-700 px-8 py-3 text-sm text-ink-300">
              Broadcasts delivered to{" "}
              <span className="text-ink-100">
                {selectedStaff.display_name || `chat ${selectedStaff.chat_id}`}
              </span>
            </div>
          )}
          <div className="flex-1 overflow-auto px-8 py-6 space-y-3 flex flex-col">
            {messages.length === 0 ? (
              <div className="text-ink-500">
                {selected
                  ? "No alerts delivered to this member yet. Run the Incident Detection demo to broadcast one."
                  : "Select an on-call member to see their alert thread."}
              </div>
            ) : (
              messages.map((m) => (
                <div
                  key={m.id}
                  className={
                    "max-w-2xl rounded-2xl px-4 py-2 text-sm whitespace-pre-wrap " +
                    (m.direction === "inbound"
                      ? "bg-ink-800 self-start"
                      : "bg-accent/20 border border-accent/40 self-end ml-auto")
                  }
                >
                  <div className="text-[10px] uppercase tracking-widest text-ink-400">
                    {m.direction === "outbound" ? "alert" : "reply"} ·{" "}
                    {new Date(m.created_at).toLocaleTimeString()}
                  </div>
                  <div>{m.content}</div>
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </>
  );
}
