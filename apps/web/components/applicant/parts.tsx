"use client";

import { useTranslations } from "next-intl";
import { type ComponentProps, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { Button, type ButtonStyle } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { LoadingState } from "@/components/ui/states";
import { Alert } from "@/components/ui/status";
import type { ApiError } from "@/lib/api/client";
import type { Resource } from "@/lib/use-resource";
import { useApplication } from "./context";
import { asApiError, problemOf } from "./problems";

/** Takes the focus when it appears, so a new step is announced and tabbing starts there (UX-03). */
export function FocusHeading({
  as: Tag = "h2",
  className = "text-lg font-semibold",
  ...props
}: ComponentProps<"h2"> & { as?: "h1" | "h2" }) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => ref.current?.focus(), []);
  return <Tag {...props} ref={ref} tabIndex={-1} className={`scroll-mt-8 outline-none ${className}`} />;
}

/** One screen: a heading, what it is for, and the content with even gaps. */
export function Screen({
  title,
  lead,
  badge,
  children,
}: {
  title: string;
  lead?: ReactNode;
  badge?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="flex animate-step flex-col gap-4 lg:gap-5">
      <div className="flex flex-col items-start gap-1.5">
        {badge}
        <FocusHeading as="h1" className="text-xl font-semibold">
          {title}
        </FocusHeading>
        {lead && <p className="max-w-content text-sm text-text-muted">{lead}</p>}
      </div>
      {children}
    </div>
  );
}

/** The end of a screen: the main button, and beside it what happens next. */
export function Actions({ note, children }: { note?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row-reverse sm:items-center sm:justify-between sm:border-t sm:border-border sm:pt-4">
      {children}
      {note && <p className="text-xs text-text-subtle">{note}</p>}
    </div>
  );
}

export function ProblemAlert({
  error,
  onRetry,
  children,
}: {
  error: unknown;
  onRetry?: () => void;
  children?: ReactNode;
}) {
  const t = useTranslations();
  if (!error) return null;
  return (
    <Alert
      tone="danger"
      title={t("common.problem")}
      action={
        onRetry && (
          <Button variant="outline" onClick={onRetry}>
            {t("common.retry")}
          </Button>
        )
      }
    >
      <span>{t(`errors.${problemOf(error)}`)}</span>
      {children}
    </Alert>
  );
}

/** Loading and error states for data a screen can't work without (UX-02). */
export function Loaded<T>({
  resource,
  children,
}: {
  resource: Resource<T>;
  children: (data: T) => ReactNode;
}) {
  const t = useTranslations("common");
  if (resource.data !== undefined) return children(resource.data);
  if (resource.error) return <ProblemAlert error={resource.error} onRetry={() => void resource.reload()} />;
  return <LoadingState label={t("loading")} />;
}

/** Runs one request at a time. If the application moved on elsewhere, it loads the new state. */
export function useAction() {
  const { reload } = useApplication();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ApiError>();
  const run = useCallback(
    async (work: () => Promise<unknown>): Promise<boolean> => {
      setBusy(true);
      setProblem(undefined);
      try {
        await work();
        return true;
      } catch (error) {
        const known = asApiError(error);
        setProblem(known);
        if (known.code === "INVALID_TRANSITION" || known.status === 401) await reload();
        return false;
      } finally {
        setBusy(false);
      }
    },
    [reload],
  );
  return { busy, problem, run };
}

/** A button that asks once more before it does something hard to undo. */
export function ConfirmButton({
  label,
  title,
  confirm,
  danger,
  onConfirm,
  children,
  ...style
}: {
  label: string;
  title: string;
  confirm: string;
  danger?: boolean;
  onConfirm: () => Promise<unknown>;
  children: ReactNode;
} & ButtonStyle) {
  const t = useTranslations("common");
  const [open, setOpen] = useState(false);
  const { busy, problem, run } = useAction();
  return (
    <>
      <Button variant="outline" {...style} onClick={() => setOpen(true)}>
        {label}
      </Button>
      <Dialog
        open={open}
        title={title}
        closeLabel={t("close")}
        onClose={() => setOpen(false)}
        footer={
          <>
            <Button variant="outline" onClick={() => setOpen(false)}>
              {t("cancel")}
            </Button>
            <Button
              variant={danger ? "danger" : "primary"}
              loading={busy}
              onClick={() => void run(onConfirm).then((done) => done && setOpen(false))}
            >
              {confirm}
            </Button>
          </>
        }
      >
        {children}
        <ProblemAlert error={problem} />
      </Dialog>
    </>
  );
}

/** Label and value rows, in two columns where there is room, so a value stays near its label. */
export function Facts({ items }: { items: [label: ReactNode, value: ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,24rem),1fr))] gap-x-10 text-sm">
      {items.map(([label, value], index) => (
        <div
          key={index}
          className="flex flex-wrap justify-between gap-x-4 border-b border-border py-2 last:border-b-0 last:odd:col-span-full"
        >
          <dt className="text-text-muted">{label}</dt>
          <dd className="ml-auto text-right font-medium break-words tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
