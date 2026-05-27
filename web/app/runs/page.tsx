"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, type Run, type Workflow } from "@/lib/api";
import { PageHeader } from "@/components/page-header";
import { Activity } from "lucide-react";

const PILL: Record<string, string> = {
  pending: "pill",
  running: "pill-warn",
  completed: "pill-ok",
  failed: "pill-err",
  cancelled: "pill",
};

export default function RunsPage() {
  const [runs, setRuns] = useState<Run[]>([]);
  const [workflows, setWorkflows] = useState<Record<string, Workflow>>({});
  const [loading, setLoading] = useState(true);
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

  return (
    <>
      <PageHeader
        title="Activity"
        subtitle={`${runs.length} total`}
        actions={<Link href="/workflows" className="btn">Start one</Link>}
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
                className="card flex items-center justify-between hover:border-accent transition-colors"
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
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </>
  );
}
