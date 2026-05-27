import Link from "next/link";
import { WelcomeRunBanner } from "@/components/welcome-run-banner";

export default function Home() {
  return (
    <div className="flex-1 overflow-y-auto px-8 py-12">
      <div className="max-w-3xl mx-auto space-y-16">

        {/* Hero */}
        <section>
          <div className="text-xs uppercase tracking-widest text-accent mb-3">
            agentlab AI Challenge Submission
          </div>
          <h1 className="text-4xl font-semibold tracking-tight mb-4">
            A working AI agent orchestration system — built end to end.
          </h1>
          <p className="text-ink-300 text-lg leading-relaxed max-w-2xl">
            Agents run on a real Temporal workflow engine. Workflows are built visually.
            Every run streams live events. One agent is reachable over Telegram. Token costs
            are tracked per run. This is not a mockup.
          </p>
          <div className="mt-8 flex gap-3 flex-wrap">
            <Link href="/agents" className="btn-primary">
              Configure Agents
            </Link>
            <Link href="/workflows" className="btn">
              Build Workflows
            </Link>
            <Link href="/runs" className="btn">
              View Runs
            </Link>
            <Link href="/settings" className="btn-ghost">
              Setup API keys →
            </Link>
          </div>
        </section>

        {/* How it works */}
        <section>
          <div className="text-xs uppercase tracking-widest text-ink-400 mb-6">
            How it works
          </div>
          <div className="grid grid-cols-3 gap-4">
            {[
              {
                step: "01",
                title: "Configure Agents",
                desc: "Define each agent's model, system prompt, tools, and guardrails. BYOK via settings.",
                href: "/agents",
                cta: "Open Agents →",
              },
              {
                step: "02",
                title: "Build a Workflow",
                desc: "Wire agents into a graph with React Flow. Set edge conditions and wait-for-input nodes.",
                href: "/workflows",
                cta: "Open Workflows →",
              },
              {
                step: "03",
                title: "Run & Monitor",
                desc: "Trigger a run and watch each step stream live over WebSocket. Token costs shown per run.",
                href: "/runs",
                cta: "Open Runs →",
              },
            ].map((x) => (
              <div key={x.step} className="card flex flex-col gap-3">
                <div className="text-2xl font-bold text-ink-600">{x.step}</div>
                <div className="font-semibold">{x.title}</div>
                <p className="text-sm text-ink-300 leading-relaxed flex-1">{x.desc}</p>
                <Link href={x.href} className="text-sm text-accent hover:text-accent-soft transition-colors">
                  {x.cta}
                </Link>
              </div>
            ))}
          </div>
        </section>

        {/* Capabilities */}
        <section>
          <div className="text-xs uppercase tracking-widest text-ink-400 mb-6">
            Capabilities
          </div>
          <div className="grid grid-cols-2 gap-3">
            {[
              {
                label: "Visual Workflow Builder",
                detail: "React Flow drag-and-drop graph editor with conditional edges",
              },
              {
                label: "Real Temporal Runtime",
                detail: "OrchestratorWorkflow executes node-by-node; durable, retryable",
              },
              {
                label: "Live Run Monitoring",
                detail: "WebSocket event stream per run — every agent step updates in real time",
              },
              {
                label: "Token & Cost Tracking",
                detail: "LiteLLM pricing lookups; prompt/completion tokens recorded per step",
              },
              {
                label: "Telegram Channel",
                detail: "Long-polling poller signals active workflows or starts new ones",
              },
              {
                label: "Multi-Agent Coordination",
                detail: "Arbitrary agent graphs with branching, looping, and fan-out",
              },
              {
                label: "Memory & Context",
                detail: "Full message history passed through each agent step in the run",
              },
              {
                label: "Guardrails",
                detail: "Output validators registered on each agent; violations trigger retries",
              },
            ].map((x) => (
              <div key={x.label} className="card flex gap-4 items-start">
                <div className="mt-0.5 w-1.5 h-1.5 rounded-full bg-accent shrink-0" />
                <div>
                  <div className="font-medium text-sm">{x.label}</div>
                  <div className="text-xs text-ink-400 mt-0.5">{x.detail}</div>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Tech stack */}
        <section>
          <div className="text-xs uppercase tracking-widest text-ink-400 mb-6">
            Stack
          </div>
          <div className="grid grid-cols-3 gap-3">
            {[
              { k: "Agent Runtime", v: "Pydantic AI" },
              { k: "Orchestrator", v: "Temporal" },
              { k: "Pricing / Models", v: "LiteLLM + OpenRouter" },
              { k: "Backend", v: "FastAPI + asyncpg" },
              { k: "Frontend", v: "Next.js + React Flow" },
              { k: "Channel", v: "Telegram Bot API" },
            ].map((x) => (
              <div key={x.k} className="card">
                <div className="text-[11px] uppercase tracking-widest text-ink-400">{x.k}</div>
                <div className="mt-1 font-medium text-sm">{x.v}</div>
              </div>
            ))}
          </div>
        </section>

      </div>
      <WelcomeRunBanner />
    </div>
  );
}
