"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ElementType } from "react";

export function NavLink({ href, label, Icon }: { href: string; label: string; Icon: ElementType<{ size: number }> }) {
  const pathname = usePathname();
  const active = pathname === href || (href !== "/" && pathname.startsWith(href));

  return (
    <Link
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
}
