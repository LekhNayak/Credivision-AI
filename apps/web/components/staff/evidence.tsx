"use client";

/** Read-only case evidence, shared by the officer and the auditor (OFF-02, AUD-02). */
import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Badge, SimulatedBadge, type Tone } from "@/components/ui/status";
import { type Schemas, staffApi, unwrap } from "@/lib/api/client";
import { cx } from "@/lib/cx";
import { dateTime, percent, rupees } from "@/lib/format";
import { CHECKLIST, humanize } from "./logic";
import { NoticeBar, openSigned, useAction } from "./page";

type Case = Schemas["CaseView"];

const STATUS_TONE: Record<Schemas["CheckStatus"], Tone> = {
  OK: "success",
  MISMATCH: "danger",
  NOT_FOUND: "warning",
  REVIEW: "warning",
  UNAVAILABLE: "warning",
  NOT_RUN: "neutral",
};

function display(key: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return "Not given";
  if (key.endsWith("_paise")) return rupees(Number(value));
  return String(value);
}

export function Pairs({ items }: { items: [string, React.ReactNode][] }) {
  return (
    <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-2">
      {items.map(([name, value]) => (
        <div key={name}>
          <dt className="text-xs text-text-subtle">{name}</dt>
          <dd className="break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function FieldsAndTranscript({ view }: { view: Case }) {
  const [shown, setShown] = useState<string>();
  const jump = (turnId: string) => {
    setShown(turnId);
    const turn = document.getElementById(`turn-${turnId}`);
    turn?.focus();
    turn?.scrollIntoView({ block: "nearest" });
  };
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card aria-label="Confirmed fields">
        <CardHeader title="Confirmed fields" />
        <ul className="flex flex-col">
          {view.fields.map((field) => (
            <li key={field.key} className="border-t py-2 text-sm first:border-t-0">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="text-text-subtle">{humanize(field.key.replace("_paise", ""))}</span>
                <span className="font-medium">{display(field.key, field.value)}</span>
              </div>
              <div className="text-xs text-text-subtle">
                {humanize(field.status) +
                  (field.source ? `, from ${humanize(field.source).toLowerCase()}` : "")}
              </div>
              {field.evidence_quote &&
                (field.source_turn_id ? (
                  <button
                    type="button"
                    onClick={() => jump(field.source_turn_id as string)}
                    className="text-left text-xs underline underline-offset-4"
                  >
                    {`“${field.evidence_quote}”`}
                  </button>
                ) : (
                  <q className="text-xs text-text-muted">{field.evidence_quote}</q>
                ))}
            </li>
          ))}
        </ul>
      </Card>
      <Card aria-label="Transcript">
        <CardHeader title="Transcript" />
        {view.transcript.length === 0 ? (
          <p className="text-sm text-text-muted">No interview was recorded as text.</p>
        ) : (
          <ol
            // A scrollable region must be reachable with the keyboard.
            tabIndex={0}
            aria-label="Interview turns"
            className="flex max-h-128 flex-col gap-2 overflow-y-auto"
          >
            {view.transcript.map((turn) => (
              <li
                key={turn.id}
                id={`turn-${turn.id}`}
                tabIndex={-1}
                aria-current={shown === turn.id ? "true" : undefined}
                className={cx(
                  "rounded-md border p-2 text-sm transition-colors duration-(--cv-duration-medium)",
                  shown === turn.id ? "border-primary bg-accent" : "border-border",
                )}
              >
                <span className="text-xs font-medium">
                  {(turn.speaker === "AGENT" ? "AI assistant" : "Applicant") +
                    (shown === turn.id ? " (selected source)" : "")}
                </span>
                <p lang={turn.language}>{turn.text}</p>
              </li>
            ))}
          </ol>
        )}
      </Card>
    </div>
  );
}

export function People({ view }: { view: Case }) {
  return (
    <Card aria-label="People">
      <CardHeader title="People" />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-1 2xl:grid-cols-2">
        {view.people.map((person) => (
          <div key={person.role}>
            <h3 className="mb-1 text-sm font-semibold">{humanize(person.role)}</h3>
            <Pairs
              items={[
                ["Name", person.full_name ?? "Not given"],
                ["Phone", person.contact?.phone_masked ?? "Not given"],
                ["Email", person.contact?.email_masked ?? "Not given"],
                ["PAN", person.contact?.pan_masked ?? "Not given"],
              ]}
            />
          </div>
        ))}
      </div>
    </Card>
  );
}

export function Documents({ view }: { view: Case }) {
  const { busy, notice, run } = useAction();
  const open = (id: string) =>
    run(id, () =>
      openSigned(() =>
        unwrap(
          staffApi.GET("/api/v1/staff/documents/{document_id}/url", {
            params: { path: { document_id: id } },
          }),
        ),
      ),
    );
  return (
    <Card aria-label="Documents">
      <CardHeader title="Documents" />
      <NoticeBar notice={notice} className="mb-3" />
      {view.documents.length === 0 && <p className="text-sm text-text-muted">No documents.</p>}
      <ul className="flex flex-col">
        {view.documents.map((doc) => (
          <li key={doc.id} className="flex flex-wrap items-start gap-3 border-t py-2 first:border-t-0">
            <div className="min-w-0 flex-1 text-sm">
              <p className="font-medium">
                {humanize(doc.type)} <span className="font-regular">({humanize(doc.person_role)})</span>
              </p>
              <p className="text-xs text-text-subtle">{dateTime(doc.created_at)}</p>
              <p className="text-xs break-words text-text-muted">
                {Object.entries(doc.extracted)
                  .filter(([key]) => key !== "reader")
                  .map(([key, value]) => `${humanize(key.replace("_paise", ""))}: ${display(key, value)}`)
                  .join(" · ")}
              </p>
            </div>
            {doc.status === "ACCEPTED" ? (
              <Button variant="outline" loading={busy === doc.id} onClick={() => void open(doc.id)}>
                <ExternalLink aria-hidden className="size-4" />
                Open
                <span className="sr-only">
                  {" "}
                  {humanize(doc.type)} in a new tab
                </span>
              </Button>
            ) : (
              <Badge tone="danger">Rejected: {humanize(doc.reject_code ?? "UNKNOWN")}</Badge>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function CheckResult({ check }: { check: Schemas["CheckView"] }) {
  const result = typeof check.result.result === "string" ? check.result.result : undefined;
  const score = typeof check.result.score === "number" ? check.result.score : undefined;
  const reason = typeof check.result.reason === "string" ? check.result.reason : undefined;
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="font-medium">{humanize(check.type)}</span>
      <span className="text-xs text-text-subtle">{humanize(check.subject_role)}</span>
      <Badge key={check.status} tone={STATUS_TONE[check.status]}>{humanize(check.status)}</Badge>
      {check.simulated && <SimulatedBadge />}
      {check.calibrated === false && <Badge>Uncalibrated</Badge>}
      {(result || reason) && (
        <span className="text-xs text-text-muted">
          {humanize(result ?? (reason as string)) +
            (score !== undefined ? `, score ${score.toFixed(2)}` : "")}
        </span>
      )}
    </div>
  );
}

export function Checks({ view }: { view: Case }) {
  return (
    <Card aria-label="Checks">
      <CardHeader title="Checks" />
      {view.checks.length === 0 && <p className="text-sm text-text-muted">No checks have run.</p>}
      <ul className="flex flex-col gap-2">
        {view.checks.map((check) => (
          <li key={check.id}>
            <CheckResult check={check} />
          </li>
        ))}
      </ul>
    </Card>
  );
}

const OUTCOME_TONE = { APPROVE: "success", REFER: "warning", DECLINE: "danger" } as const;

export function Decision({ view }: { view: Case }) {
  const decision = view.decisions.at(-1);
  const terms = decision?.terms;
  return (
    <Card aria-label="Decision">
      <CardHeader
        title="Rules decision"
        aside={
          decision && (
            <Badge key={decision.outcome} tone={OUTCOME_TONE[decision.outcome]}>{humanize(decision.outcome)}</Badge>
          )
        }
      />
      {!decision && <p className="text-sm text-text-muted">The rules have not run.</p>}
      {decision && (
        <div className="flex flex-col gap-3">
          <ul className="list-disc pl-5 text-sm">
            {decision.reasons.map((reason) => (
              <li key={reason.code}>{reason.message}</li>
            ))}
          </ul>
          {terms ? (
            <Pairs
              items={[
                ["Requested", rupees(terms.requested_amount_paise)],
                ["Offer", rupees(terms.offer_amount_paise)],
                ["Monthly instalment", rupees(terms.emi_paise)],
                ["Tenure", `${terms.tenure_months} months`],
                ["Annual rate", percent(terms.annual_rate_bps)],
                ["APR", percent(terms.apr_bps)],
              ]}
            />
          ) : (
            <p className="text-sm text-text-muted">No terms were calculated.</p>
          )}
          <p className="text-xs text-text-subtle">
            {`Policy ${decision.policy_version} (demo), ${dateTime(decision.created_at)}`}
          </p>
        </div>
      )}
    </Card>
  );
}

export function Reviews({ view }: { view: Case }) {
  if (view.reviews.length === 0) return null;
  return (
    <Card aria-label="Reviews">
      <CardHeader title="Staff reviews" />
      <ul className="flex flex-col gap-4">
        {view.reviews.map((review) => (
          <li key={review.id} className="text-sm wrap-anywhere">
            <p className="font-medium">
              {humanize(review.type)}: {humanize(review.outcome)} by {review.reviewer_name}
            </p>
            <p className="text-xs text-text-subtle">
              {dateTime(review.created_at)} · {review.reason_codes.map(humanize).join(", ")}
            </p>
            {review.notes && <p className="text-text-muted">{review.notes}</p>}
            {Object.keys(review.checklist).length > 0 && (
              <ul className="mt-1 grid gap-1 sm:grid-cols-2">
                {Object.entries(CHECKLIST).map(([item, label]) => (
                  <li key={item} className="text-xs">
                    {review.checklist[item] ? "Yes" : "No"}: {label}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function Locations({ view }: { view: Case }) {
  if (view.device_checks.length === 0) return null;
  return (
    <Card aria-label="Location checks">
      <CardHeader title="Location checks" />
      <ul className="flex flex-col gap-2 text-sm">
        {view.device_checks.map((check) => (
          <li key={check.created_at}>
            <Location check={check} />
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function Location({ check }: { check: Schemas["DeviceCheckRecord"] }) {
  const place =
    check.lat === null || check.lng === null
      ? "no coordinates"
      : `${check.lat.toFixed(4)}, ${check.lng.toFixed(4)}` +
        (check.accuracy_m === null ? "" : ` (±${Math.round(check.accuracy_m)} m)`);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Badge key={check.result} tone={check.result === "OK" ? "success" : "warning"}>
        {humanize(check.result)}
      </Badge>
      <span>
        {`${humanize(check.session_type)}: ${place}, IP country ${check.ip_country ?? "unknown"}`}
      </span>
      <span className="text-xs text-text-subtle">{dateTime(check.created_at)}</span>
    </div>
  );
}

export function Timeline({ view }: { view: Case }) {
  return (
    <Card aria-label="Timeline">
      <CardHeader title="Timeline" />
      <ol tabIndex={0} aria-label="Audit events" className="max-h-128 overflow-y-auto text-sm">
        {view.timeline.map((event) => (
          <li key={event.seq} className="flex flex-wrap items-center gap-2 border-t py-1.5">
            <span className="w-6 text-xs text-text-subtle">{event.seq}</span>
            <span className="min-w-0 flex-1">
              {humanize(event.event_type)}
              <span className="text-xs text-text-subtle">
                {" "}
                by {humanize(event.actor_type).toLowerCase()}
              </span>
            </span>
            {event.ledger_status && (
              <Badge
                key={event.ledger_status}
                tone={event.ledger_status === "ANCHORED" ? "success" : "warning"}
              >
                {`Ledger: ${humanize(event.ledger_status).toLowerCase()}`}
              </Badge>
            )}
            <span className="text-xs text-text-subtle">{dateTime(event.occurred_at)}</span>
          </li>
        ))}
      </ol>
    </Card>
  );
}
