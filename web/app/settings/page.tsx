"use client";

import { useEffect, useState } from "react";
import { api, type Settings } from "@/lib/api";
import { PageHeader } from "@/components/page-header";
import { AlertCircle, Check, KeyRound } from "lucide-react";

export default function SettingsPage() {
  const [s, setS] = useState<Settings | null>(null);
  const [openrouter, setOpenrouter] = useState("");
  const [tg, setTg] = useState("");
  const [model, setModel] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.getSettings()
      .then((v) => {
        setS(v);
        setModel(v.default_model);
      })
      .catch((e) => setError(`Could not load settings: ${e?.message ?? e}`));
  }, []);

  const save = async () => {
    setError(null);
    setSaving(true);
    try {
      const payload: any = {};
      if (model && model !== s?.default_model) payload.default_model = model;
      if (openrouter) payload.openrouter_api_key = openrouter;
      if (tg) payload.telegram_bot_token = tg;
      if (Object.keys(payload).length === 0) {
        setError("Nothing to save — fill in at least one field.");
        return;
      }
      const next = await api.updateSettings(payload);
      setS(next);
      setOpenrouter("");
      setTg("");
      setSavedAt(Date.now());
      setTimeout(() => setSavedAt(null), 2500);
    } catch (e: any) {
      setError(String(e?.message ?? e));
    } finally {
      setSaving(false);
    }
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
        {!s && !error ? (
          <>
            {[1, 2, 3].map((i) => (
              <div key={i} className="card space-y-3">
                <div className="h-4 w-1/3 bg-ink-700 animate-pulse rounded" />
                <div className="h-3 w-2/3 bg-ink-700 animate-pulse rounded" />
                <div className="h-9 w-full bg-ink-700 animate-pulse rounded" />
              </div>
            ))}
          </>
        ) : null}
        {error ? (
          <div className="card border-red-200 bg-red-50 text-red-700 flex items-start gap-2">
            <AlertCircle size={18} className="mt-0.5 shrink-0" />
            <div>
              <div className="font-semibold">Couldn’t save</div>
              <div className="text-sm font-mono break-all">{error}</div>
            </div>
          </div>
        ) : null}
        {s ? (
          <>
            <div className="card">
              <div className="flex items-center gap-2 mb-3">
                <KeyRound size={16} className="text-ink-300" />
                <h2 className="font-semibold">OpenRouter API key</h2>
                {s.openrouter_api_key_set ? <span className="pill-ok">set</span> : <span className="pill-warn">missing</span>}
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
                placeholder={s.openrouter_api_key_set ? "•••••••••• (leave blank to keep)" : "sk-or-..."}
                value={openrouter}
                onChange={(e) => setOpenrouter(e.target.value)}
              />
            </div>

            <div className="card">
              <div className="flex items-center gap-2 mb-3">
                <KeyRound size={16} className="text-ink-300" />
                <h2 className="font-semibold">Telegram bot token</h2>
                {s.telegram_bot_token_set ? <span className="pill-ok">set</span> : <span className="pill-warn">missing</span>}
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
                placeholder={s.telegram_bot_token_set ? "•••••••••• (leave blank to keep)" : "123456:ABC-..."}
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
                Examples: <code>openrouter/moonshotai/kimi-k2.6</code>,{" "}
                <code>openrouter/moonshotai/kimi-k2-thinking</code>,{" "}
                <code>openrouter/anthropic/claude-3.5-sonnet</code>.
              </div>
            </div>

            <div className="card text-sm text-ink-300">
              <h2 className="font-semibold text-ink-100 mb-2">Tools registered</h2>
              <div className="flex flex-wrap gap-1.5">
                {s.available_tools.map((t) => (
                  <span key={t} className="pill font-mono text-[11px]">{t}</span>
                ))}
              </div>
            </div>

            <div className="card text-sm">
              <h2 className="font-semibold mb-1">Demo</h2>
              <p className="text-ink-400 mb-3">Re-trigger the welcome run banner on next page load.</p>
              <button
                className="btn"
                onClick={() => {
                  localStorage.removeItem("welcome-run-done");
                  window.location.href = "/";
                }}
              >
                Reset welcome run
              </button>
            </div>
          </>
        ) : null}
      </div>
    </>
  );
}
