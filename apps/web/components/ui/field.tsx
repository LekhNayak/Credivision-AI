import { ChevronDown } from "lucide-react";
import { type ComponentProps, type ReactNode, useId } from "react";
import { cx } from "@/lib/cx";

const CONTROL = cx(
  "w-full rounded-md border border-border-control bg-bg px-4 py-2.5 text-base text-text md:text-sm",
  "placeholder:text-text-subtle disabled:cursor-not-allowed disabled:opacity-50",
  "transition-colors enabled:hover:border-text-muted aria-invalid:border-danger",
);

type Common = { label: string; help?: ReactNode; error?: string };
type Wiring = { id: string; "aria-describedby"?: string; "aria-invalid"?: true };

function FieldShell({
  label,
  help,
  error,
  children,
}: Common & { children: (wiring: Wiring) => ReactNode }) {
  const id = useId();
  const described = [help && `${id}-help`, error && `${id}-error`].filter(Boolean).join(" ");
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium text-text">
        {label}
      </label>
      {children({
        id,
        "aria-describedby": described || undefined,
        "aria-invalid": error ? true : undefined,
      })}
      {help && (
        <p id={`${id}-help`} className="text-xs text-text-subtle">
          {help}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} role="alert" className="animate-arrive text-sm font-medium text-danger">
          {error}
        </p>
      )}
    </div>
  );
}

export function TextField({ label, help, error, ...props }: Common & ComponentProps<"input">) {
  return (
    <FieldShell label={label} help={help} error={error}>
      {(wiring) => <input {...props} {...wiring} className={cx(CONTROL, props.className)} />}
    </FieldShell>
  );
}

export function TextArea({ label, help, error, ...props }: Common & ComponentProps<"textarea">) {
  return (
    <FieldShell label={label} help={help} error={error}>
      {(wiring) => (
        <textarea rows={3} {...props} {...wiring} className={cx(CONTROL, props.className)} />
      )}
    </FieldShell>
  );
}

export function SelectField({
  label,
  help,
  error,
  children,
  ...props
}: Common & ComponentProps<"select">) {
  return (
    <FieldShell label={label} help={help} error={error}>
      {(wiring) => (
        <div className="relative">
          <select {...props} {...wiring} className={cx(CONTROL, "appearance-none pr-9")}>
            {children}
          </select>
          <ChevronDown
            aria-hidden
            className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-text-subtle"
          />
        </div>
      )}
    </FieldShell>
  );
}

/** Never pre-tick a consent box (CON-02). */
export function Checkbox({
  label,
  children,
  ...props
}: { label: ReactNode; children?: ReactNode } & Omit<ComponentProps<"input">, "type">) {
  const id = useId();
  return (
    <div className="flex items-start gap-3">
      <input
        {...props}
        id={id}
        type="checkbox"
        aria-describedby={children ? `${id}-more` : undefined}
        className="mt-0.5 size-5 shrink-0 accent-primary"
      />
      <div className="flex flex-col gap-1">
        <label htmlFor={id} className="text-sm font-medium text-text">
          {label}
        </label>
        {children && (
          <div id={`${id}-more`} className="text-sm text-text-muted">
            {children}
          </div>
        )}
      </div>
    </div>
  );
}
