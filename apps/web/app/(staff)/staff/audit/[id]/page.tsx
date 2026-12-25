"use client";

import { use } from "react";
import { AuditReviewPage } from "@/components/staff/audit";
import { StaffPage } from "@/components/staff/page";

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <StaffPage
      role="AUDITOR"
      breadcrumb={[{ label: "Audit", href: "/staff/audit" }, { label: "Review" }]}
    >
      <AuditReviewPage id={id} />
    </StaffPage>
  );
}
