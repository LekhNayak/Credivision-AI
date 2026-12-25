import { describe, expect, it } from "vitest";
import { isValid, toValue, toText, ruleOf } from "@/components/applicant/field-rules";
import { limitFrames } from "@/components/applicant/media";
import { parseRupees, rupeeText } from "@/components/applicant/money";
import { LINK_PROBLEMS, PROBLEMS, problemOf, REJECT_CODES } from "@/components/applicant/problems";
import { isAllowed, PATHS, stageOf, STAGES, waitMs } from "@/components/applicant/steps";
import { ApiError, type Schemas } from "@/lib/api/client";
import en from "@/messages/en.json";
import hi from "@/messages/hi.json";
import mr from "@/messages/mr.json";

describe("D-12: rupees typed by people become exact integer paise", () => {
  it.each([
    ["350000", 35000000],
    ["3,50,000", 35000000],
    ["₹ 3,50,000.50", 35000050],
    ["0.1", 10],
    ["1.15", 115], // 1.15 * 100 is 114.99999999999999 in floating point
    ["4.35", 435],
    ["0", 0],
    ["३,५०,०००", 35000000],
    ["20,00,00,000", 20000000000],
  ])("%s is %s paise", (text, paise) => expect(parseRupees(text)).toBe(paise));

  it.each(["", " ", "abc", "-5", "1.234", "1e5", "3 lakh", "."])("%j is not an amount", (text) =>
    expect(parseRupees(text)).toBeNull(),
  );

  it.each([
    [35000000, "350000"],
    [35000050, "350000.50"],
    [5, "0.05"],
    [0, "0"],
  ])("%s paise shows as %s in the form", (paise, text) => {
    expect(rupeeText(paise)).toBe(text);
    expect(parseRupees(text)).toBe(paise);
  });
});

describe("section 7.1: field rules in the form match the API", () => {
  const field = (over: Partial<Schemas["FieldView"]>): Schemas["FieldView"] => ({
    key: "applicant_name",
    type: "string",
    critical: true,
    status: "MISSING",
    value: null,
    source: null,
    source_turn_id: null,
    evidence_quote: null,
    confidence: null,
    version: 0,
    min: null,
    max: null,
    options: null,
    ...over,
  });
  const amount = field({ key: "requested_amount_paise", type: "integer", min: 10000000, max: 200000000 });
  const months = field({ key: "tenure_months", type: "integer", min: 12, max: 120 });
  const name = field({ min: 2, max: 100 });
  const dob = field({ key: "applicant_dob", type: "date" });
  const relation = field({ key: "coapplicant_relation", type: "enum", options: ["PARENT", "OTHER"] });

  it("converts what was typed", () => {
    expect(toValue(amount, "5,00,000")).toBe(50000000);
    expect(toValue(months, " 60 ")).toBe(60);
    expect(toValue(months, "६०")).toBe(60);
    expect(toValue(months, "6.5")).toBeNull();
    expect(toValue(name, "  Asha   Rao ")).toBe("Asha Rao");
    expect(toValue(name, "  ")).toBeNull();
    expect(toText({ ...amount, value: 50000050 })).toBe("500000.50");
    expect(toText({ ...months, value: 60 })).toBe("60");
  });

  it("checks the range, length, age and options", () => {
    expect(isValid(amount, 9999999)).toBe(false);
    expect(isValid(amount, 10000000)).toBe(true);
    expect(isValid(amount, 200000001)).toBe(false);
    expect(isValid(name, "A")).toBe(false);
    expect(isValid(name, "आशा")).toBe(true);
    expect(isValid(relation, "FRIEND")).toBe(false);
    expect(isValid(relation, "PARENT")).toBe(true);
    expect(isValid(months, null)).toBe(false);
  });

  it("counts 18 years like the API, by India's date", () => {
    const day = new Date("2026-12-25T19:00:00Z"); // already 26 December in India
    expect(isValid(dob, "2008-12-26", day)).toBe(true);
    expect(isValid(dob, "2008-12-27", day)).toBe(false);
    expect(isValid(dob, "1900-01-01", day)).toBe(false);
  });

  it("names the rule to show", () => {
    expect(ruleOf(amount)).toEqual({ rule: "moneyRange", min: 10000000, max: 200000000 });
    expect(ruleOf(field({ key: "course_cost_paise", type: "integer", min: 1 })).rule).toBe("moneyPositive");
    expect(ruleOf(field({ key: "coapplicant_income_monthly_paise", type: "integer", min: 0 })).rule).toBe("moneyZero");
    expect(ruleOf(months)).toEqual({ rule: "months", min: 12, max: 120 });
    expect(ruleOf(dob).rule).toBe("adult");
    expect(ruleOf(relation).rule).toBe("choose");
    expect(ruleOf(name)).toEqual({ rule: "text", min: 2, max: 100 });
  });
});

describe("ENT-04: a wrong or old address leads to the current step", () => {
  const steps = Object.keys(PATHS) as Schemas["NextStep"][];

  it("every step has a page that shows it", () => {
    for (const step of steps) expect(isAllowed(PATHS[step], step), step).toBe(true);
  });
  it("status and consent are open at every step (CON-05)", () => {
    for (const step of steps) {
      expect(isAllowed("/apply/status", step)).toBe(true);
      expect(isAllowed("/apply/consent", step)).toBe(true);
    }
  });
  it("other pages are not", () => {
    expect(isAllowed("/apply/offer", "INTERVIEW")).toBe(false);
    expect(isAllowed("/apply/confirm", "DOCUMENTS")).toBe(false);
    expect(isAllowed("/apply/interview", "DOCUMENTS")).toBe(false);
    expect(isAllowed("/apply/kyc", "WAIT_AUDIT")).toBe(false);
  });
  it("answers can be corrected by talking (section 3.1)", () => {
    expect(isAllowed("/apply/interview", "CONFIRM")).toBe(true);
  });
  it("waiting states poll and working states don't", () => {
    expect(waitMs("WAIT_CHECKS")).toBeGreaterThan(0);
    expect(waitMs("KYC")).toBeGreaterThan(0);
    expect(waitMs("CONFIRM")).toBeUndefined();
    expect(waitMs("CLOSED")).toBeUndefined();
  });
  it("each open step belongs to a stage", () => {
    for (const step of steps.filter((s) => s !== "CLOSED"))
      expect(STAGES[stageOf(step)], step).toBeDefined();
    expect(stageOf("CLOSED")).toBe(-1);
  });
});

describe("section 8.2: extra selfie frames", () => {
  const frames = (...sizes: number[]) => sizes.map((size) => ({ size }));
  it("sends 8 at most", () => expect(limitFrames(frames(...Array(12).fill(1000)))).toHaveLength(8));
  it("stays within about 5 MB", () => {
    const mb = 1024 * 1024;
    expect(limitFrames(frames(2 * mb, 2 * mb, 2 * mb, mb))).toEqual(frames(2 * mb, 2 * mb));
  });
});

describe("UX-02, UX-04: every handled code has text in all three languages", () => {
  it.each([
    ["en", en],
    ["hi", hi],
    ["mr", mr],
  ])("%s", (_locale, messages) => {
    const errors = messages.errors as Record<string, string>;
    const rejects = messages.reject as Record<string, string>;
    const links = messages.link as Record<string, unknown>;
    for (const code of [...PROBLEMS, "UNKNOWN"]) expect(errors[code], code).toBeTruthy();
    for (const code of REJECT_CODES) expect(rejects[code], code).toBeTruthy();
    for (const code of LINK_PROBLEMS) expect(links[code], code).toBeTruthy();
  });

  it("DOC-04: covers every reject code of the API", () => {
    expect([...REJECT_CODES].sort()).toEqual(
      [
        "ACTIVE_CONTENT BLURRED MULTIPLE_FACES NO_FACE PASSWORD_PROTECTED POOR_LIGHT",
        "TOO_MANY_PAGES UNREADABLE UNSUPPORTED_TYPE",
      ]
        .join(" ")
        .split(" "),
    );
  });

  it("turns anything unexpected into UNKNOWN", () => {
    expect(problemOf(new ApiError("RATE_LIMITED", "m", 429))).toBe("RATE_LIMITED");
    expect(problemOf(new ApiError("SOMETHING_NEW", "m", 500))).toBe("UNKNOWN");
    expect(problemOf(new TypeError("boom"))).toBe("UNKNOWN");
  });
});
