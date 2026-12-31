"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Alert, Badge, SimulatedBadge } from "@/components/ui/status";
import { LANGUAGES } from "@/i18n/locales";
import { type Schemas, unwrap } from "@/lib/api/client";
import { dateTime } from "@/lib/format";
import { type Resource, useResource } from "@/lib/use-resource";
import { once, useApplication } from "./context";
import { LanguageChoice } from "./language";
import { Actions, ConfirmButton, Loaded, ProblemAlert, Screen, useAction } from "./parts";

type Purpose = Schemas["Purpose"];
type Consents = Schemas["ConsentList"];

/** The wording under `purpose` in messages/*.json. The API refuses answers to any other version. */
export const CONSENT_TEXT_VERSION = "2026-12-26";
const SIMULATED: Purpose[] = ["BUREAU_CHECK", "ACCOUNT_AGGREGATOR"];
const LOAN_STATES = ["ACCEPTED", "DISBURSED_SIMULATED", "COOLING_OFF_EXITED", "ACTIVE"];

export function useConsents(): Resource<Consents> {
  const { api } = useApplication();
  return useResource(() => unwrap(api.GET("/api/v1/me/consents")));
}

/** Yes, and not withdrawn since. */
export function granted(consents: Consents | undefined, purpose: Purpose): boolean {
  const answer = consents?.items.find((item) => item.purpose === purpose);
  return Boolean(answer?.granted && !answer.withdrawn_at);
}

export function ConsentScreen() {
  const t = useTranslations("consent");
  const { application, advance, chooseLanguage } = useApplication();
  const consents = useConsents();
  // Decided once, so saving goes straight to the next page without showing the manager.
  const [asking] = useState(application.next_step === "CONSENT");
  if (!asking) return <ConsentManager consents={consents} />;
  return (
    <Screen title={t("title")} lead={t("lead")}>
      <Card>
        <LanguageChoice onChoose={chooseLanguage} />
      </Card>
      <Loaded resource={consents}>
        {(list) => <ConsentForm list={list} onDone={() => advance()} />}
      </Loaded>
    </Screen>
  );
}

function useSendConsent() {
  const { api } = useApplication();
  const locale = useLocale();
  const language = LANGUAGES.find((item) => item.locale === locale)!.language;
  return (items: Schemas["ConsentItem"][]) =>
    unwrap(
      api.POST("/api/v1/me/consents", {
        params: once(),
        body: { text_version: CONSENT_TEXT_VERSION, language, items },
      }),
    );
}

/** Purpose, data, retention and what a refusal means, in the chosen language (CON-02). */
function PurposeText({ purpose }: { purpose: Purpose }) {
  const t = useTranslations();
  return (
    <dl className="grid gap-x-8 gap-y-2 text-sm sm:grid-cols-2 lg:gap-y-3">
      {(["why", "data", "keep", "refuse"] as const).map((part) => (
        <div key={part}>
          <dt className="font-medium">{t(`consent.${part}`)}</dt>
          <dd className="text-text-muted">{t(`purpose.${purpose}.${part}`)}</dd>
        </div>
      ))}
    </dl>
  );
}

function PurposeTitle({ purpose }: { purpose: Purpose }) {
  const t = useTranslations();
  return (
    <span className="flex flex-wrap items-center gap-2 text-sm font-semibold">
      <span>{t(`purpose.${purpose}.title`)}</span>
      {SIMULATED.includes(purpose) && <SimulatedBadge label={t("common.simulated")} />}
    </span>
  );
}

/** Asks for each purpose on its own. Nothing is chosen in advance (CON-01, CON-02). */
export function ConsentForm({
  list,
  onDone,
}: {
  list: Consents;
  onDone: () => Promise<unknown>;
}) {
  const t = useTranslations("consent");
  const send = useSendConsent();
  const { busy, problem, run } = useAction();
  const [answers, setAnswers] = useState<Partial<Record<Purpose, boolean>>>({});
  const [checked, setChecked] = useState(false);

  const open = list.purposes.filter((purpose) => answers[purpose] === undefined);
  const refused = list.required.filter((purpose) => answers[purpose] === false);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setChecked(true);
    const first = open[0] ?? refused[0];
    if (first) return document.getElementById(`consent-${first}`)?.focus();
    void run(async () => {
      await send(list.purposes.map((purpose) => ({ purpose, granted: answers[purpose] === true })));
      await onDone();
    });
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      {list.purposes.map((purpose) => {
        const missing = checked && answers[purpose] === undefined;
        const blocked = refused.includes(purpose);
        const id = `consent-${purpose}`;
        return (
          <Card key={purpose}>
            <fieldset
              id={id}
              tabIndex={-1}
              aria-describedby={missing ? `${id}-error` : undefined}
              className="grid gap-3 outline-none lg:grid-cols-[minmax(0,1fr)_--spacing(44)] lg:gap-x-8"
            >
              <legend className="mb-3">
                <PurposeTitle purpose={purpose} />
              </legend>
              <PurposeText purpose={purpose} />
              <div className="grid grid-cols-2 gap-2 self-start lg:grid-cols-1">
                {[true, false].map((value) => (
                  <label
                    key={String(value)}
                    className="flex min-h-11 cursor-pointer items-center gap-2 rounded-md border border-border-control px-3 py-2 text-sm font-medium transition-colors hover:bg-surface has-checked:border-primary has-checked:bg-accent"
                  >
                    <input
                      type="radio"
                      name={purpose}
                      checked={answers[purpose] === value}
                      onChange={() => setAnswers({ ...answers, [purpose]: value })}
                      className="size-5 shrink-0 accent-primary"
                    />
                    <span>{t(value ? "agree" : "disagree")}</span>
                  </label>
                ))}
              </div>
              {missing && (
                <p id={`${id}-error`} role="alert" className="animate-arrive text-sm font-medium text-danger lg:col-span-full">
                  {t("choose")}
                </p>
              )}
              {blocked && (
                <div className="lg:col-span-full">
                  <Alert tone="warning" title={t("neededTitle")}>
                    {t("neededBody")}
                  </Alert>
                </div>
              )}
            </fieldset>
          </Card>
        );
      })}
      <ProblemAlert error={problem} />
      <Actions note={t("later")}>
        <Button type="submit" size="lg" loading={busy}>
          {t("save")}
        </Button>
      </Actions>
    </form>
  );
}

/** View, withdraw or change an answer later (CON-05). */
export function ConsentManager({ consents }: { consents: Resource<Consents> }) {
  const t = useTranslations("consent");
  return (
    <Screen title={t("manageTitle")} lead={t("manageLead")}>
      <Loaded resource={consents}>
        {(list) => <ConsentAnswers list={list} onChange={consents.setData} />}
      </Loaded>
    </Screen>
  );
}

export function ConsentAnswers({
  list,
  onChange,
}: {
  list: Consents;
  onChange: (list: Consents) => void;
}) {
  const t = useTranslations();
  const locale = useLocale();
  const send = useSendConsent();
  const { api, application, reload } = useApplication();
  const save = async (work: Promise<Consents>) => {
    onChange(await work);
    await reload();
  };
  return list.purposes.map((purpose) => {
    const answer = list.items.find((item) => item.purpose === purpose);
    const active = granted(list, purpose);
    const status = active ? "allowed" : answer?.withdrawn_at ? "withdrawn" : "refused";
    const all = list.required.includes(purpose);
    const kept = all && LOAN_STATES.includes(application.state);
    return (
      <Card key={purpose} className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <h2>
            <PurposeTitle purpose={purpose} />
          </h2>
          {answer && (
            <p className="flex flex-wrap items-center gap-2 text-xs text-text-subtle">
              <Badge tone={active ? "success" : "neutral"}>{t(`consent.${status}`)}</Badge>
              <span>{dateTime(answer.withdrawn_at ?? answer.created_at, locale)}</span>
            </p>
          )}
        </div>
        <PurposeText purpose={purpose} />
        <div>
          {active && answer ? (
            <ConfirmButton
              label={t("consent.withdraw")}
              title={t(`purpose.${purpose}.title`)}
              confirm={t(all && !kept ? "consent.withdrawAll" : "consent.withdraw")}
              danger={all && !kept}
              onConfirm={() =>
                save(
                  unwrap(
                    api.POST("/api/v1/me/consents/{consent_id}/withdraw", {
                      params: { ...once(), path: { consent_id: answer.id } },
                    }),
                  ),
                )
              }
            >
              <p>
                {t(
                  kept
                    ? "consent.withdrawKept"
                    : all
                      ? "consent.withdrawAllBody"
                      : "consent.withdrawBody",
                )}
              </p>
              {!all && <p>{t(`purpose.${purpose}.refuse`)}</p>}
            </ConfirmButton>
          ) : (
            application.next_step !== "CLOSED" && (
              <ConfirmButton
                label={t("consent.allow")}
                title={t(`purpose.${purpose}.title`)}
                confirm={t("consent.agree")}
                onConfirm={() => save(send([{ purpose, granted: true }]))}
              >
                <p>{t(`purpose.${purpose}.why`)}</p>
                <p>{t(`purpose.${purpose}.data`)}</p>
                <p>{t(`purpose.${purpose}.keep`)}</p>
              </ConfirmButton>
            )
          )}
        </div>
      </Card>
    );
  });
}
