"use client";

import { useEffect, useState } from "react";
import { api, type Binding, type Message } from "@/lib/api";
import { PageHeader } from "@/components/page-header";

export default function ChatPage() {
  const [bindings, setBindings] = useState<Binding[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);

  const refresh = async () => {
    const b = await api.listBindings();
    setBindings(b);
    if (!selected && b.length > 0) setSelected(b[0].chat_id);
  };

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 5000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    if (!selected) return;
    const load = () => api.listMessages({ chat_id: selected, channel: "telegram" }).then(setMessages);
    load();
    const t = setInterval(load, 3000);
    const ws = new WebSocket(api.allEventsUrl());
    ws.onopen = () => ws.send("hi");
    ws.onmessage = () => load();
    return () => {
      clearInterval(t);
      ws.close();
    };
  }, [selected]);

  return (
    <>
      <PageHeader
        title="Chat"
        subtitle="Mirror of Telegram conversations bound to workflows"
      />
      <div className="flex-1 grid grid-cols-4 min-h-0 overflow-hidden">
        <aside className="border-r border-ink-700 overflow-auto p-3 space-y-1">
          <div className="text-xs uppercase tracking-widest text-ink-400 px-2 py-1">Chats</div>
          {bindings.length === 0 ? (
            <div className="text-ink-500 text-sm p-3">No bindings yet. Message the bot to create one.</div>
          ) : (
            bindings.map((b) => (
              <button
                key={b.id}
                onClick={() => setSelected(b.chat_id)}
                className={
                  "w-full text-left rounded-md px-3 py-2 text-sm transition-colors " +
                  (selected === b.chat_id ? "bg-ink-700" : "hover:bg-ink-800")
                }
              >
                <div className="font-mono text-xs text-ink-300">chat {b.chat_id}</div>
                <div className="text-[11px] text-ink-500">{b.channel}</div>
              </button>
            ))
          )}
        </aside>
        <section className="col-span-3 flex flex-col min-h-0">
          <div className="flex-1 overflow-auto px-8 py-6 space-y-3">
            {messages.length === 0 ? (
              <div className="text-ink-500">Select a chat to see messages.</div>
            ) : (
              messages.map((m) => (
                <div
                  key={m.id}
                  className={
                    "max-w-2xl rounded-2xl px-4 py-2 text-sm whitespace-pre-wrap " +
                    (m.direction === "inbound"
                      ? "bg-ink-800 self-start"
                      : "bg-accent/20 border border-accent/40 ml-auto")
                  }
                >
                  <div className="text-[10px] uppercase tracking-widest text-ink-400">
                    {m.direction} · {new Date(m.created_at).toLocaleTimeString()}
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
