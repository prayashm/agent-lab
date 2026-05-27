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

    const t = setTimeout(async () => {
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
    }, 4000);

    return () => clearTimeout(t);
  }, []);

  if (!runId) return null;

  return (
    <div className="fixed top-4 right-4 z-50 flex items-center gap-2.5 rounded-lg border border-ink-600 bg-ink-800/95 px-3 py-2 shadow-xl text-sm backdrop-blur">
      <span className="w-1.5 h-1.5 rounded-full bg-accent shrink-0 animate-pulse" />
      <Link
        href={`/runs/${runId}`}
        className="text-ink-200 hover:text-ink-50 transition-colors"
      >
        a run just started →
      </Link>
      <button
        className="btn-ghost px-1 py-0.5"
        onClick={() => setRunId(null)}
        aria-label="Dismiss"
      >
        <X size={12} />
      </button>
    </div>
  );
}
