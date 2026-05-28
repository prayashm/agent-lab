import "./globals.css";
import type { Metadata } from "next";
import Link from "next/link";
import { Activity, Bot, Inbox, MessageSquare, Settings, Workflow } from "lucide-react";
import { version } from "../package.json";
import { NavLink } from "@/components/nav-link";

export const metadata: Metadata = {
  title: "Agent Lab — AI Agent Orchestration",
  description: "Build, configure, and run AI agents on a real runtime.",
};

const nav = [
  { href: "/inbox", label: "Inbox", Icon: Inbox },
  { href: "/agents", label: "Agents", Icon: Bot },
  { href: "/workflows", label: "Workflows", Icon: Workflow },
  { href: "/runs", label: "Activity", Icon: Activity },
  { href: "/chat", label: "Chat", Icon: MessageSquare },
  { href: "/settings", label: "Settings", Icon: Settings },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen flex">
        <aside className="w-56 border-r border-ink-700 bg-ink-900 px-3 py-4 flex flex-col gap-1">
          <Link href="/" className="px-3 py-3 mb-2">
            <div className="text-xl font-semibold tracking-tight">
              <span className="text-accent">Agent Lab</span>
            </div>
            <div className="text-[11px] uppercase tracking-widest text-ink-400">Orchestrator</div>
          </Link>
          {nav.map(({ href, label, Icon }) => (
            <NavLink key={href} href={href} label={label} Icon={Icon} />
          ))}
          <div className="mt-auto px-3 py-2 text-[11px] text-ink-400">
            <div>Agent Lab</div>
            <div>v{version}</div>
          </div>
        </aside>
        <main className="flex-1 flex flex-col min-w-0">{children}</main>
      </body>
    </html>
  );
}
