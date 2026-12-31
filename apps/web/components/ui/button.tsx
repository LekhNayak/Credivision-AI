import { LoaderCircle } from "lucide-react";
import { Children, type ComponentProps } from "react";
import { cx } from "@/lib/cx";

const VARIANTS = {
  primary: "bg-primary text-on-primary hover:bg-primary-hover",
  outline: "border border-border-control bg-bg text-text hover:bg-surface",
  ghost: "text-text hover:bg-accent",
  danger: "bg-danger text-on-primary",
};
const SIZES = { md: "min-h-9 px-4 text-sm", lg: "min-h-11 px-5 text-base" };

export type ButtonStyle = { variant?: keyof typeof VARIANTS; size?: keyof typeof SIZES };

export function buttonClass({ variant = "primary", size = "md" }: ButtonStyle = {}): string {
  return cx(
    "inline-flex items-center justify-center gap-1.5 rounded-md py-1.5 text-center font-medium",
    "transition motion-safe:active:not-disabled:scale-98",
    "disabled:cursor-not-allowed disabled:opacity-50",
    VARIANTS[variant],
    SIZES[size],
  );
}

type Props = ComponentProps<"button"> & ButtonStyle & { loading?: boolean };

/** Use one primary button per area. `loading` keeps the label and blocks a second press. */
export function Button({ variant, size, loading, className, children, ...props }: Props) {
  return (
    <button
      type="button"
      {...props}
      disabled={props.disabled || loading}
      aria-busy={loading || undefined}
      className={cx(buttonClass({ variant, size }), className)}
    >
      {loading && <LoaderCircle aria-hidden className="size-4 animate-spin" />}
      {/* Browser translation swaps text nodes, so React needs an element around each. */}
      {Children.map(children, (child) => (typeof child === "string" ? <span>{child}</span> : child))}
    </button>
  );
}
