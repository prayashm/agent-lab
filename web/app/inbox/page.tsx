"use client";

import { useEffect, useState, useCallback, type ElementType } from "react";
import Link from "next/link";
import { api, type InboxItem, type Run, type RunReceipt } from "@/lib/api";
import { PageHeader } from "@/components/page-header";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  HelpCircle,
  ExternalLink,
  RefreshCw,
  Zap,
} from "lucide-react";

// --- helpers ---

const KIND_META: Record<
  string,
  { label: string; Icon: ElementType<{ size: number; className?: string }>; pill: string; border: string }
> = {
  broke: {
    label: "Something broke",
    Icon: AlertTriangle,
    pill: "pill-err",
    border: "border-l-red-400",
  },
  has_question: {
    label: "Agent has a question",
    Icon: HelpCircle,
    pill: "pill-warn",
    border: "border-l-amber-400",
  },
  needs_approval: {
    label: "Needs approval",
    Icon: CheckCircle2,
    pill: "pill-warn",
    border: "border-l-blue-400",
  },
};

function timeAgo(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const m = Math.floor(diff / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m ago`;
}

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

// --- sub-components ---

function StandupCard({ receipt }: { receipt: RunReceipt }) {
  return (
    <Link
      href={`/runs/${receipt.run_id}`}
      className="card flex-shrink-0 w-72 hover:border-accent transition-colors"
    >
      <div className="flex items-start justify-between gap-2 mb-2">
        <span className="text-xs font-medium text-ink-200 truncate">{receipt.workflow_name}</span>
        {receipt.duration_seconds != null && (
          <span className="text-[11px] text-ink-400 shrink-0">
            {formatDuration(receipt.duration_seconds)}
          </span>
        )}
      </div>
      <p className="text-sm text-ink-100 leading-snug line-clamp-2">{receipt.one_liner}</p>
      <div className="flex items-center gap-3 mt-3 text-[11px] text-ink-400">
        {receipt.steps_completed > 0 && (
          <span className="flex items-center gap-1">
            <Zap size={10} />
            {receipt.steps_completed} step{receipt.steps_completed !== 1 ? "s" : ""}
          </span>
        )}
        {receipt.total_tokens > 0 && <span>{receipt.total_tokens.toLocaleString()} tok</span>}
        {receipt.cost_usd > 0 && <span>${receipt.cost_usd.toFixed(4)}</span>}
        <span className="ml-auto">{timeAgo(receipt.started_at)}</span>
      </div>
    </Link>
  );
}

function InboxCard({ item }: { item: InboxItem }) {
  const meta = KIND_META[item.kind] ?? KIND_META.broke;
  const { Icon } = meta;

  return (
    <Link
      href={`/runs/${item.run_id}`}
      title="View run history"
      className={`card border-l-4 ${meta.border} flex items-start gap-4 hover:border-accent transition-colors group`}
    >
      <Icon
        size={18}
        className={
          item.kind === "broke"
            ? "text-red-500 shrink-0 mt-0.5"
            : item.kind === "needs_approval"
            ? "text-blue-500 shrink-0 mt-0.5"
            : "text-amber-500 shrink-0 mt-0.5"
        }
      />
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 mb-1">
          <span className="font-medium text-sm text-ink-100 truncate">{item.workflow_name}</span>
          {item.agent_id && (
            <span className="text-xs text-ink-400 truncate">· {item.agent_id}</span>
          )}
        </div>
        <p className="text-sm text-ink-100 leading-snug">{item.summary}</p>
        {item.context && (
          <p className="text-xs text-ink-400 mt-0.5 leading-snug">{item.context}</p>
        )}
      </div>
      <div className="flex items-center gap-2 shrink-0">
        <span className={meta.pill}>{item.kind.replace("_", " ")}</span>
        <span className="text-[11px] text-ink-400">{timeAgo(item.created_at)}</span>
        <span className="btn-ghost text-xs text-ink-400 group-hover:text-accent">
          <ExternalLink size={12} />
          History
        </span>
      </div>
    </Link>
  );
}

// --- page ---

const FILTERS = [
  { kind: null, label: "All" },
  { kind: "needs_approval", label: "Needs approval" },
  { kind: "has_question", label: "Has a question" },
  { kind: "broke", label: "Broke" },
] as const;

export default function InboxPage() {
  const [items, setItems] = useState<InboxItem[]>([]);
  const [receipts, setReceipts] = useState<RunReceipt[]>([]);
  const [filter, setFilter] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    const [allItems, allRuns] = await Promise.all([api.listInboxItems(), api.listRuns()]);
    setItems(allItems);

    // Build standup digest from completed runs in the last 24h
    const cutoff = Date.now() - 24 * 60 * 60 * 1000;
    const recentCompleted = (allRuns as Run[])
      .filter((r) => r.status === "completed" && new Date(r.started_at).getTime() > cutoff)
      .slice(0, 8);

    const receiptResults = await Promise.allSettled(
      recentCompleted.map((r) => api.getReceipt(r.id))
    );
    setReceipts(
      receiptResults.flatMap((r) => (r.status === "fulfilled" ? [r.value] : []))
    );
    setLoading(false);
    setRefreshing(false);
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [load]);

  const refresh = () => {
    setRefreshing(true);
    load();
  };

  const filtered = filter ? items.filter((i) => i.kind === filter) : items;

  const countFor = (kind: string | null) =>
    kind ? items.filter((i) => i.kind === kind).length : items.length;

  return (
    <>
      <PageHeader
        title="Inbox"
        subtitle={loading ? "loading…" : `${items.length} item${items.length !== 1 ? "s" : ""}`}
        actions={
          <button className="btn" onClick={refresh} disabled={refreshing}>
            <RefreshCw size={13} className={refreshing ? "animate-spin" : ""} />
            Refresh
          </button>
        }
      />

      {/* Standup digest */}
      {(loading || receipts.length > 0) && (
        <section className="border-b border-ink-700 px-8 py-4">
          <div className="flex items-center gap-2 mb-3">
            <Clock size={13} className="text-ink-400" />
            <span className="text-xs uppercase tracking-widest text-ink-400">
              Today's standup
            </span>
          </div>
          {loading ? (
            <div className="flex gap-3">
              {[1, 2, 3].map((i) => (
                <div key={i} className="card flex-shrink-0 w-72 space-y-2">
                  <div className="h-3 w-2/3 bg-ink-700 animate-pulse rounded" />
                  <div className="h-4 w-full bg-ink-700 animate-pulse rounded" />
                  <div className="h-4 w-4/5 bg-ink-700 animate-pulse rounded" />
                </div>
              ))}
            </div>
          ) : (
            <div className="flex gap-3 overflow-x-auto pb-1">
              {receipts.map((r) => (
                <StandupCard key={r.run_id} receipt={r} />
              ))}
            </div>
          )}
        </section>
      )}

      {/* Filter tabs */}
      <div className="flex gap-1 border-b border-ink-700 px-8 py-2">
        {FILTERS.map(({ kind, label }) => {
          const count = countFor(kind);
          const active = filter === kind;
          return (
            <button
              key={label}
              onClick={() => setFilter(kind)}
              className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm transition-colors ${
                active
                  ? "bg-ink-100 text-ink-900 font-medium"
                  : "text-ink-300 hover:bg-ink-700 hover:text-ink-100"
              }`}
            >
              {label}
              {count > 0 && (
                <span
                  className={`text-[11px] rounded-full px-1.5 py-0.5 font-medium ${
                    active ? "bg-accent text-white" : "bg-ink-700 text-ink-400"
                  }`}
                >
                  {count}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Exception list */}
      <div className="flex-1 overflow-auto px-8 py-6">
        {loading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="card flex items-start gap-4">
                <div className="w-5 h-5 rounded-full bg-ink-700 animate-pulse shrink-0" />
                <div className="flex-1 space-y-2">
                  <div className="h-3 w-1/4 bg-ink-700 animate-pulse rounded" />
                  <div className="h-4 w-2/3 bg-ink-700 animate-pulse rounded" />
                  <div className="h-3 w-1/3 bg-ink-700 animate-pulse rounded" />
                </div>
              </div>
            ))}
          </div>
        ) : filtered.length === 0 ? (
          <div className="card text-ink-300 flex flex-col items-center py-12 gap-2">
            <CheckCircle2 size={32} className="text-emerald-400" />
            <p className="font-medium text-ink-200">
              {filter ? `No "${filter.replace("_", " ")}" items` : "All clear"}
            </p>
            <p className="text-sm">No exceptions need your attention right now.</p>
          </div>
        ) : (
          <div className="space-y-3">
            {filtered.map((item) => (
              <InboxCard key={item.id} item={item} />
            ))}
          </div>
        )}
      </div>
    </>
  );
}
