"use client";

import { ChevronDown, FileDown } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect } from "react";
import { buttonClass, Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { LoadingState } from "@/components/ui/states";
import { Alert, SimulatedBadge } from "@/components/ui/status";
import { type Schemas, unwrap } from "@/lib/api/client";
import { dateTime, percent, rupees } from "@/lib/format";
import { useResource } from "@/lib/use-resource";
import { once, useApplication } from "./context";
import { ConfirmButton, Facts, FocusHeading, Loaded, ProblemAlert, Screen, useAction } from "./parts";

type Offer = Schemas["OfferView"];

/** The simulated loan appears about two seconds after acceptance. */
const LOAN_POLL_MS = 2000;

export function OfferScreen() {
  const { api, application, reload } = useApplication();
  const pending = application.state === "ACCEPTED";
  const offer = useResource(
    () => unwrap(api.GET("/api/v1/me/offer")),
    pending ? LOAN_POLL_MS : undefined,
  );
  // The loan has moved the application on. Loading that also ends the polling.
  const arrived = pending && Boolean(offer.data?.loan);
  useEffect(() => {
    if (arrived) void reload();
  }, [arrived, reload]);
  return (
    <Loaded resource={offer}>
      {(view) => <OfferDetails offer={view} onChange={offer.setData} />}
    </Loaded>
  );
}

function OfferDetails({ offer, onChange }: { offer: Offer; onChange: (offer: Offer) => void }) {
  const t = useTranslations("offer");
  const simulated = useTranslations("common")("simulated");
  const locale = useLocale();
  const { kfs, explanation, loan } = offer;
  const { terms } = kfs;
  return (
    <Screen
      title={t(offer.accepted_at ? "loanTitle" : "title")}
      lead={
        offer.accepted_at ? undefined : t("lead", { until: dateTime(kfs.valid_until, locale) })
      }
      badge={<SimulatedBadge label={simulated} />}
    >
      {offer.accepted_at && (loan ? <Loan offer={offer} onChange={onChange} /> : <Pending />)}
      {explanation.length > 0 && !offer.accepted_at && (
        <Alert tone="info" title={t("lower", { asked: rupees(terms.requested_amount_paise) })}>
          {explanation.map(({ code, message }) => (
            <p key={code}>{message}</p>
          ))}
        </Alert>
      )}
      {offer.accepted_at ? (
        <KeyFacts kfs={kfs} />
      ) : (
        // The decision stays beside the costs while they are read.
        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_--spacing(80)]">
          <div className="flex min-w-0 flex-col gap-4">
            <KeyFacts kfs={kfs} />
          </div>
          <div className="xl:sticky xl:top-0">
            <Decide offer={offer} onChange={onChange} />
          </div>
        </div>
      )}
    </Screen>
  );
}

/** Every item of OFR-01. */
function KeyFacts({ kfs }: { kfs: Schemas["KeyFactStatement"] }) {
  const t = useTranslations("offer");
  const locale = useLocale();
  const { terms } = kfs;
  return (
    <>
      <Card className="flex flex-col gap-1">
        <h2 className="text-sm font-semibold">{t("kfs")}</h2>
        <p className="mt-2 text-xs text-text-muted">{t("amount")}</p>
        <p className="text-3xl font-bold tabular-nums">{rupees(terms.offer_amount_paise)}</p>
        <Facts
          items={[
            [t("emi"), rupees(terms.emi_paise)],
            [t("tenure"), t("months", { count: terms.tenure_months })],
            [t("rate"), percent(terms.annual_rate_bps)],
            [t("apr"), percent(terms.apr_bps)],
            [t("lastInstalment"), rupees(terms.final_instalment_paise)],
            [t("interestTotal"), rupees(terms.total_interest_paise)],
            [t("payable"), rupees(terms.total_payable_paise)],
            [t("fee"), rupees(terms.processing_fee_paise)],
            [t("tax"), rupees(terms.fee_tax_paise)],
            [t("net"), rupees(terms.net_disbursed_paise)],
          ]}
        />
        <p className="mt-1 text-xs text-text-subtle">{t("aprNote")}</p>
      </Card>
      <Card>
        <Facts
          items={[
            [t("proposal"), kfs.proposal_no],
            [t("issued"), dateTime(kfs.issued_at, locale)],
            [t("valid"), dateTime(kfs.valid_until, locale)],
            [t("lender"), kfs.lender_name],
            [t("borrower"), kfs.borrower_name],
            [t("coapplicant"), kfs.coapplicant_name],
          ]}
        />
      </Card>
      <Card className="flex flex-col gap-2 text-sm">
        <h2 className="font-semibold">{t("cooling")}</h2>
        <p className="text-text-muted">{t("coolingNote", { days: kfs.cooling_off_days })}</p>
        <h2 className="mt-2 font-semibold">{t("grievance")}</h2>
        <p className="text-text-muted">
          {kfs.grievance.name}, {kfs.grievance.email},{" "}
          <span className="whitespace-nowrap">{kfs.grievance.phone}</span>
        </p>
      </Card>
      <Schedule rows={kfs.schedule} />
      <div>
        <a href="/api/v1/me/offer/kfs.pdf" download className={buttonClass({ variant: "outline" })}>
          <FileDown aria-hidden className="size-4" />
          <span>{t("pdf")}</span>
        </a>
      </div>
    </>
  );
}

/** Rupees without the sign, which the caption gives once, so the columns fit in 360 px. */
const amount = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2 });
const plain = (paise: number) => amount.format(paise / 100);

function Schedule({ rows }: { rows: Schemas["Instalment"][] }) {
  const t = useTranslations("offer");
  return (
    <details className="group rounded-lg border border-border bg-surface-raised">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-lg px-4 py-3 text-sm font-semibold transition-colors hover:bg-surface sm:px-5">
        <span>{t("schedule", { count: rows.length })}</span>
        <ChevronDown aria-hidden className="size-4 text-text-subtle transition-transform group-open:rotate-180" />
      </summary>
      <table className="w-full text-right text-xs tabular-nums">
        <caption className="px-4 pb-2 text-left text-text-muted">{t("scheduleNote")}</caption>
        <thead>
          <tr className="border-y border-border bg-surface-sunken text-text-muted">
            {(["number", "opening", "instalment", "principal", "interest", "closing"] as const).map(
              (column) => (
                <th
                  key={column}
                  scope="col"
                  className={`px-1 py-2 font-medium first:pl-3 last:pr-3 ${column === "opening" ? "hidden sm:table-cell" : ""}`}
                >
                  {t(column)}
                </th>
              ),
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.number} className="border-b border-border last:border-b-0">
              <th scope="row" className="py-1.5 pr-1 pl-3 font-medium">
                {row.number}
              </th>
              <td className="hidden px-1 sm:table-cell">{plain(row.opening_paise)}</td>
              <td className="px-1">{plain(row.instalment_paise)}</td>
              <td className="px-1">{plain(row.principal_paise)}</td>
              <td className="px-1">{plain(row.interest_paise)}</td>
              <td className="pr-3 pl-1">{plain(row.closing_paise)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

/** "I understand" first, then "I accept" (OFR-02). */
function Decide({ offer, onChange }: { offer: Offer; onChange: (offer: Offer) => void }) {
  const t = useTranslations("offer");
  const { api, reload } = useApplication();
  const { busy, problem, run } = useAction();
  const understood = offer.acknowledged_at !== null;
  const send = (path: "/api/v1/me/offer/acknowledge" | "/api/v1/me/offer/accept") =>
    run(async () => {
      try {
        onChange(await unwrap(api.POST(path, { params: once() })));
      } finally {
        await reload(); // an expired offer closes the application
      }
    });
  return (
    <Card className="flex flex-col gap-3">
      <FocusOn key={String(understood)} skip={!understood}>
        {t(understood ? "acceptTitle" : "understandTitle")}
      </FocusOn>
      <p className="text-sm text-text-muted">{t(understood ? "acceptBody" : "understandBody")}</p>
      <ProblemAlert error={problem} />
      <Button
        size="lg"
        variant={understood ? "outline" : "primary"}
        loading={busy && !understood}
        disabled={understood}
        onClick={() => void send("/api/v1/me/offer/acknowledge")}
      >
        {t(understood ? "understood" : "understand")}
      </Button>
      <Button
        size="lg"
        variant={understood ? "primary" : "outline"}
        loading={busy && understood}
        disabled={!understood}
        onClick={() => void send("/api/v1/me/offer/accept")}
      >
        {t("accept")}
      </Button>
      <p className="text-xs text-text-subtle">
        <span>{t("decline")}</span>{" "}
        <Link href="/apply/status" className="font-medium text-text underline underline-offset-4">
          {t("declineLink")}
        </Link>
      </p>
    </Card>
  );
}

function FocusOn({ skip, children }: { skip: boolean; children: string }) {
  if (skip) return <h2 className="text-base font-semibold">{children}</h2>;
  return <FocusHeading className="text-base font-semibold">{children}</FocusHeading>;
}

function Pending() {
  const t = useTranslations("offer");
  return (
    <Card>
      <FocusHeading className="text-base font-semibold">{t("acceptedTitle")}</FocusHeading>
      <LoadingState label={t("preparing")} />
    </Card>
  );
}

/** The simulated loan and the cooling-off exit (OFR-07 to OFR-09). */
function Loan({ offer, onChange }: { offer: Offer; onChange: (offer: Offer) => void }) {
  const t = useTranslations("offer");
  const locale = useLocale();
  const { api, reload } = useApplication();
  const loan = offer.loan!;
  const quote = loan.exit_quote_paise;
  return (
    <Card className="flex flex-col gap-3">
      <FocusHeading key={String(loan.exited_at)} className="text-base font-semibold">
        {t(loan.exited_at ? "exitedTitle" : "disbursedTitle")}
      </FocusHeading>
      <p className="text-sm text-text-muted">{t(loan.exited_at ? "exitedBody" : "disbursedBody")}</p>
      <Facts
        items={[
          [t("net"), rupees(offer.kfs.terms.net_disbursed_paise)],
          [t("disbursedAt"), dateTime(loan.disbursed_at, locale)],
          ...(loan.exited_at
            ? ([
                [t("exitedAt"), dateTime(loan.exited_at, locale)],
                [t("exitPaid"), rupees(loan.exit_amount_paise ?? 0)],
              ] as [string, string][])
            : ([
                [t("coolingUntil"), dateTime(loan.cooling_off_until, locale)],
                ...(quote === null ? [] : [[t("exitQuote"), rupees(quote)]]),
              ] as [string, string][])),
        ]}
      />
      {!loan.exited_at &&
        (quote === null ? (
          <p className="text-sm text-text-muted">{t("windowOver")}</p>
        ) : (
          <div>
            <ConfirmButton
              label={t("exit")}
              title={t("exit")}
              confirm={t("exitConfirm")}
              danger
              onConfirm={async () => {
                onChange(
                  await unwrap(api.POST("/api/v1/me/loan/cooling-off-exit", { params: once() })),
                );
                await reload();
              }}
            >
              <p>{t("exitBody", { amount: rupees(quote) })}</p>
            </ConfirmButton>
          </div>
        ))}
    </Card>
  );
}
