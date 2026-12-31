import { Inbox, LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";

/** UX-02: every screen shows one of these, or its content. Text comes from the caller. */
export function LoadingState({ label }: { label: string }) {
  return (
    <div
      role="status"
      className="flex min-h-64 animate-late flex-col items-center justify-center gap-3 text-center text-sm text-text-muted"
    >
      <LoaderCircle aria-hidden className="size-8 animate-spin text-text-subtle" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyState({
  title,
  hint,
  icon,
  action,
}: {
  title: string;
  hint?: string;
  icon?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex min-h-64 flex-col items-center justify-center gap-2 text-center">
      <span aria-hidden className="text-text-subtle">
        {icon ?? <Inbox className="size-10" strokeWidth={1.5} />}
      </span>
      <p className="text-sm font-medium text-text">{title}</p>
      {hint && <p className="max-w-content text-xs text-text-subtle">{hint}</p>}
      {action}
    </div>
  );
}
