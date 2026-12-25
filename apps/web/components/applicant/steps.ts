import type { Schemas } from "@/lib/api/client";

export type NextStep = Schemas["NextStep"];

/** Where each step happens. The API's own `next_path` uses the same addresses. */
export const PATHS: Record<NextStep, string> = {
  CONSENT: "/apply/consent",
  INTERVIEW: "/apply/interview",
  CONFIRM: "/apply/confirm",
  DOCUMENTS: "/apply/documents",
  INVITE_COAPPLICANT: "/apply/status",
  COAPPLICANT_TASKS: "/apply/status",
  WAIT_COAPPLICANT: "/apply/status",
  WAIT_CHECKS: "/apply/status",
  WAIT_REVIEW: "/apply/status",
  KYC: "/apply/kyc",
  WAIT_AUDIT: "/apply/status",
  OFFER: "/apply/offer",
  LOAN: "/apply/offer",
  CLOSED: "/apply/status",
};
const ALWAYS = ["/apply/status", "/apply/consent"];

export function isAllowed(path: string, step: NextStep): boolean {
  // Correcting an answer by talking starts from the interview page.
  const talkAgain = step === "CONFIRM" && path === PATHS.INTERVIEW;
  return ALWAYS.includes(path) || path === PATHS[step] || talkAgain;
}

/** The steps an applicant sees on the status page, in order. */
export const STAGES = [
  "consent",
  "interview",
  "confirm",
  "documents",
  "coapplicant",
  "checks",
  "kyc",
  "audit",
  "offer",
] as const;
const STAGE: Record<NextStep, (typeof STAGES)[number] | null> = {
  CONSENT: "consent",
  INTERVIEW: "interview",
  CONFIRM: "confirm",
  DOCUMENTS: "documents",
  INVITE_COAPPLICANT: "coapplicant",
  COAPPLICANT_TASKS: "coapplicant",
  WAIT_COAPPLICANT: "coapplicant",
  WAIT_CHECKS: "checks",
  WAIT_REVIEW: "checks",
  KYC: "kyc",
  WAIT_AUDIT: "audit",
  OFFER: "offer",
  LOAN: "offer",
  CLOSED: null,
};

/** The index in STAGES, or -1 when the application is closed. */
export function stageOf(step: NextStep): number {
  const stage = STAGE[step];
  return stage ? STAGES.indexOf(stage) : -1;
}

/** How often to look again while someone else has to act. */
export function waitMs(step: NextStep): number | undefined {
  if (step === "KYC") return 3000;
  return step.startsWith("WAIT_") ? 5000 : undefined;
}
