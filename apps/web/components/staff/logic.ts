/** Words and rules for the staff screens. English only. */
import { ApiError, type Schemas } from "@/lib/api/client";
import type { Tone } from "@/components/ui/status";

export type Role = Schemas["StaffRole"];

const HOME: Record<Role, string> = {
  OFFICER: "/staff/queue",
  AUDITOR: "/staff/audit",
  ADMIN: "/staff/admin",
};
const NAV_LABEL: Record<Role, string> = {
  OFFICER: "Queues",
  AUDITOR: "Audit",
  ADMIN: "Admin",
};

export const homeFor = (role: Role): string => HOME[role];
export const navFor = (role: Role) => [{ href: HOME[role], label: NAV_LABEL[role] }];

const WORDS: Record<string, string> = {
  COAPPLICANT: "co-applicant",
  DOB: "DOB",
  EMI: "EMI",
  KYC: "KYC",
  LAST4: "last 4",
  OK: "OK",
  PAN: "PAN",
};

/** A code such as KYC_IN_CALL as words: "KYC in call". */
export function humanize(code: string): string {
  const words = code.split("_").map((w) => WORDS[w.toUpperCase()] ?? w.toLowerCase());
  const text = words.join(" ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function waiting(since: string, now = Date.now()): string {
  const minutes = Math.floor((now - Date.parse(since)) / 60_000);
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 48 * 60) return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  return `${Math.floor(minutes / (24 * 60))} days`;
}

export const CHECKLIST: Record<Schemas["ChecklistItem"], string> = {
  FACE_VISIBLE: "Face is clearly visible",
  LIVE_INTERACTION: "Live interaction, not a recording",
  FACE_MATCHES_PAN: "Face matches the PAN photo",
  NAME_MATCHES: "Name matches",
  DOB_MATCHES: "Date of birth matches",
  PAN_CHECK_COMPLETE: "PAN check is complete",
  LOCATION_ACCEPTABLE: "Location is acceptable",
  FINANCIAL_PROFILE_CONFIRMED: "Financial profile confirmed",
  NO_PROMPTING: "No one is prompting the applicant",
  RECORDING_CLEAR: "Recording is clear",
};

export const CREDIT_REASONS: Record<Schemas["CreditReason"], string> = {
  INCOME_ACCEPTED: "Income accepted",
  DOCUMENTS_ACCEPTED: "Documents accepted",
  IDENTITY_ACCEPTED: "Identity accepted",
  CREDIT_PROFILE_ACCEPTED: "Credit profile accepted",
  AFFORDABILITY: "Affordability",
  UNRESOLVED_MISMATCH: "Unresolved mismatch",
  DOCUMENTS_NOT_ACCEPTED: "Documents not accepted",
  POLICY_DECLINE: "Policy decline",
  OTHER: "Other",
};

export const KYC_FAIL_REASONS: Partial<Record<Schemas["KycReason"], string>> = {
  PROMPTING_OBSERVED: "Prompting observed",
  IDENTITY_MISMATCH: "Identity mismatch",
  SUSPECTED_SPOOF: "Suspected spoof",
  LOCATION_NOT_ACCEPTABLE: "Location not acceptable",
  APPLICANT_REFUSED: "Applicant refused",
  OTHER: "Other",
};

export const AUDIT_RETURN_REASONS: Partial<Record<Schemas["AuditReason"], string>> = {
  RECORDING_UNCLEAR: "Recording unclear",
  CHECKLIST_INCOMPLETE: "Checklist incomplete",
  IDENTITY_DOUBT: "Identity doubt",
  LOCATION_DOUBT: "Location doubt",
  OTHER: "Other",
};

export const REVEAL_REASONS: Record<Schemas["RevealReason"], string> = {
  CONTACT_APPLICANT: "Contact the applicant",
  VERIFY_IDENTITY: "Verify identity",
  RESOLVE_MISMATCH: "Resolve a mismatch",
  APPLICANT_REQUEST: "The applicant asked",
};

export function passBlockers(
  checklist: Partial<Record<string, boolean>>,
  session: { customer_photo: unknown; pan_image: unknown; applicant_joined: boolean },
): string[] {
  const open = Object.keys(CHECKLIST).filter((item) => !checklist[item]).length;
  return [
    open > 0 && `${open} checklist ${open === 1 ? "item" : "items"}`,
    !session.customer_photo && "customer photo",
    !session.pan_image && "PAN image",
    !session.applicant_joined && "applicant to join",
  ].filter((part): part is string => Boolean(part));
}

export function chainStatus(
  status: Schemas["ChainStatus"],
  firstBad: number | null,
): { tone: Tone; label: string; text: string } {
  switch (status) {
    case "VERIFIED":
      return { tone: "success", label: "Verified", text: "The history matches the ledger." };
    case "PENDING":
      return {
        tone: "warning",
        label: "Pending",
        text: "Some events are still waiting to reach the ledger.",
      };
    case "UNAVAILABLE":
      return {
        tone: "warning",
        label: "Unavailable",
        text: "The ledger can't be reached, so the history is not verified.",
      };
    case "TAMPERED":
      return {
        tone: "danger",
        label: "Tampered",
        text: `The history does not match. The first bad record is event ${firstBad}.`,
      };
  }
}

/** What a person should read for a failed request. */
export function errorText(error: ApiError): string {
  if (error.code === "OFFLINE") return "You are offline. Check the connection and try again.";
  const list = error.details.missing ?? error.details.purposes;
  const extra = Array.isArray(list) ? list.map((item) => humanize(String(item))).join(", ") : "";
  const rejected = error.details.reject_code;
  return [error.message, extra, typeof rejected === "string" && humanize(rejected)]
    .filter(Boolean)
    .join(" ");
}
