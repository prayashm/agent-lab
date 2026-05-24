"use client";

import { useEffect, useState } from "react";
import { api, type Settings } from "@/lib/api";
import { PageHeader } from "@/components/page-header";
import { Check, KeyRound } from "lucide-react";

export default function SettingsPage() {
  const [s, setS] = useState<Settings | null>(null);
  const [openrouter, setOpenrouter] = useState("");
  const [tg, setTg] = useState("");
  const [model, setModel] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<number | null>(null);

  useEffect(() => {
    api.getSettings().then((v) => {
      setS(v);
      setModel(v.default_model);
    });
  }, []);

  const save = async () => {
    setSaving(true);
    const payload: any = { default_model: model };
    if (openrouter) payload.openrouter_api_key = openrouter;
    if (tg) payload.telegram_bot_token = tg;
    const next = await api.updateSettings(payload);
    setS(next);
    setOpenrouter("");
    setTg("");
    setSaving(false);
    setSavedAt(Date.now());
    setTimeout(() => setSavedAt(null), 2500);
  };

  return (
    <>
      <PageHeader
        title="Settings"
        subtitle="BYOK: bring your own keys"
        actions={
          <button className="btn-primary" onClick={save} disabled={saving || !s}>
            {saving ? "Saving…" : savedAt ? <><Check size={14} /> Saved</> : "Save"}
          </button>
        }
      />
      <div className="flex-1 overflow-auto px-8 py-6 max-w-2xl space-y-5">
        <div className="card">
          <div className="flex items-center gap-2 mb-3">
            <KeyRound size={16} className="text-ink-300" />
            <h2 className="font-semibold">OpenRouter API key</h2>
            {s?.openrouter_api_key_set ? <span className="pill-ok">set</span> : <span className="pill-warn">missing</span>}
          </div>
          <p className="text-sm text-ink-300 mb-2">
            Used as the LLM provider for all agents. Get a key at{" "}
            <a className="text-accent underline" href="https://openrouter.ai/keys" target="_blank" rel="noreferrer">
              openrouter.ai/keys
            </a>.
          </p>
          <input
            type="password"
            className="input font-mono"
            placeholder={s?.openrouter_api_key_set ? "•••••••••• (leave blank to keep)" : "sk-or-..."}
            value={openrouter}
            onChange={(e) => setOpenrouter(e.target.value)}
          />
        </div>

        <div className="card">
          <div className="flex items-center gap-2 mb-3">
            <KeyRound size={16} className="text-ink-300" />
            <h2 className="font-semibold">Telegram bot token</h2>
            {s?.telegram_bot_token_set ? <span className="pill-ok">set</span> : <span className="pill-warn">missing</span>}
          </div>
          <p className="text-sm text-ink-300 mb-2">
            Create a bot with{" "}
            <a className="text-accent underline" href="https://t.me/BotFather" target="_blank" rel="noreferrer">
              @BotFather
            </a>{" "}
            and paste the token here. Then DM your bot to start a workflow.
          </p>
          <input
            type="password"
            className="input font-mono"
            placeholder={s?.telegram_bot_token_set ? "•••••••••• (leave blank to keep)" : "123456:ABC-..."}
            value={tg}
            onChange={(e) => setTg(e.target.value)}
          />
        </div>

        <div className="card">
          <h2 className="font-semibold mb-2">Default model</h2>
          <p className="text-sm text-ink-300 mb-2">
            LiteLLM-style identifier. New agents start with this.
          </p>
          <input className="input font-mono text-xs" value={model} onChange={(e) => setModel(e.target.value)} />
          <div className="mt-2 text-[11px] text-ink-400">
            Examples: <code>openrouter/moonshotai/kimi-k2</code>,{" "}
            <code>openrouter/minimax/minimax-m1</code>, <code>openrouter/anthropic/claude-3.5-sonnet</code>.
          </div>
        </div>

        <div className="card text-sm text-ink-300">
          <h2 className="font-semibold text-ink-100 mb-2">Tools registered</h2>
          <div className="flex flex-wrap gap-1.5">
            {(s?.available_tools ?? []).map((t) => (
              <span key={t} className="pill font-mono text-[11px]">{t}</span>
            ))}
          </div>
        </div>
      </div>
    </>
  );
}
