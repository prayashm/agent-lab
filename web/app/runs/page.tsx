"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, type Run, type Workflow } from "@/lib/api";
import { PageHeader } from "@/components/page-header";
import { Activity, Trash2 } from "lucide-react";

const PILL: Record<string, string> = {
  pending: "pill",
  running: "pill-warn",
  completed: "pill-ok",
  failed: "pill-err",
  cancelled: "pill",
};

const FINISHED = new Set(["completed", "failed", "cancelled"]);

export default function RunsPage() {
  const [runs, setRuns] = useState<Run[]>([]);
  const [workflows, setWorkflows] = useState<Record<string, Workflow>>({});
  const [loading, setLoading] = useState(true);
  const [clearing, setClearing] = useState(false);

  const refresh = async () => {
    const [r, ws] = await Promise.all([api.listRuns(), api.listWorkflows()]);
    setRuns(r);
    const map: Record<string, Workflow> = {};
    for (const w of ws) map[w.id] = w;
    setWorkflows(map);
    setLoading(false);
  };

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 4000);
    return () => clearInterval(t);
  }, []);

  const deleteRun = async (e: React.MouseEvent, id: string) => {
    e.preventDefault();
    e.stopPropagation();
    await api.deleteRun(id);
    setRuns((prev) => prev.filter((r) => r.id !== id));
  };

  const clearFinished = async () => {
    setClearing(true);
    await api.clearFinishedRuns();
    await refresh();
    setClearing(false);
  };

  const finishedCount = runs.filter((r) => FINISHED.has(r.status)).length;

  return (
    <>
      <PageHeader
        title="Activity"
        subtitle={`${runs.length} total`}
        actions={
          <div className="flex items-center gap-2">
            {finishedCount > 0 && (
              <button
                onClick={clearFinished}
                disabled={clearing}
                className="btn-ghost text-ink-400 flex items-center gap-1.5 text-sm"
              >
                <Trash2 size={14} />
                {clearing ? "Clearing…" : `Clear finished (${finishedCount})`}
              </button>
            )}
            <Link href="/workflows" className="btn">Start one</Link>
          </div>
        }
      />
      <div className="flex-1 overflow-auto px-8 py-6">
        {loading ? (
          <div className="space-y-2">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="card flex items-center gap-4">
                <div className="w-4 h-4 rounded-full bg-ink-700 animate-pulse shrink-0" />
                <div className="flex-1 space-y-2">
                  <div className="h-3 w-16 bg-ink-700 animate-pulse rounded" />
                  <div className="h-4 w-32 bg-ink-700 animate-pulse rounded" />
                </div>
                <div className="h-3 w-24 bg-ink-700 animate-pulse rounded" />
              </div>
            ))}
          </div>
        ) : runs.length === 0 ? (
          <div className="card text-ink-300">
            No activity yet. Open a workflow and hit Run.
          </div>
        ) : (
          <div className="space-y-2">
            {runs.map((r) => (
              <Link
                key={r.id}
                href={`/runs/${r.id}`}
                className="card flex items-center justify-between hover:border-accent transition-colors group"
              >
                <div className="flex items-center gap-4">
                  <Activity size={18} className="text-ink-400" />
                  <div>
                    <div className="font-mono text-xs text-ink-400">{r.id.slice(0, 8)}</div>
                    <div className="font-medium">
                      {workflows[r.workflow_id]?.name ?? r.workflow_id.slice(0, 8)}
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-3 text-xs text-ink-400">
                  <span className="pill">{r.trigger}</span>
                  <span className={PILL[r.status]}>{r.status}</span>
                  <span>{new Date(r.started_at).toLocaleString()}</span>
                  {FINISHED.has(r.status) && (
                    <button
                      onClick={(e) => deleteRun(e, r.id)}
                      className="opacity-0 group-hover:opacity-100 transition-opacity text-ink-500 hover:text-red-400 p-1 -mr-1"
                      title="Delete run"
                    >
                      <Trash2 size={14} />
                    </button>
                  )}
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </>
  );
}
