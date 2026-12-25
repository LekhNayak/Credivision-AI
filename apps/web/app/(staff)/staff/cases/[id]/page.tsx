"use client";

import { use } from "react";
import { CasePage } from "@/components/staff/case";
import { StaffPage } from "@/components/staff/page";

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <StaffPage
      role="OFFICER"
      breadcrumb={[{ label: "Queues", href: "/staff/queue" }, { label: "Case" }]}
    >
      <CasePage id={id} />
    </StaffPage>
  );
}
