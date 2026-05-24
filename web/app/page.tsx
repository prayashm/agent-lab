import Link from "next/link";

export default function Home() {
  return (
    <div className="flex-1 flex items-center justify-center px-8">
      <div className="max-w-2xl">
        <div className="text-xs uppercase tracking-widest text-accent mb-3">
          AI Agent Orchestration Platform
        </div>
        <h1 className="text-4xl font-semibold tracking-tight mb-4">
          Build agents. Wire them up. Watch them work.
        </h1>
        <p className="text-ink-300 text-lg leading-relaxed">
          Create AI agents, configure their behavior, and connect them into collaborative
          workflows that run on a real Temporal-backed runtime. One agent is reachable via
          Telegram so you can talk to it.
        </p>
        <div className="mt-8 flex gap-3">
          <Link href="/agents" className="btn-primary">
            Manage Agents
          </Link>
          <Link href="/workflows" className="btn">
            Browse Workflows
          </Link>
          <Link href="/settings" className="btn-ghost">
            Setup keys →
          </Link>
        </div>
        <div className="mt-12 grid grid-cols-3 gap-3">
          {[
            { k: "Runtime", v: "Pydantic AI + LiteLLM" },
            { k: "Orchestrator", v: "Temporal" },
            { k: "Channel", v: "Telegram" },
          ].map((x) => (
            <div key={x.k} className="card">
              <div className="text-[11px] uppercase tracking-widest text-ink-400">{x.k}</div>
              <div className="mt-1 font-medium">{x.v}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
