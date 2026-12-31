import type { ReactNode } from "react";
import { cx } from "@/lib/cx";
import { Brand } from "./brand";

/**
 * Mobile-first frame for applicant and co-applicant screens (UX-01). Everything sits in one centred
 * rectangle with shared edges. From `lg` up it fills the window: the rail stays, the page scrolls.
 */
export function ApplicantShell({
  skipLabel,
  tools,
  rail,
  children,
}: {
  skipLabel: string;
  tools?: ReactNode;
  /** The journey and the help beside the page. On a phone they go above and below it. */
  rail?: { steps?: ReactNode; help?: ReactNode };
  children: ReactNode;
}) {
  return (
    <div className="mx-auto flex min-h-dvh max-w-page flex-col gap-2 p-2 lg:h-dvh lg:min-h-160">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-bg focus:p-3"
      >
        {skipLabel}
      </a>
      <header className="flex items-center justify-between gap-3 rounded-lg border border-border bg-surface px-4 py-2.5">
        <Brand />
        {tools}
      </header>
      <div
        className={cx(
          "flex flex-1 flex-col lg:grid lg:min-h-0 lg:gap-x-2",
          rail && "lg:grid-cols-[var(--cv-rail-width)_minmax(0,1fr)] lg:grid-rows-[auto_minmax(0,1fr)]",
        )}
      >
        {/* Two halves of one panel, so that on a phone the page can go between them. */}
        {rail && (
          <div className="px-2 pt-2 max-lg:has-data-below:order-1 max-lg:has-data-below:pb-6 lg:rounded-t-lg lg:border lg:border-b-0 lg:bg-surface lg:p-4">
            {rail.steps}
          </div>
        )}
        <main
          id="main"
          tabIndex={-1}
          className={cx(
            "flex flex-1 flex-col overflow-x-clip px-2 py-4 outline-none",
            "lg:overflow-y-auto lg:rounded-lg lg:border lg:bg-surface lg:p-6 xl:p-8",
            rail ? "lg:col-start-2 lg:row-span-2 lg:row-start-1" : "justify-center",
          )}
        >
          {children}
        </main>
        {rail && (
          <div className="px-2 pb-4 max-lg:order-2 lg:flex lg:flex-col lg:justify-end lg:rounded-b-lg lg:border lg:border-t-0 lg:bg-surface lg:p-4">
            {rail.help}
          </div>
        )}
      </div>
    </div>
  );
}
