import { describe, expect, it } from "vitest";
import en from "@/messages/en.json";
import hi from "@/messages/hi.json";
import mr from "@/messages/mr.json";

type Tree = { [key: string]: string | Tree };

function flatten(tree: Tree, prefix = ""): Map<string, string> {
  return new Map(
    Object.entries(tree).flatMap(([key, value]) =>
      typeof value === "string"
        ? [[prefix + key, value] as const]
        : [...flatten(value, `${prefix}${key}.`)],
    ),
  );
}
const placeholders = (text: string) => [...text.matchAll(/\{(\w+)/g)].map((m) => m[1]).sort();
const base = flatten(en);

describe.each([
  ["hi", hi],
  ["mr", mr],
])("UX-04: %s matches English", (_name, tree) => {
  const other = flatten(tree as Tree);
  it("has the same keys", () => {
    expect([...other.keys()].sort()).toEqual([...base.keys()].sort());
  });
  it("has no empty text and keeps the placeholders", () => {
    for (const [key, text] of other) {
      expect(text.trim(), key).not.toBe("");
      expect(placeholders(text), key).toEqual(placeholders(base.get(key) ?? ""));
    }
  });
  it("is written in Devanagari", () => {
    for (const [key, text] of other) expect(text, key).toMatch(/[\u0900-\u097F]/);
  });
});
