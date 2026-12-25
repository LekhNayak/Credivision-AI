import type { ComponentProps, ReactNode } from "react";
import { cx } from "@/lib/cx";

export function Card({ className, ...props }: ComponentProps<"section">) {
  return (
    <section
      {...props}
      className={cx("rounded-lg border border-border bg-surface-raised p-4 sm:p-5", className)}
    />
  );
}

export function Panel({ className, ...props }: ComponentProps<"div">) {
  return <div {...props} className={cx("rounded-lg border border-border bg-surface", className)} />;
}

export function CardHeader({
  title,
  icon,
  aside,
  level: Heading = "h2",
}: {
  title: ReactNode;
  icon?: ReactNode;
  aside?: ReactNode;
  level?: "h2" | "h3";
}) {
  return (
    <div className="mb-3 flex items-center gap-2">
      {icon && (
        <span aria-hidden className="text-text-subtle">
          {icon}
        </span>
      )}
      <Heading className="text-sm font-semibold text-text">{title}</Heading>
      {aside && <div className="ml-auto">{aside}</div>}
    </div>
  );
}
