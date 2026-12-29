"use client";

import { Check, Circle, Copy, LoaderCircle } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { useState } from "react";
import { Button, buttonClass } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Alert, SimulatedBadge } from "@/components/ui/status";
import { cx } from "@/lib/cx";
import { type Schemas, unwrap } from "@/lib/api/client";
import { dateTime } from "@/lib/format";
import { once, useApplication } from "./context";
import { ConfirmButton, Facts, ProblemAlert, Screen, useAction } from "./parts";
import { PATHS, STAGES, stageOf } from "./steps";

const NO_WITHDRAWAL: Schemas["State"][] = [
  "ACCEPTED",
  "DISBURSED_SIMULATED",
  "ACTIVE",
  "COOLING_OFF_EXITED",
  "DECLINED",
  "WITHDRAWN",
  "EXPIRED",
];

export function StatusScreen() {
  const t = useTranslations();
  const { application } = useApplication();
  const step = application.next_step;
  if (step === "CLOSED") return <Closed />;
  const elsewhere = PATHS[step] !== "/apply/status";
  const waiting = step.startsWith("WAIT_");
  const invite = step === "INVITE_COAPPLICANT" || step === "WAIT_COAPPLICANT";
  return (
    <Screen title={t("status.title")}>
      <Card className="flex flex-col items-start gap-3">
        {/* Changes by itself while the page is open, so it announces itself. */}
        <div role="status" className="flex flex-col items-start gap-2">
          {step === "WAIT_CHECKS" && <SimulatedBadge label={t("status.simulatedChecks")} />}
          <h2 className="flex items-center gap-2 text-base font-semibold">
            {waiting && (
              <LoaderCircle aria-hidden className="size-4 shrink-0 animate-spin text-text-subtle" />
            )}
            <span>{t(`next.${step}.title`)}</span>
          </h2>
          <p className="text-sm text-text-muted">{t(`next.${step}.body`)}</p>
        </div>
        {elsewhere && (
          <Link href={PATHS[step]} className={buttonClass({ size: "lg" })}>
            {t("common.continue")}
          </Link>
        )}
      </Card>
      {application.officer_handling && (
        <Alert tone="info" title={t("status.officerTitle")}>
          {t("status.officerBody")}
        </Alert>
      )}
      {invite && <InviteCoapplicant />}
      <Stages current={stageOf(step)} />
      {!NO_WITHDRAWAL.includes(application.state) && <Withdraw />}
    </Screen>
  );
}

function Stages({ current }: { current: number }) {
  const t = useTranslations();
  return (
    <Card>
      <CardHeader title={t("status.steps")} />
      <ol className="flex flex-col gap-1">
        {STAGES.map((stage, index) => {
          const state = index < current ? "done" : index === current ? "now" : "later";
          return (
            <li
              key={stage}
              aria-current={state === "now" ? "step" : undefined}
              className={cx(
                "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm",
                state === "now" ? "bg-surface-sunken font-semibold" : "text-text-muted",
              )}
            >
              {state === "done" ? (
                <Check aria-hidden className="size-4 shrink-0 text-success" />
              ) : (
                <Circle
                  aria-hidden
                  className={cx("size-4 shrink-0", state === "now" && "fill-current")}
                />
              )}
              <span>{t(`stage.${stage}`)}</span>
              <span className="ml-auto text-right text-xs font-medium">{t(`status.${state}`)}</span>
            </li>
          );
        })}
      </ol>
    </Card>
  );
}

function InviteCoapplicant() {
  const t = useTranslations("invite");
  const locale = useLocale();
  const { api, application, reload } = useApplication();
  const { busy, problem, run } = useAction();
  const [link, setLink] = useState<Schemas["LinkIssued"]>();
  const [copied, setCopied] = useState<"yes" | "no">();
  const progress = application.coapplicant;

  const create = async () => {
    setLink(await unwrap(api.POST("/api/v1/me/coapplicant-link", { params: once() })));
    setCopied(undefined);
    await reload();
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link!.url);
      setCopied("yes");
    } catch {
      setCopied("no");
    }
  };
  return (
    <Card className="flex flex-col gap-3">
      <div>
        <CardHeader title={t("title")} />
        <p className="text-sm text-text-muted">{t("body")}</p>
      </div>
      {progress?.invited && (
        <Facts
          items={[
            [t("invited"), t("yes")],
            [t("consented"), t(progress.consented ? "yes" : "notYet")],
            [t("completed"), t(progress.completed ? "yes" : "notYet")],
          ]}
        />
      )}
      {link && (
        <div className="flex flex-col gap-2">
          <p id="invite-link" className="text-sm font-medium">
            {t("link")}
          </p>
          <p
            aria-labelledby="invite-link"
            className="rounded-md border border-border bg-surface-sunken p-3 font-mono text-xs break-all"
          >
            {link.url}
          </p>
          <p className="text-xs text-text-subtle">
            {t("once", { until: dateTime(link.expires_at, locale) })}
          </p>
          <div>
            <Button onClick={() => void copy()}>
              <Copy aria-hidden className="size-4" />
              {t("copy")}
            </Button>
          </div>
          <p role="status" className="text-sm font-medium">
            {copied && t(copied === "yes" ? "copied" : "copyFailed")}
          </p>
        </div>
      )}
      <ProblemAlert error={problem} />
      <div>
        {progress?.invited ? (
          <ConfirmButton
            label={t("replace")}
            title={t("replace")}
            confirm={t("replace")}
            onConfirm={create}
          >
            <p>{t("replaceBody")}</p>
          </ConfirmButton>
        ) : (
          <Button loading={busy} onClick={() => void run(create)}>
            {t("create")}
          </Button>
        )}
      </div>
    </Card>
  );
}

function Withdraw() {
  const t = useTranslations("withdraw");
  const { api, advance } = useApplication();
  return (
    <div>
      <ConfirmButton
        variant="ghost"
        label={t("label")}
        title={t("title")}
        confirm={t("confirm")}
        danger
        onConfirm={async () =>
          advance(await unwrap(api.POST("/api/v1/me/withdraw", { params: once() })))
        }
      >
        <p>{t("body")}</p>
      </ConfirmButton>
    </div>
  );
}

/** Declined, withdrawn or expired. A decline gives reasons and a person to contact (UX-08). */
function Closed() {
  const t = useTranslations("closed");
  const simulated = useTranslations("common")("simulated");
  const { application } = useApplication();
  const { decline_reasons: reasons, grievance, state } = application;
  const kind = state === "DECLINED" || state === "WITHDRAWN" ? state : "EXPIRED";
  return (
    <Screen
      title={t(`${kind}.title`)}
      lead={t(`${kind}.body`)}
      badge={kind === "DECLINED" && <SimulatedBadge label={simulated} />}
    >
      {kind === "DECLINED" && (
        <Card>
          <CardHeader title={t("reasons")} />
          <ul className="flex list-disc flex-col gap-2 pl-5 text-sm">
            {reasons.map(({ code, message }) => (
              <li key={code} lang={application.language}>
                {message}
              </li>
            ))}
            {reasons.length === 0 && <li>{t("noReasons")}</li>}
          </ul>
        </Card>
      )}
      <Card>
        <CardHeader title={t("contact")} />
        <p className="mb-2 text-sm text-text-muted">{t(`${kind}.contact`)}</p>
        <Facts
          items={[
            [t("name"), grievance.name],
            [t("email"), <a key="email" className="underline" href={`mailto:${grievance.email}`}>{grievance.email}</a>],
            [t("phone"), <a key="phone" className="underline" href={`tel:${grievance.phone}`}>{grievance.phone}</a>],
            [t("reference"), application.public_ref],
          ]}
        />
      </Card>
    </Screen>
  );
}

