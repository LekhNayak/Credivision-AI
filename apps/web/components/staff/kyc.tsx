"use client";

import { Circle } from "lucide-react";
import Link from "next/link";
import { type RefObject, useId, useRef, useState } from "react";
import { Button, buttonClass } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Checkbox, SelectField, TextArea } from "@/components/ui/field";
import { Alert, Badge } from "@/components/ui/status";
import { ApiError, type Schemas, staffApi, unwrap } from "@/lib/api/client";
import { dateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";
import { loadCase } from "./case";
import { CheckResult, Location, Pairs } from "./evidence";
import { CHECKLIST, humanize, KYC_FAIL_REASONS, passBlockers } from "./logic";
import { idempotent, Loaded, NoticeBar, PageHeader, useAction } from "./page";
import { CallVideo, frameOf } from "./video";

type Case = Schemas["CaseView"];
type Session = Schemas["KycSessionView"];
type Kind = Schemas["Body_capture_kyc_evidence"]["type"];
type Outcome = Schemas["KycCompleteRequest"];

async function load(id: string) {
  const view = await loadCase(id);
  const live = view.kyc_sessions.find((s) => s.status === "IN_CALL");
  const session = live
    ? await unwrap(
        staffApi.GET("/api/v1/staff/kyc-sessions/{session_id}", {
          params: { path: { session_id: live.id } },
        }),
      )
    : undefined;
  return { view, session };
}

export function KycPage({ id }: { id: string }) {
  const resource = useResource(() => load(id), 4_000);
  return (
    <Loaded resource={resource}>
      {({ view, session }) => (
        <Call view={view} session={session} reload={resource.reload} />
      )}
    </Loaded>
  );
}

function Call({
  view,
  session,
  reload,
}: {
  view: Case;
  session: Session | undefined;
  reload: () => Promise<void>;
}) {
  const { busy, notice, run } = useAction();
  const [ended, setEnded] = useState<Session["status"]>();
  const back = (
    <Link href={`/staff/cases/${view.id}`} className={buttonClass({ variant: "outline" })}>
      Back to case
    </Link>
  );

  const claim = () =>
    run("claim", async () => {
      await unwrap(
        staffApi.POST("/api/v1/staff/applications/{application_id}/claim", {
          params: { header: idempotent(), path: { application_id: view.id } },
        }),
      );
      await reload();
    });
  const start = () =>
    run("start", async () => {
      await unwrap(
        staffApi.POST("/api/v1/staff/applications/{application_id}/kyc-sessions", {
          params: { header: idempotent(), path: { application_id: view.id } },
        }),
      );
      setEnded(undefined);
      await reload();
    });

  return (
    <>
      <PageHeader title={`KYC call, case ${view.public_ref}`} actions={back} />
      {ended && (
        <Alert
          tone={ended === "PASSED" ? "success" : ended === "FAILED" ? "danger" : "warning"}
          title={
            {
              PASSED: "KYC passed. The case is waiting for the auditor.",
              FAILED: "KYC failed. The application is declined.",
              DROPPED: "The call was marked dropped. Start a new session when ready.",
              IN_CALL: "",
            }[ended]
          }
        />
      )}
      <NoticeBar notice={notice} />
      {!view.claimed_by_me ? (
        <Alert
          tone="warning"
          title={view.claimed_by ? `${view.claimed_by} holds this case.` : "Claim the case first."}
          action={
            !view.claimed_by && (
              <Button loading={busy === "claim"} onClick={() => void claim()}>
                Claim case
              </Button>
            )
          }
        />
      ) : session ? (
        <Live
          key={session.id}
          view={view}
          session={session}
          reload={reload}
          onEnded={setEnded}
        />
      ) : view.state === "KYC_QUEUED" ? (
        <Card>
          <CardHeader title="Start a new session" />
          <p className="mb-3 text-sm text-text-muted">
            The applicant joins from their own page after you start. Every call is recorded.
          </p>
          <Button loading={busy === "start"} onClick={() => void start()}>
            Start KYC call
          </Button>
        </Card>
      ) : (
        !ended && <Alert title={`No call is open. The case is in ${humanize(view.state)}.`} />
      )}
    </>
  );
}

function Live({
  view,
  session,
  reload,
  onEnded,
}: {
  view: Case;
  session: Session;
  reload: () => Promise<void>;
  onEnded: (status: Session["status"]) => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const { busy, notice, run } = useAction();
  const [checklist, setChecklist] = useState<Partial<Record<Schemas["ChecklistItem"], boolean>>>({});
  const [notes, setNotes] = useState("");
  const [failing, setFailing] = useState(false);
  const [reason, setReason] = useState<Schemas["KycReason"]>("PROMPTING_OBSERVED");
  const blockers = passBlockers(checklist, session);
  // The room token is only given to the officer who leads the call.
  const leading = session.livekit !== null;
  const applicant = view.people.find((p) => p.role === "APPLICANT");
  const field = (key: string) => view.fields.find((f) => f.key === key)?.value ?? "Not given";
  const recording = session.recording.status === "IN_PROGRESS";

  const complete = async (body: Outcome) => {
    const ok = await run(body.outcome, async () => {
      const done = await unwrap(
        staffApi.POST("/api/v1/staff/kyc-sessions/{session_id}/complete", {
          params: { header: idempotent(), path: { session_id: session.id } },
          body,
        }),
      );
      onEnded(done.status);
      await reload();
    });
    if (ok) setFailing(false);
  };

  const send = (kind: Kind, take: () => Promise<File>) =>
    run(
      kind,
      async () => {
        const file = await take().catch((error: Error) => {
          throw new ApiError("NO_PICTURE", error.message, 0);
        });
        const form = new FormData();
        form.set("type", kind);
        form.set("file", file);
        await unwrap(
          staffApi.POST("/api/v1/staff/kyc-sessions/{session_id}/captures", {
            params: { header: idempotent(), path: { session_id: session.id } },
            body: { type: kind, file: "" },
            bodySerializer: () => form,
          }),
        );
        await reload();
      },
      "Capture saved.",
    );

  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <div className="flex min-w-0 flex-col gap-4">
        <Card aria-label="Call">
          <CardHeader
            title="Call"
            aside={
              recording ? (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-danger-line bg-danger-soft px-2.5 py-0.5 text-xs font-medium text-danger">
                  <Circle aria-hidden className="size-2.5 fill-current" />
                  {session.recording.simulated ? "Recording (simulated)" : "Recording"}
                </span>
              ) : (
                <Badge>Not recording yet</Badge>
              )
            }
          />
          {session.livekit ? (
            <CallVideo join={session.livekit} applicantVideo={video} />
          ) : (
            <Alert tone="warning" title={`${session.officer_name} leads this call.`}>
              You can only mark it as dropped.
            </Alert>
          )}
          <p role="status" className="mt-2 text-sm">
            {session.applicant_joined
              ? "The applicant has joined."
              : "Waiting for the applicant to join."}
          </p>
          {session.location && (
            <div className="mt-1 text-sm">
              <Location check={session.location} />
            </div>
          )}
        </Card>
        {leading && (
          <Card aria-label="Captures">
            <CardHeader title="Captures" />
            <NoticeBar notice={notice} className="mb-3" />
            <div className="grid gap-4 sm:grid-cols-2">
              <Capture
                title="Customer photo"
                kind="KYC_CUSTOMER_PHOTO"
                taken={session.customer_photo}
                video={video}
                live={!session.livekit?.simulated}
                busy={busy === "KYC_CUSTOMER_PHOTO"}
                send={send}
              />
              <Capture
                title="PAN image"
                kind="KYC_PAN_IMAGE"
                taken={session.pan_image}
                video={video}
                live={!session.livekit?.simulated}
                busy={busy === "KYC_PAN_IMAGE"}
                send={send}
              />
            </div>
          </Card>
        )}
        <Card aria-label="Assistance">
          <CardHeader title="Face match and liveness (assistance only)" />
          <p className="mb-2 text-xs text-text-subtle">
            These are signals to help you look. They never pass or fail anyone.
          </p>
          <div className="flex flex-col gap-2">
            {session.face_match ? (
              <CheckResult check={session.face_match} />
            ) : (
              <p className="text-sm text-text-muted">Face match: not run yet.</p>
            )}
            {session.liveness ? (
              <CheckResult check={session.liveness} />
            ) : (
              <p className="text-sm text-text-muted">Liveness: not run yet.</p>
            )}
          </div>
        </Card>
        <Card aria-label="Application">
          <CardHeader title="Compare with the application" />
          <Pairs
            items={[
              ["Name", String(field("applicant_name"))],
              ["Date of birth", String(field("applicant_dob"))],
              ["PAN", applicant?.contact?.pan_masked ?? "Not given"],
              ["Course", String(field("course_name"))],
              ["Institution", String(field("institution_name"))],
              ["Started", dateTime(session.created_at)],
            ]}
          />
        </Card>
      </div>
      <div className="flex min-w-0 flex-col gap-4">
        <Card aria-label="Questions">
          <CardHeader title="Ask these" />
          <ol className="list-decimal pl-5 text-sm">
            {session.questions.map((q) => (
              <li key={q} lang={view.language} className="mb-1">
                {q}
              </li>
            ))}
          </ol>
          <p className="mt-3 text-xs text-text-subtle">Ask the applicant to say this phrase:</p>
          <p lang={view.language} className="text-lg font-semibold">
            {session.phrase}
          </p>
        </Card>
        <Card aria-label="Checklist and outcome">
          <CardHeader title="Checklist" />
          <fieldset disabled={!leading} className="flex flex-col gap-2">
            <legend className="sr-only">Every item must be checked to pass</legend>
            {session.checklist_items.map((item) => (
              <Checkbox
                key={item}
                label={CHECKLIST[item]}
                checked={checklist[item] ?? false}
                onChange={(e) => setChecklist((old) => ({ ...old, [item]: e.target.checked }))}
              />
            ))}
          </fieldset>
          <div className="mt-3 flex flex-col gap-3">
            {leading && (
              <TextArea
                label="Notes"
                value={notes}
                maxLength={2000}
                onChange={(e) => setNotes(e.target.value)}
              />
            )}
            {/* Without the captures card there is nowhere else to show a refused action. */}
            {!leading && <NoticeBar notice={notice} />}
            {leading && blockers.length > 0 && (
              <p className="text-xs text-text-muted">{`Before passing: ${blockers.join(", ")}.`}</p>
            )}
            <div className="flex flex-wrap gap-2">
              {leading && (
                <>
                  <Button
                    disabled={blockers.length > 0}
                    loading={busy === "PASS"}
                    onClick={() =>
                      void complete({
                        outcome: "PASS",
                        checklist,
                        reason_codes: ["CHECKLIST_COMPLETE"],
                        notes: notes.trim() || null,
                      })
                    }
                  >
                    Pass KYC
                  </Button>
                  <Button variant="danger" onClick={() => setFailing(true)}>
                    Fail
                  </Button>
                </>
              )}
              <Button
                variant="outline"
                loading={busy === "DROPPED"}
                onClick={() =>
                  void complete({
                    outcome: "DROPPED",
                    checklist: {},
                    reason_codes: ["CALL_DROPPED"],
                    notes: null,
                  })
                }
              >
                Call dropped
              </Button>
            </div>
          </div>
        </Card>
      </div>
      <Dialog open={failing} title="Fail this KYC session" onClose={() => setFailing(false)}>
        <p className="text-text-muted">Failing declines the application.</p>
        <SelectField
          label="Reason"
          value={reason}
          onChange={(e) => setReason(e.target.value as Schemas["KycReason"])}
        >
          {Object.entries(KYC_FAIL_REASONS).map(([code, label]) => (
            <option key={code} value={code}>
              {label}
            </option>
          ))}
        </SelectField>
        <TextArea
          label="Notes (required)"
          value={notes}
          maxLength={2000}
          onChange={(e) => setNotes(e.target.value)}
        />
        <NoticeBar notice={notice} />
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => setFailing(false)}>
            Cancel
          </Button>
          <Button
            variant="danger"
            disabled={!notes.trim()}
            loading={busy === "FAIL"}
            onClick={() =>
              void complete({
                outcome: "FAIL",
                checklist,
                reason_codes: [reason],
                notes: notes.trim(),
              })
            }
          >
            Confirm fail
          </Button>
        </div>
      </Dialog>
    </div>
  );
}

function Capture({
  title,
  kind,
  taken,
  video,
  live,
  busy,
  send,
}: {
  title: string;
  kind: Kind;
  taken: Schemas["CaseDocument"] | null;
  video: RefObject<HTMLVideoElement | null>;
  live: boolean;
  busy: boolean;
  send: (kind: Kind, take: () => Promise<File>) => Promise<boolean>;
}) {
  const id = useId();
  return (
    <div className="flex flex-col items-start gap-2 text-sm">
      <h3 className="font-semibold">{title}</h3>
      <Badge key={String(!!taken)} tone={taken ? "success" : "neutral"}>
        {taken ? "Captured" : "Not captured"}
      </Badge>
      {live && (
        <Button variant="outline" loading={busy} onClick={() => void send(kind, () => frameOf(video.current))}>
          Capture from video
        </Button>
      )}
      <label htmlFor={id} className="text-xs text-text-subtle">
        Or upload: {title}
      </label>
      <input
        id={id}
        type="file"
        accept="image/jpeg,image/png"
        disabled={busy}
        className="max-w-full text-xs"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) void send(kind, async () => file);
        }}
      />
    </div>
  );
}
