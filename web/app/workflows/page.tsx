"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, type Workflow } from "@/lib/api";
import { PageHeader } from "@/components/page-header";
import { Plus, Trash2 } from "lucide-react";

export default function WorkflowsPage() {
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const refresh = async () => setWorkflows(await api.listWorkflows());
  useEffect(() => {
    refresh();
  }, []);

  const create = async () => {
    const name = prompt("Workflow name?");
    if (!name) return;
    const wf = await api.createWorkflow({
      name,
      description: "",
      graph: { entry: "", max_iters: 10, nodes: [], edges: [] },
      is_template: false,
    });
    location.href = `/workflows/${wf.id}`;
  };

  const remove = async (id: string) => {
    if (!confirm("Delete workflow?")) return;
    await api.deleteWorkflow(id);
    await refresh();
  };

  return (
    <>
      <PageHeader
        title="Workflows"
        subtitle="Visual builder for multi-agent flows"
        actions={
          <button className="btn-primary" onClick={create}>
            <Plus size={14} /> New workflow
          </button>
        }
      />
      <div className="flex-1 overflow-auto px-8 py-6">
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {workflows.map((w) => (
            <Link
              href={`/workflows/${w.id}`}
              key={w.id}
              className="card hover:border-accent transition-colors group"
            >
              <div className="flex items-start justify-between">
                <div>
                  <div className="font-semibold flex items-center gap-2">
                    {w.name}
                    {w.is_template ? <span className="pill-warn">template</span> : null}
                  </div>
                  <div className="text-xs text-ink-400 mt-1">{w.description}</div>
                </div>
                <button
                  className="btn-ghost text-red-300 opacity-0 group-hover:opacity-100"
                  onClick={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    remove(w.id);
                  }}
                >
                  <Trash2 size={14} />
                </button>
              </div>
              <div className="mt-3 text-xs text-ink-400">
                {(w.graph.nodes?.length ?? 0)} nodes · {(w.graph.edges?.length ?? 0)} edges
              </div>
            </Link>
          ))}
        </div>
      </div>
    </>
  );
}
