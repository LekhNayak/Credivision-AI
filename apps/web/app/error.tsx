"use client";

import { useTranslations } from "next-intl";
import { ApplicantShell } from "@/components/shell/applicant-shell";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/status";

/** A crash while drawing a page (UX-02). Answers are saved on the server, so trying again is safe. */
export default function CrashPage({ reset }: { reset: () => void }) {
  const t = useTranslations();
  return (
    <ApplicantShell skipLabel={t("common.skip")}>
      <div className="mx-auto w-full max-w-content">
        <h1 className="sr-only">{t("crash.title")}</h1>
        <Alert
          tone="danger"
          title={t("crash.title")}
          action={<Button onClick={reset}>{t("common.retry")}</Button>}
        >
          {t("crash.body")}
        </Alert>
      </div>
    </ApplicantShell>
  );
}
