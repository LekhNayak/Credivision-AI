"use client";

import { StaffPage } from "@/components/staff/page";
import { AuditQueue } from "@/components/staff/queue";

export default function Page() {
  return (
    <StaffPage role="AUDITOR" breadcrumb={[{ label: "Audit" }]}>
      <AuditQueue />
    </StaffPage>
  );
}
