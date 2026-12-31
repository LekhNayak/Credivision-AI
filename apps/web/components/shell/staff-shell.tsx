"use client";

import { LogOut, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { cx } from "@/lib/cx";
import { Brand } from "./brand";

export type NavItem = { href: string; label: string; icon: LucideIcon };

/** Sidebar on wide screens, a top bar at tablet width (UX-01). */
export function StaffShell({
  nav,
  user,
  onSignOut,
  breadcrumb,
  children,
}: {
  nav: NavItem[];
  user: { name: string; role: string };
  onSignOut: () => void;
  breadcrumb: { label: string; href?: string }[];
  children: ReactNode;
}) {
  const path = usePathname();
  return (
    <div className="mx-auto flex h-dvh max-w-page flex-col bg-bg">
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <aside className="shrink-0 p-2 lg:w-sidebar lg:border-r">
          <div className="flex h-full flex-wrap items-center gap-x-6 gap-y-2 rounded-lg border border-border bg-surface px-4 py-3 lg:flex-col lg:items-stretch">
            <div className="lg:border-b lg:pt-2 lg:pb-5">
              <Brand />
            </div>
            <nav aria-label="Main" className="flex flex-1 gap-1 lg:flex-col">
              {nav.map(({ href, label, icon: Icon }) => (
                <Link
                  key={href}
                  href={href}
                  aria-current={path.startsWith(href) ? "page" : undefined}
                  className={cx(
                    "flex items-center gap-3 rounded-md p-2 text-sm text-text-muted transition-colors",
                    "hover:bg-accent hover:text-text aria-[current=page]:bg-accent aria-[current=page]:text-text",
                  )}
                >
                  <Icon aria-hidden className="size-5" />
                  {label}
                </Link>
              ))}
            </nav>
            <div className="flex items-center gap-3 lg:border-t lg:pt-3">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{user.name}</p>
                <p className="text-xs text-text-subtle">{user.role}</p>
              </div>
              <button
                type="button"
                onClick={onSignOut}
                aria-label="Sign out"
                className="rounded-sm p-2 text-text-muted transition-colors hover:bg-accent"
              >
                <LogOut aria-hidden className="size-4" />
              </button>
            </div>
          </div>
        </aside>
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          <div className="p-2 pb-0">
            <nav
              aria-label="Breadcrumb"
              className="rounded-lg border border-border bg-surface px-4 py-3 text-sm"
            >
              <ol className="flex flex-wrap gap-2 text-text-muted">
                {breadcrumb.map((crumb, i) => (
                  <li key={crumb.label} className="flex gap-2">
                    {i > 0 && <span aria-hidden>/</span>}
                    {crumb.href ? (
                      <Link href={crumb.href} className="hover:underline">
                        {crumb.label}
                      </Link>
                    ) : (
                      <span aria-current="page" className="font-medium text-text">
                        {crumb.label}
                      </span>
                    )}
                  </li>
                ))}
              </ol>
            </nav>
          </div>
          {/* The same side edges as the bar above. The padding keeps focus clear of the page header. */}
          <main id="main" className="min-h-0 flex-1 overflow-y-auto px-2 pb-4 lg:scroll-pt-20">
            {children}
          </main>
        </div>
      </div>
    </div>
  );
}
