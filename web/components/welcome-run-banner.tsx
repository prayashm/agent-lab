"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { X } from "lucide-react";
import { api, type Workflow } from "@/lib/api";

const DEMO_INPUT =
  "Stripe degradation reported — Pix transactions failing for enterprise merchants in Brazil " +
  "for the past 30 minutes. 3 merchants escalated. Investigate and prepare an incident brief.";

export function WelcomeRunBanner() {
  const [runId, setRunId] = useState<string | null>(null);

  useEffect(() => {
    if (localStorage.getItem("welcome-run-done")) return;
    localStorage.setItem("welcome-run-done", "1");

    (async () => {
      try {
        const workflows = await api.listWorkflows();
        const template = workflows.find(
          (w: Workflow) => w.is_template && w.name === "Provider Incident Brief"
        );
        if (!template) return;
        const run = await api.startRun(template.id, DEMO_INPUT);
        setRunId(run.id);
      } catch {
        // silent no-op
      }
    })();
  }, []);

  if (!runId) return null;

  return (
    <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-50 flex items-center gap-3 rounded-xl border border-ink-600 bg-ink-800 px-4 py-3 shadow-2xl text-sm">
      <span className="w-2 h-2 rounded-full bg-accent shrink-0 animate-pulse" />
      <span className="text-ink-200">
        Demo workflow started —
      </span>
      <Link
        href={`/runs/${runId}`}
        className="text-accent hover:text-accent-soft font-medium transition-colors"
      >
        View live run →
      </Link>
      <button
        className="btn-ghost ml-1 px-1"
        onClick={() => setRunId(null)}
        aria-label="Dismiss"
      >
        <X size={14} />
      </button>
    </div>
  );
}
