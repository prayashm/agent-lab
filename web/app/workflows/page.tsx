"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, type Workflow } from "@/lib/api";
import { PageHeader } from "@/components/page-header";
import { Plus, Trash2, X } from "lucide-react";

export default function WorkflowsPage() {
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [creating, setCreating] = useState(false);

  const refresh = async () => {
    setLoading(true);
    setWorkflows(await api.listWorkflows());
    setLoading(false);
  };
  useEffect(() => {
    refresh();
  }, []);

  const openModal = () => {
    setNewName("");
    setNewDesc("");
    setShowModal(true);
  };

  const closeModal = () => setShowModal(false);

  const create = async () => {
    if (!newName.trim()) return;
    setCreating(true);
    try {
      const wf = await api.createWorkflow({
        name: newName.trim(),
        description: newDesc.trim(),
        graph: { entry: "", max_iters: 10, nodes: [], edges: [] },
        is_template: false,
      });
      location.href = `/workflows/${wf.id}`;
    } finally {
      setCreating(false);
    }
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
          <button className="btn-primary" onClick={openModal}>
            <Plus size={14} /> New workflow
          </button>
        }
      />
      <div className="flex-1 overflow-auto px-8 py-6">
        {loading ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {[1, 2, 3].map((i) => (
              <div key={i} className="card space-y-3">
                <div className="h-4 w-2/3 bg-ink-700 animate-pulse rounded" />
                <div className="h-3 w-full bg-ink-700 animate-pulse rounded" />
                <div className="h-3 w-1/2 bg-ink-700 animate-pulse rounded" />
              </div>
            ))}
          </div>
        ) : (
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
        )}
      </div>
      {showModal && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-xl border border-ink-700 bg-ink-900 shadow-2xl">
            <div className="flex items-center justify-between border-b border-ink-700 px-6 py-4">
              <h2 className="text-lg font-semibold">New workflow</h2>
              <button className="btn-ghost" onClick={closeModal} aria-label="Close">
                <X size={16} />
              </button>
            </div>
            <div className="px-6 py-5 space-y-4">
              <div>
                <label className="label">Name</label>
                <input
                  className="input"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="My workflow"
                  autoFocus
                  onKeyDown={(e) => e.key === "Enter" && create()}
                />
              </div>
              <div>
                <label className="label">Description <span className="text-ink-400 normal-case tracking-normal">(optional)</span></label>
                <input
                  className="input"
                  value={newDesc}
                  onChange={(e) => setNewDesc(e.target.value)}
                  placeholder="What does this workflow do?"
                  onKeyDown={(e) => e.key === "Enter" && create()}
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 border-t border-ink-700 px-6 py-3">
              <button className="btn" onClick={closeModal}>Cancel</button>
              <button
                className="btn-primary"
                onClick={create}
                disabled={creating || !newName.trim()}
              >
                {creating ? "Creating…" : "Create"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
