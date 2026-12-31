"use client";

import Link from "next/link";
import { useState } from "react";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/states";
import { Badge } from "@/components/ui/status";
import { type Schemas, staffApi, unwrap } from "@/lib/api/client";
import { cx } from "@/lib/cx";
import { useResource } from "@/lib/use-resource";
import { humanize, waiting } from "./logic";
import { Loaded, PageHeader } from "./page";

type Kind = Schemas["QueueType"];
const OFFICER_QUEUES: [Kind, string][] = [
  ["CREDIT_REVIEW", "Credit review"],
  ["KYC", "KYC"],
  ["KYC_RETURNED", "Returned KYC"],
  ["HUMAN_REQUEST", "Human requests"],
];
const POLL_MS = 10_000;

const load = (type: Kind) =>
  unwrap(staffApi.GET("/api/v1/staff/queues/{type}", { params: { path: { type } } }));

export function OfficerQueues() {
  // Kept for the tab, so Back from a case returns to the same queue. This never renders on the server.
  const [kind, setKind] = useState<Kind>(
    () => (sessionStorage.getItem("queue") as Kind | null) ?? "CREDIT_REVIEW",
  );
  const queues = useResource(
    () => Promise.all(OFFICER_QUEUES.map(([type]) => load(type))),
    POLL_MS,
  );
  return (
    <>
      <PageHeader title="Queues" subtitle="The longest wait is first." />
      <Loaded resource={queues}>
        {(data) => (
          <>
            <div role="group" aria-label="Queue" className="flex flex-wrap gap-1">
              {OFFICER_QUEUES.map(([type, label], i) => (
                <button
                  key={type}
                  type="button"
                  aria-pressed={kind === type}
                  onClick={() => {
                    setKind(type);
                    sessionStorage.setItem("queue", type);
                  }}
                  className={cx(
                    "rounded-md border px-4 py-2 text-sm font-medium transition-colors",
                    kind === type
                      ? "border-primary bg-primary text-on-primary"
                      : "border-border bg-bg hover:bg-surface",
                  )}
                >
                  {`${label} (${data[i]?.items.length ?? 0})`}
                </button>
              ))}
            </div>
            <CaseTable
              items={data.find((queue) => queue.type === kind)?.items ?? []}
              href={(id) => `/staff/cases/${id}`}
            />
          </>
        )}
      </Loaded>
    </>
  );
}

export function AuditQueue() {
  const queue = useResource(() => load("AUDIT"), POLL_MS);
  return (
    <>
      <PageHeader title="Audit" subtitle="Passed KYC calls waiting for review. Oldest first." />
      <Loaded resource={queue}>
        {(data) => <CaseTable items={data.items} href={(id) => `/staff/audit/${id}`} />}
      </Loaded>
    </>
  );
}

function CaseTable({
  items,
  href,
}: {
  items: Schemas["QueueItem"][];
  href: (id: string) => string;
}) {
  if (items.length === 0) {
    return (
      <Card>
        <EmptyState title="Nothing is waiting" hint="New cases appear here on their own." />
      </Card>
    );
  }
  return (
    <Card className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">Cases in this queue</caption>
        <thead className="text-xs text-text-subtle">
          <tr>
            {["Case", "Applicant", "Waiting", "State", "Flags", "Claimed by"].map((head) => (
              <th key={head} scope="col" className="px-2 pb-2 font-medium">
                {head}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id} className="border-t transition-colors hover:bg-surface">
              <th scope="row" className="px-2 py-3 font-medium">
                <Link href={href(item.id)} className="underline underline-offset-4">
                  {item.public_ref}
                </Link>
              </th>
              <td className="px-2 py-3">{item.applicant_name ?? "Not given yet"}</td>
              <td className="px-2 py-3 whitespace-nowrap">{waiting(item.waiting_since)}</td>
              <td className="px-2 py-3">{humanize(item.state)}</td>
              <td className="px-2 py-3">
                <span className="flex flex-wrap gap-1">
                  {item.flags.map((flag) => (
                    <Badge key={flag} tone="warning">
                      {humanize(flag)}
                    </Badge>
                  ))}
                </span>
              </td>
              <td className="px-2 py-3">
                {item.claimed_by_me ? "You" : (item.claimed_by ?? "Nobody")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
