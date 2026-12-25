import type { ReactNode } from "react";
import { Brand } from "./brand";
import { DemoBanner } from "./demo-banner";

/** Mobile-first frame for applicant and co-applicant screens (UX-01). */
export function ApplicantShell({
  notice,
  skipLabel,
  tools,
  children,
}: {
  notice: string;
  skipLabel: string;
  tools?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="flex min-h-dvh flex-col bg-bg">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-bg focus:p-3"
      >
        {skipLabel}
      </a>
      <DemoBanner text={notice} />
      <header className="p-2">
        <div className="mx-auto flex max-w-page items-center justify-between gap-3 rounded-lg border border-border bg-surface px-4 py-2.5">
          <Brand />
          {tools}
        </div>
      </header>
      <main id="main" tabIndex={-1} className="mx-auto w-full max-w-content flex-1 px-4 py-6">
        {children}
      </main>
    </div>
  );
}
