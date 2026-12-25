import type { ReactNode } from "react";
import { ApplicationFrame } from "@/components/applicant/application";

export default function Layout({ children }: { children: ReactNode }) {
  return <ApplicationFrame role="COAPPLICANT">{children}</ApplicationFrame>;
}
