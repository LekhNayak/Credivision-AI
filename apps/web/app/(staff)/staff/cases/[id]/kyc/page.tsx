"use client";

import { use } from "react";
import { KycPage } from "@/components/staff/kyc";
import { StaffPage } from "@/components/staff/page";

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <StaffPage
      role="OFFICER"
      breadcrumb={[
        { label: "Queues", href: "/staff/queue" },
        { label: "Case", href: `/staff/cases/${id}` },
        { label: "KYC call" },
      ]}
    >
      <KycPage id={id} />
    </StaffPage>
  );
}
