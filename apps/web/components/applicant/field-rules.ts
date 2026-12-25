import type { Schemas } from "@/lib/api/client";
import { latinDigits, parseRupees, rupeeText } from "./money";

export type Field = Schemas["FieldView"];
export type Value = string | number;

export const isMoney = (field: Field) => field.key.endsWith("_paise");

/** What the applicant typed, as the API wants it. Null if it can't be one. */
export function toValue(field: Field, text: string): Value | null {
  const clean = text.trim().replace(/\s+/g, " ");
  if (isMoney(field)) return parseRupees(clean);
  if (field.type !== "integer") return clean || null;
  const digits = latinDigits(clean);
  return /^\d{1,4}$/.test(digits) ? Number(digits) : null;
}

export function toText(field: Field): string {
  if (field.value === null) return "";
  return isMoney(field) ? rupeeText(Number(field.value)) : String(field.value);
}

/** Today in India, moved back by some years. ISO dates compare correctly as text. */
export function yearsAgo(years: number, now = new Date()): string {
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(now);
  return `${Number(today.slice(0, 4)) - years}${today.slice(4)}`;
}

/** The same rules as app/products on the server, which has the last word. */
export function isValid(field: Field, value: Value | null, now = new Date()): boolean {
  if (value === null) return false;
  if (field.type === "enum") return (field.options ?? []).includes(String(value));
  if (field.type === "date")
    return /^\d{4}-\d{2}-\d{2}$/.test(String(value)) && value <= yearsAgo(18, now) && value > yearsAgo(121, now);
  const size = field.type === "integer" ? Number(value) : [...String(value)].length;
  return size >= (field.min ?? -Infinity) && size <= (field.max ?? Infinity);
}

type Rule = "moneyRange" | "moneyPositive" | "moneyZero" | "months" | "text" | "adult" | "choose";

/** Which text explains the rule. It is both the help and the error. */
export function ruleOf(field: Field): { rule: Rule; min?: number; max?: number } {
  const [min, max] = [field.min ?? 0, field.max ?? 0];
  if (field.type === "enum") return { rule: "choose" };
  if (field.type === "date") return { rule: "adult" };
  if (field.type === "string") return { rule: "text", min, max };
  if (!isMoney(field)) return { rule: "months", min, max };
  if (max) return { rule: "moneyRange", min, max };
  return { rule: min ? "moneyPositive" : "moneyZero" };
}
