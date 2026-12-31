"use client";

import { Check } from "lucide-react";
import { useTranslations } from "next-intl";
import { cx } from "@/lib/cx";

export type JourneyStep = { label: string; done: boolean };

/**
 * Where the person is. A list with a marker that moves on with the application. On a phone it is a
 * thin bar above the page, except where the whole list is wanted (`full`).
 * Text that changes has a key, because browser translation replaces the text nodes.
 */
export function Journey({ steps, full }: { steps: JourneyStep[]; full: boolean }) {
  const t = useTranslations("status");
  const open = steps.findIndex((step) => !step.done);
  const now = open === -1 ? steps.length - 1 : open;
  const row = !full && "max-lg:hidden"; // parts that only the list has
  return (
    <section aria-label={t("steps")} data-below={full || undefined} className="flex flex-col gap-2">
      <p aria-hidden className={cx("text-sm font-semibold lg:px-2", row)}>
        {t("steps")}
      </p>
      {!full && (
        <p key={now} className="text-xs text-text-muted tabular-nums lg:hidden">
          {t("step", { current: now + 1, total: steps.length })}
        </p>
      )}
      <ol className={cx("relative", !full && "max-lg:flex max-lg:gap-1")}>
        <span
          aria-hidden
          style={{ transform: `translateY(${now * 100}%)` }}
          className={cx("absolute inset-x-0 top-0 h-9 rounded-sm bg-accent transition-transform duration-(--cv-duration-medium) ease-out", row)}
        />
        <span aria-hidden className={cx("absolute top-4.5 bottom-4.5 left-4.5 w-px bg-border-control", row)}>
          <span
            style={{ transform: `scaleY(${now / (steps.length - 1)})` }}
            className="block size-full origin-top bg-primary transition-transform duration-(--cv-duration-slow) ease-out"
          />
        </span>
        {steps.map(({ label, done }, index) => {
          const state = index === now ? "now" : done ? "done" : "later";
          return (
            <li
              key={label}
              aria-current={state === "now" ? "step" : undefined}
              className={cx(
                "relative flex h-9 items-center gap-2.5 px-2 text-sm leading-tight transition-colors duration-(--cv-duration-medium)",
                state === "now" ? "font-semibold text-text" : "text-text-muted",
                !full && "max-lg:h-1.5 max-lg:flex-1 max-lg:rounded-full",
                !full && (state === "later" ? "max-lg:bg-accent" : "max-lg:bg-primary"),
              )}
            >
              <span
                aria-hidden
                className={cx(
                  "flex size-5 shrink-0 items-center justify-center rounded-full border transition-colors duration-(--cv-duration-medium)",
                  state === "later" ? "border-border-control bg-bg" : "border-primary bg-primary text-on-primary",
                  row,
                )}
              >
                {state === "done" && <Check className="size-3 animate-settle" />}
                {state === "now" && <span className="size-1.5 rounded-full bg-bg" />}
              </span>
              <span className={cx(!full && "max-lg:sr-only")}>{label}</span>
              <span key={state} className={cx("ml-auto text-right text-xs font-medium", !full && "max-lg:sr-only")}>
                {t(state)}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
