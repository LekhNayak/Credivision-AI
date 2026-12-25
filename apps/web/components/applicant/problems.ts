import { ApiError } from "@/lib/api/client";

/** Every error code these screens can meet. Each has text under `errors` in messages/*.json. */
export const PROBLEMS = [
  "OFFLINE",
  "UNAUTHENTICATED",
  "FORBIDDEN",
  "CSRF_FAILED",
  "NOT_FOUND",
  "RATE_LIMITED",
  "VALIDATION_ERROR",
  "INVALID_TRANSITION",
  "VERSION_CONFLICT",
  "PROVIDER_UNAVAILABLE",
  "CONSENT_REQUIRED",
  "CONSENT_TEXT_CHANGED",
  "TURN_IN_PROGRESS",
  "INTERVIEW_ENDED",
  "FILE_TOO_LARGE",
  "CONTACT_REQUIRED",
  "DOCUMENTS_REQUIRED",
  "OFFER_NOT_ACKNOWLEDGED",
  "OFFER_EXPIRED",
  "COOLING_OFF_ENDED",
  "ALREADY_PROCESSED",
  "IDEMPOTENCY_KEY_REUSED",
  "NOT_IMPLEMENTED",
  "INTERNAL_ERROR",
] as const;
export type Problem = (typeof PROBLEMS)[number] | "UNKNOWN";

/** The link pages have their own screens, under `link`. */
export const LINK_PROBLEMS = ["LINK_EXPIRED", "LINK_USED", "NOT_FOUND", "RATE_LIMITED"] as const;

/** DocumentView.reject_code. Text is under `reject`. */
export const REJECT_CODES = [
  "UNSUPPORTED_TYPE",
  "UNREADABLE",
  "TOO_MANY_PAGES",
  "PASSWORD_PROTECTED",
  "ACTIVE_CONTENT",
  "BLURRED",
  "POOR_LIGHT",
  "NO_FACE",
  "MULTIPLE_FACES",
] as const;
export type RejectCode = (typeof REJECT_CODES)[number];

export function oneOf<T extends string>(list: readonly T[], value: unknown): T | undefined {
  return list.find((item) => item === value);
}

export function asApiError(error: unknown): ApiError {
  return error instanceof ApiError ? error : new ApiError("INTERNAL_ERROR", String(error), 500);
}

export function problemOf(error: unknown): Problem {
  return (error instanceof ApiError && oneOf(PROBLEMS, error.code)) || "UNKNOWN";
}
