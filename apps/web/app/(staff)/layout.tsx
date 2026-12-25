import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = { title: "Staff | Credivision AI (demo)" };

/** Staff screens are English only, whatever language an applicant picked in this browser. */
export default function StaffLayout({ children }: { children: ReactNode }) {
  return <div lang="en">{children}</div>;
}
