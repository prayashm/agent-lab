"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import {
  Background,
  Controls,
  type Edge,
  MiniMap,
  type Node,
  ReactFlow,
  ReactFlowProvider,
  addEdge,
  applyEdgeChanges,
  applyNodeChanges,
  type Connection,
  type EdgeChange,
  type NodeChange,
} from "@xyflow/react";
import { api, type Agent, type Workflow, type WorkflowGraph } from "@/lib/api";
import { PageHeader } from "@/components/page-header";
import { Play, Save, Trash2 } from "lucide-react";

type AnyNode = Node<{ label: string; agent_id: string; config?: Record<string, unknown> }>;
type AnyEdge = Edge<{ condition?: Record<string, unknown> }>;

function graphToFlow(graph: WorkflowGraph, agents: Agent[]): { nodes: AnyNode[]; edges: AnyEdge[] } {
  const agentName = (id: string) => agents.find((a) => a.id === id)?.name ?? id.slice(0, 8);
  const nodes: AnyNode[] = (graph.nodes ?? []).map((n) => ({
    id: n.id,
    position: { x: n.x ?? 0, y: n.y ?? 0 },
    data: {
      label: n.label ?? agentName(n.agent_id),
      agent_id: n.agent_id,
      config: n.config ?? {},
    },
    style: {
      background: "#181d28",
      border: "1px solid #3a4254",
      color: "#eceef2",
      borderRadius: 10,
      padding: 10,
      minWidth: 160,
    },
  }));
  const edges: AnyEdge[] = (graph.edges ?? []).map((e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    label: e.label || (e.condition?.type === "always" ? "" : (e.condition as any)?.type),
    data: { condition: e.condition },
    animated: true,
    style: { stroke: "#737e92" },
  }));
  return { nodes, edges };
}

function flowToGraph(nodes: AnyNode[], edges: AnyEdge[], entry: string, max_iters: number): WorkflowGraph {
  return {
    entry,
    max_iters,
    nodes: nodes.map((n) => ({
      id: n.id,
      agent_id: n.data.agent_id,
      label: n.data.label,
      x: n.position.x,
      y: n.position.y,
      config: n.data.config ?? {},
    })),
    edges: edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      label: (e.label as string) ?? "",
      condition: e.data?.condition ?? { type: "always" },
    })),
  };
}

export default function WorkflowEditorPage() {
  const router = useRouter();
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [wf, setWf] = useState<Workflow | null>(null);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [nodes, setNodes] = useState<AnyNode[]>([]);
  const [edges, setEdges] = useState<AnyEdge[]>([]);
  const [entry, setEntry] = useState("");
  const [maxIters, setMaxIters] = useState(10);
  const [selected, setSelected] = useState<{ kind: "node" | "edge"; id: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [runInput, setRunInput] = useState("");

  useEffect(() => {
    (async () => {
      const [w, ag] = await Promise.all([api.getWorkflow(id), api.listAgents()]);
      setWf(w);
      setAgents(ag);
      const { nodes: n, edges: e } = graphToFlow(w.graph ?? {}, ag);
      setNodes(n);
      setEdges(e);
      setEntry(w.graph?.entry ?? n[0]?.id ?? "");
      setMaxIters(w.graph?.max_iters ?? 10);
    })();
  }, [id]);

  const onNodesChange = useCallback(
    (changes: NodeChange[]) => setNodes((nds) => applyNodeChanges(changes, nds) as AnyNode[]),
    [],
  );
  const onEdgesChange = useCallback(
    (changes: EdgeChange[]) => setEdges((eds) => applyEdgeChanges(changes, eds) as AnyEdge[]),
    [],
  );
  const onConnect = useCallback(
    (conn: Connection) =>
      setEdges((eds) =>
        addEdge(
          {
            ...conn,
            id: `e_${Math.random().toString(36).slice(2, 8)}`,
            data: { condition: { type: "always" } },
            label: "always",
            animated: true,
            style: { stroke: "#737e92" },
          } as AnyEdge,
          eds,
        ) as AnyEdge[],
      ),
    [],
  );

  const addNode = () => {
    if (agents.length === 0) return;
    const id = `n_${Math.random().toString(36).slice(2, 8)}`;
    setNodes((n) => [
      ...n,
      {
        id,
        position: { x: 80 + n.length * 40, y: 80 + n.length * 40 },
        data: { label: agents[0].name, agent_id: agents[0].id, config: {} },
        style: {
          background: "#181d28",
          border: "1px solid #3a4254",
          color: "#eceef2",
          borderRadius: 10,
          padding: 10,
          minWidth: 160,
        },
      },
    ]);
  };

  const removeSelected = () => {
    if (!selected) return;
    if (selected.kind === "node") {
      setNodes((n) => n.filter((x) => x.id !== selected.id));
      setEdges((e) => e.filter((x) => x.source !== selected.id && x.target !== selected.id));
    } else {
      setEdges((e) => e.filter((x) => x.id !== selected.id));
    }
    setSelected(null);
  };

  const save = async () => {
    setSaving(true);
    try {
      const graph = flowToGraph(nodes, edges, entry || nodes[0]?.id || "", maxIters);
      await api.updateWorkflow(id, { graph });
    } finally {
      setSaving(false);
    }
  };

  const run = async () => {
    await save();
    const r = await api.startRun(id, runInput || "Run this workflow now.");
    router.push(`/runs/${r.id}`);
  };

  const selectedNode = useMemo(
    () => (selected?.kind === "node" ? nodes.find((n) => n.id === selected.id) : null),
    [selected, nodes],
  );
  const selectedEdge = useMemo(
    () => (selected?.kind === "edge" ? edges.find((e) => e.id === selected.id) : null),
    [selected, edges],
  );

  if (!wf) return <div className="p-8 text-ink-400">Loading…</div>;

  return (
    <>
      <PageHeader
        title={wf.name}
        subtitle={wf.description}
        actions={
          <>
            <input
              className="input w-64"
              placeholder="Run input…"
              value={runInput}
              onChange={(e) => setRunInput(e.target.value)}
            />
            <button className="btn" onClick={save} disabled={saving}>
              <Save size={14} /> {saving ? "Saving…" : "Save"}
            </button>
            <button className="btn-primary" onClick={run}>
              <Play size={14} /> Run
            </button>
          </>
        }
      />
      <div className="flex-1 flex min-h-0">
        <div className="flex-1 min-w-0 relative">
          <ReactFlowProvider>
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onNodeClick={(_, n) => setSelected({ kind: "node", id: n.id })}
              onEdgeClick={(_, e) => setSelected({ kind: "edge", id: e.id })}
              onPaneClick={() => setSelected(null)}
              fitView
              proOptions={{ hideAttribution: true }}
            >
              <Background color="#262c3b" gap={20} />
              <MiniMap pannable zoomable className="!bg-ink-900" />
              <Controls className="!bg-ink-800 !border-ink-700" />
            </ReactFlow>
          </ReactFlowProvider>
          <div className="absolute top-3 left-3 flex gap-2 z-10">
            <button className="btn" onClick={addNode}>+ Node</button>
            {selected ? (
              <button className="btn text-red-300" onClick={removeSelected}>
                <Trash2 size={14} /> Delete
              </button>
            ) : null}
          </div>
        </div>
        <aside className="w-80 border-l border-ink-700 bg-ink-900/70 p-4 overflow-auto">
          <div className="text-xs uppercase tracking-widest text-ink-400 mb-3">Properties</div>
          {!selected && (
            <div className="space-y-3">
              <div>
                <label className="label">Entry node</label>
                <select
                  className="input"
                  value={entry}
                  onChange={(e) => setEntry(e.target.value)}
                >
                  {nodes.map((n) => (
                    <option key={n.id} value={n.id}>
                      {n.data.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="label">Max iterations</label>
                <input
                  type="number"
                  className="input"
                  value={maxIters}
                  onChange={(e) => setMaxIters(Number(e.target.value) || 0)}
                />
              </div>
              <div className="text-xs text-ink-400 pt-4">
                Click a node or edge to edit it. Drag from a node’s handle to connect.
              </div>
            </div>
          )}
          {selectedNode && (
            <NodeEditor
              node={selectedNode}
              agents={agents}
              onChange={(patch) =>
                setNodes((n) =>
                  n.map((x) =>
                    x.id === selectedNode.id
                      ? { ...x, data: { ...x.data, ...patch } }
                      : x,
                  ),
                )
              }
            />
          )}
          {selectedEdge && (
            <EdgeEditor
              edge={selectedEdge}
              onChange={(patch) =>
                setEdges((e) =>
                  e.map((x) =>
                    x.id === selectedEdge.id ? { ...x, ...patch, data: { ...x.data, ...patch.data } } : x,
                  ),
                )
              }
            />
          )}
        </aside>
      </div>
    </>
  );
}

function NodeEditor({
  node,
  agents,
  onChange,
}: {
  node: AnyNode;
  agents: Agent[];
  onChange: (patch: Partial<AnyNode["data"]>) => void;
}) {
  const cfg = node.data.config ?? {};
  return (
    <div className="space-y-3">
      <div className="text-sm font-semibold">Node: {node.id}</div>
      <div>
        <label className="label">Label</label>
        <input className="input" value={node.data.label} onChange={(e) => onChange({ label: e.target.value })} />
      </div>
      <div>
        <label className="label">Agent</label>
        <select
          className="input"
          value={node.data.agent_id}
          onChange={(e) => onChange({ agent_id: e.target.value })}
        >
          {agents.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label className="label">Wait for inbound message before running?</label>
        <label className="inline-flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={!!cfg.wait_for_input}
            onChange={(e) => onChange({ config: { ...cfg, wait_for_input: e.target.checked } })}
          />
          Block until a Telegram or signal message arrives
        </label>
      </div>
    </div>
  );
}

function EdgeEditor({
  edge,
  onChange,
}: {
  edge: AnyEdge;
  onChange: (patch: Partial<AnyEdge>) => void;
}) {
  const c = (edge.data?.condition as any) ?? { type: "always" };
  return (
    <div className="space-y-3">
      <div className="text-sm font-semibold">Edge: {edge.id}</div>
      <div>
        <label className="label">Label</label>
        <input
          className="input"
          value={(edge.label as string) ?? ""}
          onChange={(e) => onChange({ label: e.target.value })}
        />
      </div>
      <div>
        <label className="label">Condition</label>
        <select
          className="input"
          value={c.type}
          onChange={(e) => onChange({ data: { ...edge.data, condition: { type: e.target.value } } })}
        >
          <option value="always">always</option>
          <option value="contains">contains</option>
          <option value="regex">regex</option>
          <option value="equals">equals</option>
          <option value="iter_lt">iter_lt (feedback loop)</option>
          <option value="iter_gte">iter_gte (exit loop)</option>
        </select>
      </div>
      {c.type !== "always" ? (
        <div>
          <label className="label">{c.type === "regex" ? "Pattern" : "Value"}</label>
          <input
            className="input font-mono text-xs"
            value={(c.value ?? c.pattern ?? "") as string}
            onChange={(e) => {
              const key = c.type === "regex" ? "pattern" : "value";
              onChange({
                data: { ...edge.data, condition: { ...c, [key]: e.target.value } },
              });
            }}
          />
        </div>
      ) : null}
    </div>
  );
}
