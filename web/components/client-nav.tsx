"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, Bot, Inbox, MessageSquare, Settings, Workflow } from "lucide-react";

const NAV = [
  { href: "/inbox", label: "Inbox", Icon: Inbox },
  { href: "/agents", label: "Agents", Icon: Bot },
  { href: "/workflows", label: "Workflows", Icon: Workflow },
  { href: "/runs", label: "Activity", Icon: Activity },
  { href: "/chat", label: "Ops Comms", Icon: MessageSquare },
  { href: "/settings", label: "Settings", Icon: Settings },
];

export function ClientNav() {
  const pathname = usePathname();
  return (
    <>
      {NAV.map(({ href, label, Icon }) => {
        const active = pathname === href || (href !== "/" && pathname.startsWith(href));
        return (
          <Link
            key={href}
            href={href}
            className={`flex items-center gap-2 rounded-md px-3 py-2 text-sm transition-colors ${
              active
                ? "bg-accent/10 text-accent font-medium"
                : "text-ink-200 hover:bg-ink-700 hover:text-ink-50"
            }`}
          >
            <Icon size={16} />
            {label}
          </Link>
        );
      })}
    </>
  );
}
