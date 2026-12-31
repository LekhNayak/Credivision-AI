import { CircleAlert, CircleCheck, CircleX, Info, type LucideIcon, Minus } from "lucide-react";
import type { ReactNode } from "react";
import { cx } from "@/lib/cx";

export type Tone = "neutral" | "success" | "warning" | "danger" | "info";

const TONES: Record<Tone, { icon: LucideIcon; className: string }> = {
  neutral: { icon: Minus, className: "border-border bg-surface-sunken text-text-muted" },
  success: { icon: CircleCheck, className: "border-success-line bg-success-soft text-success" },
  warning: { icon: CircleAlert, className: "border-warning-line bg-warning-soft text-warning" },
  danger: { icon: CircleX, className: "border-danger-line bg-danger-soft text-danger" },
  info: { icon: Info, className: "border-info-line bg-info-soft text-info" },
};

/** Always an icon plus words, never colour alone (UX-06). */
export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  const { icon: Icon, className } = TONES[tone];
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium",
        className,
      )}
    >
      <Icon aria-hidden className="size-3.5 shrink-0" />
      {/* An element of its own, so a change still shows after browser translation. */}
      <span>{children}</span>
    </span>
  );
}

/** MOC-01: goes on every result that comes from a mock provider. */
export function SimulatedBadge({ label = "Simulated" }: { label?: string }) {
  return <Badge tone="info">{label}</Badge>;
}

export function Alert({
  tone = "info",
  title,
  children,
  action,
}: {
  tone?: Tone;
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
}) {
  const { icon: Icon, className } = TONES[tone];
  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      className={cx("flex animate-arrive items-start gap-3 rounded-md border p-3 text-sm", className)}
    >
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <div className="flex flex-col items-start gap-1.5">
        <p className="font-semibold">{title}</p>
        {children && <div className="text-text-muted">{children}</div>}
        {action}
      </div>
    </div>
  );
}
