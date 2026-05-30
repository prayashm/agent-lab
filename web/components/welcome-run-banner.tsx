"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { X } from "lucide-react";
import { api, type Workflow } from "@/lib/api";

const DEMO_INPUT =
  "Stripe degradation reported — Pix transactions failing for enterprise merchants in Brazil " +
  "for the past 30 minutes. 3 merchants escalated. Investigate and prepare an incident brief.";

const COUNTDOWN_FROM = 5;

type Phase = "countdown" | "firing" | "started" | "dismissed";

export function WelcomeRunBanner() {
  const [phase, setPhase] = useState<Phase | null>(null);
  const [seconds, setSeconds] = useState(COUNTDOWN_FROM);
  const [runId, setRunId] = useState<string | null>(null);
  const firedRef = useRef(false);

  useEffect(() => {
    if (localStorage.getItem("welcome-run-done")) return;
    setPhase("countdown");
    setSeconds(COUNTDOWN_FROM);
  }, []);

  // Tick the countdown down
  useEffect(() => {
    if (phase !== "countdown") return;
    if (seconds <= 0) {
      setPhase("firing");
      return;
    }
    const t = setTimeout(() => setSeconds((s) => s - 1), 1000);
    return () => clearTimeout(t);
  }, [phase, seconds]);

  // Fire the run once countdown finishes
  useEffect(() => {
    if (phase !== "firing" || firedRef.current) return;
    firedRef.current = true;

    (async () => {
      try {
        const workflows = await api.listWorkflows();
        const template = workflows.find(
          (w: Workflow) => w.is_template && w.name === "Provider Incident Brief"
        );
        if (!template) { setPhase("dismissed"); return; }
        const run = await api.startRun(template.id, DEMO_INPUT);
        localStorage.setItem("welcome-run-done", "1");
        setRunId(run.id);
        setPhase("started");
      } catch {
        setPhase("dismissed");
      }
    })();
  }, [phase]);

  if (!phase || phase === "dismissed") return null;

  return (
    <div className="fixed top-4 right-4 z-50 flex items-center gap-2.5 rounded-lg border border-ink-600 bg-ink-800/95 px-3 py-2 shadow-xl text-sm backdrop-blur transition-all">
      {phase === "countdown" && (
        <>
          <span className="w-1.5 h-1.5 rounded-full bg-ink-400 shrink-0" />
          <span className="text-ink-300 tabular-nums">
            Demo run starting in <span className="text-ink-100 font-medium">{seconds}s</span>
          </span>
          <button
            className="btn-ghost px-1 py-0.5 ml-1"
            onClick={() => {
              localStorage.setItem("welcome-run-done", "1");
              setPhase("dismissed");
            }}
            aria-label="Dismiss"
          >
            <X size={12} />
          </button>
        </>
      )}
      {phase === "firing" && (
        <>
          <span className="w-1.5 h-1.5 rounded-full bg-accent shrink-0 animate-pulse" />
          <span className="text-ink-300">Starting demo run…</span>
        </>
      )}
      {phase === "started" && runId && (
        <>
          <span className="w-1.5 h-1.5 rounded-full bg-accent shrink-0 animate-pulse" />
          <Link
            href={`/runs/${runId}`}
            className="text-ink-200 hover:text-ink-50 transition-colors"
          >
            demo run started →
          </Link>
          <button
            className="btn-ghost px-1 py-0.5"
            onClick={() => setPhase("dismissed")}
            aria-label="Dismiss"
          >
            <X size={12} />
          </button>
        </>
      )}
    </div>
  );
}
