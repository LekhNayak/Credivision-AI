"use client";

import { type FormEvent, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { SelectField, TextArea } from "@/components/ui/field";
import { Alert, Badge, SimulatedBadge } from "@/components/ui/status";
import { type Schemas, staffApi, unwrap } from "@/lib/api/client";
import { dateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";
import { loadCase } from "./case";
import {
  Checks,
  Decision,
  Documents,
  Locations,
  Location,
  Pairs,
  People,
  Reviews,
  Timeline,
} from "./evidence";
import { AUDIT_RETURN_REASONS, chainStatus, humanize } from "./logic";
import { idempotent, Loaded, NoticeBar, openSigned, PageHeader, useAction } from "./page";

type Case = Schemas["CaseView"];

async function load(id: string) {
  const [view, chain] = await Promise.all([
    loadCase(id),
    unwrap(
      staffApi.GET("/api/v1/staff/applications/{application_id}/audit/verify", {
        params: { path: { application_id: id } },
      }),
    ),
  ]);
  return { view, chain };
}

export function AuditReviewPage({ id }: { id: string }) {
  const resource = useResource(() => load(id));
  const { data, reload } = resource;
  const catchingUp = data && ["PENDING", "UNAVAILABLE"].includes(data.chain.status);
  useEffect(() => {
    if (!catchingUp) return;
    const timer = setInterval(() => document.visibilityState === "visible" && void reload(), 5000);
    return () => clearInterval(timer);
  }, [catchingUp, reload]);
  const [done, setDone] = useState<"PASS" | "RETURN">();
  // Held here so a refusal is still shown after the page reloads without the decision card.
  const action = useAction();
  return (
    <Loaded resource={resource}>
      {({ view, chain }) => {
        const session = view.kyc_sessions.findLast((s) => s.status === "PASSED");
        return (
          <>
            <PageHeader
              title={`Audit case ${view.public_ref}`}
              subtitle={humanize(view.state)}
              actions={
                <Button variant="outline" onClick={() => void resource.reload()}>
                  Verify again
                </Button>
              }
            />
            <NoticeBar
              notice={
                done && {
                  tone: "success",
                  text:
                    done === "PASS"
                      ? "Audit passed. The offer was released to the applicant."
                      : "Returned for a new KYC call.",
                }
              }
            />
            <div className="grid gap-4 xl:grid-cols-2">
              <Chain chain={chain} />
              {session ? (
                <SessionCard session={session} />
              ) : (
                <Alert tone="warning" title="There is no passed KYC session on this case." />
              )}
            </div>
            {view.state === "AUDIT_QUEUED" && !done ? (
              <Verdict
                view={view}
                action={action}
                onDone={(outcome) => {
                  setDone(outcome);
                  void resource.reload();
                }}
                onRefused={reload}
              />
            ) : (
              <NoticeBar notice={action.notice} />
            )}
            <Reviews view={view} />
            <div className="grid gap-4 xl:grid-cols-2">
              <Checks view={view} />
              <Decision view={view} />
              <People view={view} />
              <Documents view={view} />
            </div>
            <Locations view={view} />
            <Timeline view={view} />
          </>
        );
      }}
    </Loaded>
  );
}

function Chain({ chain }: { chain: Schemas["ChainVerification"] }) {
  const status = chainStatus(chain.status, chain.first_bad_seq);
  const anchored = chain.events.filter((e) => e.anchored).length;
  return (
    <Card aria-label="Chain verification">
      <CardHeader
        title="Ledger and history"
        aside={
          <Badge key={status.label} tone={status.tone}>
            {status.label}
          </Badge>
        }
      />
      <p className="text-sm">{status.text}</p>
      <p className="mt-2 text-xs text-text-subtle">
        {`${anchored} of ${chain.events.length} events are on the ledger.`}
      </p>
      {chain.ledger_backend === "fake" && (
        <p className="mt-2 text-sm">
          <SimulatedBadge label="Built-in fake ledger" />{" "}
          <span className="text-text-muted">This is not a Hyperledger Fabric network.</span>
        </p>
      )}
    </Card>
  );
}

function SessionCard({ session }: { session: Schemas["KycSessionView"] }) {
  const { busy, notice, run } = useAction();
  const [url, setUrl] = useState<string>();
  const { recording } = session;
  const get = () =>
    unwrap(
      staffApi.GET("/api/v1/staff/kyc-sessions/{session_id}/recording", {
        params: { path: { session_id: session.id } },
      }),
    );
  return (
    <Card aria-label="Recording">
      <CardHeader
        title="Call recording"
        aside={recording.simulated && <SimulatedBadge label="Simulated recording" />}
      />
      <Pairs
        items={[
          ["Officer", session.officer_name],
          ["Call ended", session.ended_at ? dateTime(session.ended_at) : "Not ended"],
          ["Recording", humanize(recording.status)],
          [
            "SHA-256",
            <span key="hash" className="font-mono text-xs break-all">
              {recording.sha256 ?? "Not stored yet"}
            </span>,
          ],
        ]}
      />
      {session.location && (
        <div className="mt-2 text-sm">
          <Location check={session.location} />
        </div>
      )}
      <div className="mt-3 flex flex-col items-start gap-2">
        <NoticeBar notice={notice} />
        {recording.status === "NOT_RECORDED" ? (
          <Alert tone="danger" title="This call has no recording. Return the case for a new call." />
        ) : recording.status === "IN_PROGRESS" ? (
          <Alert tone="warning" title="The recording is not ready, so this case can't pass yet." />
        ) : url ? (
          <video controls src={url} aria-label="KYC call recording" className="w-full rounded-md" />
        ) : (
          <Button
            variant="outline"
            loading={busy === "recording"}
            onClick={() =>
              void run("recording", async () => {
                if (recording.simulated) await openSigned(get);
                else setUrl((await get()).url);
              })
            }
          >
            {recording.simulated ? "Open recording file" : "Play recording"}
          </Button>
        )}
      </div>
    </Card>
  );
}

function Verdict({
  view,
  action: { busy, notice, run },
  onDone,
  onRefused,
}: {
  view: Case;
  action: ReturnType<typeof useAction>;
  onDone: (outcome: "PASS" | "RETURN") => void;
  onRefused: () => Promise<void>;
}) {
  const [reason, setReason] = useState<Schemas["AuditReason"]>("RECORDING_UNCLEAR");
  const [notes, setNotes] = useState("");
  const [missing, setMissing] = useState(false);

  const send = async (outcome: "PASS" | "RETURN") => {
    const ok = await run(outcome, async () => {
      await unwrap(
        staffApi.POST("/api/v1/staff/applications/{application_id}/audit-review", {
          params: { header: idempotent(), path: { application_id: view.id } },
          body: {
            outcome,
            reason_codes: [outcome === "PASS" ? "SESSION_ACCEPTED" : reason],
            notes: notes.trim() || null,
          },
        }),
      );
      onDone(outcome);
    });
    if (!ok) await onRefused();
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setMissing(!notes.trim());
    if (notes.trim()) void send("RETURN");
  };

  return (
    <Card aria-label="Your decision">
      <CardHeader title="Your decision" />
      <form onSubmit={submit} noValidate className="flex flex-col gap-3">
        <SelectField
          label="Return reason"
          value={reason}
          onChange={(e) => setReason(e.target.value as Schemas["AuditReason"])}
        >
          {Object.entries(AUDIT_RETURN_REASONS).map(([code, label]) => (
            <option key={code} value={code}>
              {label}
            </option>
          ))}
        </SelectField>
        <TextArea
          label="Notes (required to return)"
          value={notes}
          maxLength={2000}
          onChange={(e) => setNotes(e.target.value)}
          error={missing ? "Add notes to explain the return." : undefined}
        />
        <NoticeBar notice={notice} />
        <div className="flex flex-wrap gap-2">
          <Button loading={busy === "PASS"} onClick={() => void send("PASS")}>
            Pass and release the offer
          </Button>
          <Button type="submit" variant="outline" loading={busy === "RETURN"}>
            Return for a new call
          </Button>
        </div>
      </form>
    </Card>
  );
}
