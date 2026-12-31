"use client";

import { ChevronDown, CircleCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { SimulatedBadge } from "@/components/ui/status";
import { unwrap } from "@/lib/api/client";
import { ConsentAnswers, ConsentForm, granted, useConsents } from "./consent";
import { ContactCard } from "./contact";
import { once, useApplication } from "./context";
import { UploadCard, useDocuments } from "./documents";
import { LanguageChoice } from "./language";
import { Loaded, ProblemAlert, Screen, useAction } from "./parts";
import { asApiError } from "./problems";

/** The co-applicant's whole part: consent, contact, PAN card and the income link (COA-01). */
export function CoapplicantScreen() {
  const t = useTranslations("co");
  const { application, chooseLanguage, reload } = useApplication();
  const consents = useConsents();
  const step = application.next_step;

  if (step === "CONSENT") {
    return (
      <Screen title={t("title")} lead={t("lead")}>
        <Card>
          <LanguageChoice onChoose={chooseLanguage} />
        </Card>
        <Loaded resource={consents}>
          {(list) => (
            <ConsentForm
              list={list}
              onDone={async () => {
                await consents.reload();
                await reload();
              }}
            />
          )}
        </Loaded>
      </Screen>
    );
  }
  const answers = (
    <Loaded resource={consents}>
      {(list) => (
        <details className="group">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 py-1 text-sm font-medium underline underline-offset-4">
            <span>{t("myConsents")}</span>
            <ChevronDown aria-hidden className="size-4 transition-transform group-open:rotate-180" />
          </summary>
          <div className="mt-3 flex flex-col gap-3">
            <ConsentAnswers list={list} onChange={consents.setData} />
          </div>
        </details>
      )}
    </Loaded>
  );
  if (step === "COAPPLICANT_TASKS") {
    return (
      <Screen key="tasks" title={t("tasksTitle")} lead={t("tasksLead")}>
        <Tasks income={granted(consents.data, "ACCOUNT_AGGREGATOR")} />
        {answers}
      </Screen>
    );
  }
  const closed = step === "CLOSED";
  return (
    <Screen
      key="done"
      title={t(closed ? "closedTitle" : "doneTitle")}
      lead={t(closed ? "closedBody" : "doneBody")}
      badge={
        !closed && <CircleCheck aria-hidden className="size-10 text-success" strokeWidth={1.5} />
      }
    >
      {!closed && answers}
    </Screen>
  );
}

function Tasks({ income }: { income: boolean }) {
  const { application, reload } = useApplication();
  const documents = useDocuments();
  const tasks = application.coapplicant_tasks;
  return (
    <>
      <ContactCard />
      <div className="grid gap-4 lg:grid-cols-2">
        <Loaded resource={documents}>
          {(list) => (
            <UploadCard
              kind="PAN_CARD"
              list={list}
              onSent={async () => {
                await Promise.all([documents.reload(), reload()]); // the journey shows this step too
              }}
            />
          )}
        </Loaded>
        {tasks && (
          <IncomeLink
            allowed={income}
            uploaded={documents.data?.required.every((item) => item.accepted)}
          />
        )}
      </div>
    </>
  );
}

/** A simulated Account Aggregator request. The answer starts the checks. */
function IncomeLink({ allowed, uploaded }: { allowed: boolean; uploaded?: boolean }) {
  const t = useTranslations();
  const { api, application, advance } = useApplication();
  const { busy, problem, run } = useAction();
  const code = problem?.code;
  const fixed =
    (code === "CONTACT_REQUIRED" && application.contact) ||
    (code === "DOCUMENTS_REQUIRED" && uploaded);
  const [choice, setChoice] = useState<boolean>();

  const answer = (approved: boolean) => {
    setChoice(approved);
    void run(async () => {
      try {
        await advance(
          await unwrap(api.POST("/api/v1/me/income-link", { params: once(), body: { approved } })),
        );
      } catch (error) {
        const { code } = asApiError(error);
        if (code === "CONTACT_REQUIRED") document.getElementById("contact")?.focus();
        if (code === "DOCUMENTS_REQUIRED") document.getElementById("document-PAN_CARD")?.focus();
        throw error;
      }
    });
  };
  return (
    <Card className="flex flex-col items-start gap-3">
      <div className="flex w-full flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">{t("co.incomeTitle")}</h2>
        <SimulatedBadge label={t("common.simulated")} />
      </div>
      <p className="text-sm text-text-muted">{t(allowed ? "co.incomeBody" : "co.incomeRefused")}</p>
      <ProblemAlert error={fixed ? undefined : problem} />
      <div className="mt-auto flex flex-wrap gap-2">
        {allowed && (
          <Button loading={busy && choice} disabled={busy} onClick={() => answer(true)}>
            {t("co.approve")}
          </Button>
        )}
        <Button
          variant={allowed ? "outline" : "primary"}
          loading={busy && choice === false}
          disabled={busy}
          onClick={() => answer(false)}
        >
          {t(allowed ? "co.decline" : "co.finish")}
        </Button>
      </div>
    </Card>
  );
}
