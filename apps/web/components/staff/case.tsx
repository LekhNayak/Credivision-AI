"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";
import { Button, buttonClass } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Checkbox, SelectField, TextArea } from "@/components/ui/field";
import { Alert, Badge } from "@/components/ui/status";
import { type Schemas, staffApi, unwrap } from "@/lib/api/client";
import { useResource } from "@/lib/use-resource";
import {
  Checks,
  Decision,
  Documents,
  FieldsAndTranscript,
  Locations,
  People,
  Reviews,
  Timeline,
} from "./evidence";
import { CREDIT_REASONS, humanize, REVEAL_REASONS } from "./logic";
import { idempotent, Loaded, NoticeBar, PageHeader, useAction } from "./page";

type Case = Schemas["CaseView"];

export const loadCase = (id: string) =>
  unwrap(
    staffApi.GET("/api/v1/staff/applications/{application_id}", {
      params: { path: { application_id: id } },
    }),
  );

const params = (id: string) => ({ header: idempotent(), path: { application_id: id } });

export function CasePage({ id }: { id: string }) {
  const resource = useResource(() => loadCase(id), 30_000);
  return (
    <Loaded resource={resource}>
      {(view) => <CaseReview view={view} set={resource.setData} reload={resource.reload} />}
    </Loaded>
  );
}

function CaseReview({
  view,
  set,
  reload,
}: {
  view: Case;
  set: (next: Case) => void;
  reload: () => Promise<void>;
}) {
  const { busy, notice, run } = useAction();
  const [dialog, setDialog] = useState<"APPROVE" | "REJECT" | "REVEAL">();
  const mine = view.claimed_by_me;
  const review = view.state === "CREDIT_REVIEW";
  const decision = view.decisions.at(-1);
  const cannotApprove =
    decision?.outcome === "DECLINE"
      ? "A declined result can only be rejected."
      : !decision?.terms
        ? "There are no calculated terms, so this case can't be approved."
        : undefined;

  // A refused action usually means this page is out of date, for example in a second tab.
  const act = async (name: "claim" | "release" | "checks/retry", done: string) => {
    const ok = await run(
      name,
      async () => {
        set(
          await unwrap(
            staffApi.POST(`/api/v1/staff/applications/{application_id}/${name}`, {
              params: params(view.id),
            }),
          ),
        );
      },
      done,
    );
    if (!ok) await reload();
  };

  return (
    <>
      <PageHeader
        title={`Case ${view.public_ref}`}
        subtitle={`${humanize(view.state)} · language ${view.language}`}
        actions={
          <>
            {mine ? (
              <>
                <Button
                  variant="outline"
                  loading={busy === "release"}
                  onClick={() => void act("release", "Case released.")}
                >
                  Release
                </Button>
                <Button variant="outline" onClick={() => setDialog("REVEAL")}>
                  Reveal a value
                </Button>
                {review && (
                  <>
                    <Button
                      variant="outline"
                      loading={busy === "checks/retry"}
                      onClick={() => void act("checks/retry", "Checks ran again.")}
                    >
                      Retry checks
                    </Button>
                    <Button variant="outline" onClick={() => setDialog("REJECT")}>
                      Reject
                    </Button>
                    <Button disabled={!!cannotApprove} onClick={() => setDialog("APPROVE")}>
                      Approve
                    </Button>
                  </>
                )}
              </>
            ) : (
              <Button
                loading={busy === "claim"}
                disabled={view.claimed_by !== null}
                onClick={() => void act("claim", "You now hold this case.")}
              >
                Claim case
              </Button>
            )}
            {(view.state === "KYC_QUEUED" || view.state === "KYC_IN_CALL") && (
              <Link
                href={`/staff/cases/${view.id}/kyc`}
                className={buttonClass({ variant: mine ? "primary" : "outline" })}
              >
                Open KYC call
              </Link>
            )}
          </>
        }
      />
      <div className="flex flex-wrap gap-2">
        {view.flags.map((flag) => (
          <Badge key={flag} tone="warning">
            {humanize(flag)}
          </Badge>
        ))}
        {/* Keyed badges and one-string text survive browser translation, which swaps text nodes. */}
        <Badge key={view.claimed_by}>
          {mine ? "Claimed by you" : view.claimed_by ? `Claimed by ${view.claimed_by}` : "Not claimed"}
        </Badge>
      </div>
      {!mine && view.claimed_by && (
        <Alert tone="warning" title={`${view.claimed_by} is working on this case.`}>
          It becomes free after 15 minutes without activity.
        </Alert>
      )}
      {mine && review && cannotApprove && <Alert tone="warning" title={cannotApprove} />}
      <NoticeBar notice={notice} />
      <div className="grid gap-4 xl:grid-cols-2">
        <Decision view={view} />
        <Checks view={view} />
      </div>
      <FieldsAndTranscript view={view} />
      <div className="grid gap-4 xl:grid-cols-2">
        <People view={view} />
        <Documents view={view} />
      </div>
      <Reviews view={view} />
      <Locations view={view} />
      <Timeline view={view} />
      {(dialog === "APPROVE" || dialog === "REJECT") && (
        <ReviewDialog
          view={view}
          outcome={dialog}
          onClose={() => setDialog(undefined)}
          onDone={set}
          onRefused={reload}
        />
      )}
      {dialog === "REVEAL" && <RevealDialog view={view} onClose={() => setDialog(undefined)} />}
    </>
  );
}

function ReviewDialog({
  view,
  outcome,
  onClose,
  onDone,
  onRefused,
}: {
  view: Case;
  outcome: "APPROVE" | "REJECT";
  onClose: () => void;
  onDone: (next: Case) => void;
  onRefused: () => Promise<void>;
}) {
  const { busy, notice, run } = useAction();
  const [codes, setCodes] = useState<Schemas["CreditReason"][]>([]);
  const [notes, setNotes] = useState("");
  const [tried, setTried] = useState(false);
  const needsNotes = outcome === "REJECT" || view.decisions.at(-1)?.outcome !== "APPROVE";
  const noCodes = codes.length === 0;
  const noNotes = needsNotes && notes.trim() === "";
  const title = outcome === "APPROVE" ? "Approve within the calculated terms" : "Reject the application";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setTried(true);
    if (noCodes || noNotes) return;
    const ok = await run("review", async () => {
      onDone(
        await unwrap(
          staffApi.POST("/api/v1/staff/applications/{application_id}/credit-review", {
            params: params(view.id),
            body: { outcome, reason_codes: codes, notes: notes.trim() || null },
          }),
        ),
      );
    });
    if (ok) onClose();
    else await onRefused();
  };

  return (
    <Dialog open title={title} onClose={onClose}>
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-2 font-medium">Reasons (choose at least one)</legend>
          {Object.entries(CREDIT_REASONS).map(([code, label]) => (
            <Checkbox
              key={code}
              label={label}
              checked={codes.includes(code as Schemas["CreditReason"])}
              onChange={(e) =>
                setCodes((old) =>
                  e.target.checked
                    ? [...old, code as Schemas["CreditReason"]]
                    : old.filter((c) => c !== code),
                )
              }
            />
          ))}
        </fieldset>
        {tried && noCodes && <Alert tone="danger" title="Choose at least one reason." />}
        <TextArea
          label={needsNotes ? "Notes (required)" : "Notes"}
          value={notes}
          maxLength={2000}
          onChange={(e) => setNotes(e.target.value)}
          error={tried && noNotes ? "Add notes to explain this decision." : undefined}
        />
        <NoticeBar notice={notice} />
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant={outcome === "REJECT" ? "danger" : "primary"}
            loading={busy === "review"}
          >
            {outcome === "APPROVE" ? "Confirm approval" : "Confirm rejection"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function RevealDialog({ view, onClose }: { view: Case; onClose: () => void }) {
  const { busy, notice, run } = useAction();
  const [value, setValue] = useState<string>();

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run("reveal", async () => {
      const body = {
        person_role: form.get("person") as Schemas["PersonRole"],
        field: form.get("field") as Schemas["RevealRequest"]["field"],
        reason: form.get("reason") as Schemas["RevealReason"],
      };
      const result = await unwrap(
        staffApi.POST("/api/v1/staff/applications/{application_id}/reveal", {
          params: params(view.id),
          body,
        }),
      );
      setValue(`${humanize(body.field)}: ${result.value}`);
    });
  };

  return (
    <Dialog open title="Reveal a masked value" onClose={onClose}>
      <p className="text-text-muted">This is recorded in the audit history with your reason.</p>
      <form onSubmit={submit} onChange={() => setValue(undefined)} className="flex flex-col gap-4">
        <SelectField label="Person" name="person">
          {view.people.map((p) => (
            <option key={p.role} value={p.role}>
              {humanize(p.role)}
            </option>
          ))}
        </SelectField>
        <SelectField label="Value" name="field">
          <option value="PHONE">Phone</option>
          <option value="EMAIL">Email</option>
          <option value="PAN">PAN</option>
        </SelectField>
        <SelectField label="Reason" name="reason">
          {Object.entries(REVEAL_REASONS).map(([code, label]) => (
            <option key={code} value={code}>
              {label}
            </option>
          ))}
        </SelectField>
        <NoticeBar notice={notice} />
        {value && <Alert tone="success" title={value} />}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>
            Close
          </Button>
          <Button type="submit" loading={busy === "reveal"}>
            Reveal
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
