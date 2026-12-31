"use client";

import { Check, Copy } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { SelectField } from "@/components/ui/field";
import { EmptyState } from "@/components/ui/states";
import { Alert, Badge } from "@/components/ui/status";
import { type Schemas, staffApi, unwrap } from "@/lib/api/client";
import { dateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";
import { Pairs } from "./evidence";
import { humanize } from "./logic";
import { idempotent, Loaded, NoticeBar, PageHeader, useAction } from "./page";

const LANGUAGES: [Schemas["Language"], string][] = [
  ["en-IN", "English"],
  ["hi-IN", "Hindi"],
  ["mr-IN", "Marathi"],
];
type Shown = { title: string; link: Schemas["LinkIssued"] };

export function Admin() {
  const list = useResource(() => unwrap(staffApi.GET("/api/v1/staff/applications")));
  const metrics = useResource(() => unwrap(staffApi.GET("/api/v1/staff/metrics")), 15_000);
  const { busy, notice, run } = useAction();
  const [shown, setShown] = useState<Shown>();

  const create = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run("create", async () => {
      const made = await unwrap(
        staffApi.POST("/api/v1/staff/applications", {
          params: { header: idempotent() },
          body: {
            product_code: "EDUCATION",
            language: form.get("language") as Schemas["Language"],
            scenario_id: String(form.get("scenario")),
          },
        }),
      );
      setShown({ title: `Applicant link for ${made.public_ref}`, link: made.link });
      await list.reload();
    });
  };

  const replace = (item: Schemas["AdminApplication"], role: Schemas["PersonRole"]) =>
    run(`${item.id}${role}`, async () => {
      const link = await unwrap(
        staffApi.POST("/api/v1/staff/applications/{application_id}/links", {
          params: { header: idempotent(), path: { application_id: item.id } },
          body: { role },
        }),
      );
      setShown({ title: `New ${role.toLowerCase()} link for ${item.public_ref}`, link });
    });

  const retry = () =>
    run(
      "retry",
      async () => {
        await unwrap(
          staffApi.POST("/api/v1/staff/ledger/retry", { params: { header: idempotent() } }),
        );
        await metrics.reload();
      },
      "Failed ledger items were queued again.",
    );

  return (
    <>
      <PageHeader title="Admin" subtitle="Application links, health and the ledger queue." />
      <NoticeBar notice={notice} />
      {shown && <LinkOnce key={shown.link.url} {...shown} />}
      <Loaded resource={list}>
        {({ items, scenarios }) => (
          <>
            <Card aria-label="New application">
              <CardHeader title="New application" />
              <form
                onSubmit={create}
                className="grid gap-3 md:grid-cols-[auto_minmax(0,2fr)_minmax(0,1fr)_auto] md:items-end md:gap-4"
              >
                <p className="text-sm md:pb-2.5">Education loan</p>
                <SelectField label="Scenario (simulated checks)" name="scenario">
                  {scenarios.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.id}: {s.label}
                    </option>
                  ))}
                </SelectField>
                <SelectField label="Language" name="language">
                  {LANGUAGES.map(([code, name]) => (
                    <option key={code} value={code}>
                      {name}
                    </option>
                  ))}
                </SelectField>
                <Button type="submit" className="md:min-h-11" loading={busy === "create"}>
                  Create and get link
                </Button>
              </form>
            </Card>
            <Card aria-label="Applications" className="overflow-x-auto">
              <CardHeader title="Applications" />
              {items.length === 0 ? (
                <EmptyState title="No applications yet" />
              ) : (
                <table className="w-full text-left text-sm">
                  <caption className="sr-only">Applications, newest first</caption>
                  <thead className="text-xs text-text-subtle">
                    <tr>
                      {["Case", "State", "Scenario", "Created", "Replace link"].map((head) => (
                        <th key={head} scope="col" className="px-2 pb-2 font-medium">
                          {head}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((item) => (
                      <tr key={item.id} className="border-t transition-colors hover:bg-surface">
                        <th scope="row" className="px-2 py-2 font-medium">
                          {item.public_ref}
                        </th>
                        <td className="px-2 py-2">{humanize(item.state)}</td>
                        <td className="px-2 py-2">{item.scenario_id}</td>
                        <td className="px-2 py-2">{dateTime(item.created_at)}</td>
                        <td className="px-2 py-2">
                          <span className="flex flex-wrap gap-1">
                            {(["APPLICANT", "COAPPLICANT"] as const).map((role) => (
                              <Button
                                key={role}
                                variant="outline"
                                loading={busy === `${item.id}${role}`}
                                onClick={() => void replace(item, role)}
                              >
                                {humanize(role)}
                                <span className="sr-only"> link for {item.public_ref}</span>
                              </Button>
                            ))}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </>
        )}
      </Loaded>
      <Card aria-label="Health and metrics">
        <CardHeader
          title="Health and metrics"
          aside={
            <Button variant="outline" loading={busy === "retry"} onClick={() => void retry()}>
              Retry failed ledger items
            </Button>
          }
        />
        <Loaded resource={metrics}>{(data) => <Metrics data={data} />}</Loaded>
      </Card>
    </>
  );
}

const COPIED = "Link copied.";

/** ENT-01: the link can't be shown again. */
function LinkOnce({ title, link }: Shown) {
  const [copied, setCopied] = useState<string>();
  const copy = () =>
    navigator.clipboard.writeText(link.url).then(
      () => setCopied(COPIED),
      () => setCopied("Copy failed. Select the link and copy it by hand."),
    );
  return (
    <Alert
      tone="success"
      title={title}
      action={
        <Button variant="outline" onClick={() => void copy()}>
          {copied === COPIED ? (
            <Check aria-hidden className="size-4 animate-settle" />
          ) : (
            <Copy aria-hidden className="size-4" />
          )}
          Copy link
        </Button>
      }
    >
      <p className="font-mono text-xs break-all">{link.url}</p>
      <p>Shown only now. It expires on {dateTime(link.expires_at)}.</p>
      <p aria-live="polite">{copied}</p>
    </Alert>
  );
}

function Metrics({ data }: { data: Schemas["MetricsView"] }) {
  const groups: [string, Record<string, number>][] = [
    ["Applications by state", data.applications_by_state],
    ["Ledger queue", data.outbox_by_status],
    ["Interviews by mode", data.interviews_by_mode],
    ["Decisions by outcome", data.decisions_by_outcome],
  ];
  return (
    <div className="flex flex-col gap-4">
      <p className="flex flex-wrap gap-2">
        {Object.entries(data.health.checks).map(([name, ok]) => (
          <Badge key={`${name}${ok}`} tone={ok ? "success" : "danger"}>
            {`${humanize(name.toUpperCase())}: ${ok ? "working" : "down"}`}
          </Badge>
        ))}
      </p>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {groups.map(([title, counts]) => (
          <div key={title} className="rounded-md border border-border bg-surface p-3">
            <h3 className="mb-2 text-sm font-semibold">{title}</h3>
            {Object.keys(counts).length === 0 ? (
              <p className="text-sm text-text-muted">Nothing yet</p>
            ) : (
              <Pairs items={Object.entries(counts).map(([k, v]) => [humanize(k), v])} />
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
