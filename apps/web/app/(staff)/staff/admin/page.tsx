"use client";

import { Admin } from "@/components/staff/admin";
import { StaffPage } from "@/components/staff/page";

export default function Page() {
  return (
    <StaffPage role="ADMIN" breadcrumb={[{ label: "Admin" }]}>
      <Admin />
    </StaffPage>
  );
}
