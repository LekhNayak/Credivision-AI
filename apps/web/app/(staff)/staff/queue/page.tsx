"use client";

import { StaffPage } from "@/components/staff/page";
import { OfficerQueues } from "@/components/staff/queue";

export default function Page() {
  return (
    <StaffPage role="OFFICER" breadcrumb={[{ label: "Queues" }]}>
      <OfficerQueues />
    </StaffPage>
  );
}
