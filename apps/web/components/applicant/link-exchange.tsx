"use client";

import { useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApplicantShell } from "@/components/shell/applicant-shell";
import { Button } from "@/components/ui/button";
import { LoadingState } from "@/components/ui/states";
import { localeOf } from "@/i18n/locales";
import { applicantApi, unwrap } from "@/lib/api/client";
import { LanguageSelect, useShowLocale } from "./language";
import { ProblemAlert, Screen } from "./parts";
import { asApiError, LINK_PROBLEMS, oneOf } from "./problems";

/**
 * Swaps the one-time token for a session cookie (ENT-02). A script does it with POST, so a link
 * preview that only loads the page can't use the link up.
 */
export function LinkExchange({ token }: { token: string }) {
  const t = useTranslations();
  const router = useRouter();
  const showLocale = useShowLocale();
  const started = useRef(false);
  const [problem, setProblem] = useState<ReturnType<typeof asApiError>>();

  const exchange = useCallback(async () => {
    try {
      const session = await unwrap(
        applicantApi.POST("/api/v1/links/exchange", { body: { token } }),
      );
      router.replace(session.next_path); // the token leaves the address bar
    } catch (error) {
      setProblem(asApiError(error));
    }
  }, [router, token]);

  useEffect(() => {
    if (started.current) return; // React may run effects twice, and the link works once
    started.current = true;
    void exchange();
  }, [exchange]);

  const retry = () => {
    setProblem(undefined);
    void exchange();
  };
  // A cut-off address is too short or long to be a token at all. To a person it is a wrong link.
  const code = problem?.code === "VALIDATION_ERROR" ? "NOT_FOUND" : problem?.code;
  const known = oneOf(LINK_PROBLEMS, code);
  return (
    <ApplicantShell
      skipLabel={t("common.skip")}
      tools={<LanguageSelect onChoose={async (language) => showLocale(localeOf(language))} />}
    >
      <div className="mx-auto w-full max-w-content">
        {known ? (
          <Screen title={t(`link.${known}.title`)} lead={t(`link.${known}.body`)}>
            {known === "RATE_LIMITED" && (
              <div>
                <Button onClick={retry}>{t("common.retry")}</Button>
              </div>
            )}
          </Screen>
        ) : problem ? (
          <Screen title={t("link.other")}>
            <ProblemAlert error={problem} onRetry={retry} />
          </Screen>
        ) : (
          <LoadingState label={t("link.opening")} />
        )}
      </div>
    </ApplicantShell>
  );
}
