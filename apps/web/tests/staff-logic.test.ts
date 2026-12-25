import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api/client";
import {
  chainStatus,
  CHECKLIST,
  errorText,
  homeFor,
  humanize,
  navFor,
  passBlockers,
  waiting,
} from "@/components/staff/logic";

describe("staff logic", () => {
  it("SEC-01: each role has its own home and navigation", () => {
    expect(homeFor("OFFICER")).toBe("/staff/queue");
    expect(homeFor("AUDITOR")).toBe("/staff/audit");
    expect(homeFor("ADMIN")).toBe("/staff/admin");
    expect(navFor("OFFICER").map((i) => i.href)).toEqual(["/staff/queue"]);
    expect(navFor("AUDITOR").map((i) => i.href)).toEqual(["/staff/audit"]);
    expect(navFor("ADMIN").map((i) => i.href)).toEqual(["/staff/admin"]);
  });

  it("OFF-01: shows how long a case has waited", () => {
    const now = Date.parse("2026-12-26T12:00:00Z");
    expect(waiting("2026-12-26T11:59:40Z", now)).toBe("Just now");
    expect(waiting("2026-12-26T11:15:00Z", now)).toBe("45 min");
    expect(waiting("2026-12-26T09:30:00Z", now)).toBe("2 h 30 min");
    expect(waiting("2026-12-23T12:00:00Z", now)).toBe("3 days");
  });

  it("KYC-09: names everything still needed to pass", () => {
    const none = { customer_photo: null, pan_image: null, applicant_joined: false };
    expect(passBlockers({}, none)).toEqual([
      "10 checklist items",
      "customer photo",
      "PAN image",
      "applicant to join",
    ]);
    const all = Object.fromEntries(Object.keys(CHECKLIST).map((k) => [k, true]));
    const done = { customer_photo: {}, pan_image: {}, applicant_joined: true };
    expect(passBlockers(all, done)).toEqual([]);
  });

  it("LED-05: every chain status has words, and TAMPERED names the first bad event", () => {
    expect(chainStatus("VERIFIED", null).tone).toBe("success");
    expect(chainStatus("PENDING", null).tone).toBe("warning");
    expect(chainStatus("UNAVAILABLE", null).tone).toBe("warning");
    expect(chainStatus("TAMPERED", 4)).toMatchObject({ tone: "danger" });
    expect(chainStatus("TAMPERED", 4).text).toContain("event 4");
  });

  it("UX-02: turns codes into readable errors", () => {
    expect(errorText(new ApiError("OFFLINE", "x", 0))).toContain("offline");
    expect(errorText(new ApiError("CASE_CLAIMED", "Another officer has this case.", 409))).toBe(
      "Another officer has this case.",
    );
    expect(
      errorText(new ApiError("VALIDATION_ERROR", "Complete it.", 422, { missing: ["NO_PROMPTING"] })),
    ).toContain("No prompting");
    expect(humanize("KYC_IN_CALL")).toBe("KYC in call");
  });
});
