import { globSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const FORBIDDEN: [string, RegExp][] = [
  ["raw hex colour", /#[0-9a-fA-F]{3,8}\b(?![\w-]*["'`]?\s*(?:id|href)=)/],
  ["raw colour function", /\b(?:rgba?|hsla?|oklch)\(/],
  ["arbitrary colour, radius, shadow or font", /\b(?:bg|text|border|rounded|shadow|font|ring|outline)-\[/],
  ["inline font, colour, radius or shadow", /\b(?:fontFamily|boxShadow|borderRadius|backgroundColor)\s*:/],
  ["default Tailwind palette", /\b(?:bg|text|border|ring)-(?:gray|red|green|blue|amber|indigo|white|black)\b/],
];

export function themeProblems(source: string): string[] {
  const code = source.replace(/href="#[\w-]+"/g, "");
  return FORBIDDEN.filter(([, pattern]) => pattern.test(code)).map(([name]) => name);
}

describe("THM-02: components use tokens only", () => {
  it.each(globSync("{app,components,lib}/**/*.{ts,tsx,css}"))("%s", (file) => {
    expect(themeProblems(readFileSync(file, "utf-8"))).toEqual([]);
  });

  it.each([
    ['<p className="bg-[#fff]">', 2],
    ['style={{ boxShadow: "0 0 1px" }}', 1],
    ['className="rounded-[7px]"', 1],
    ['className="text-gray-400"', 1],
    ['className="bg-surface text-text-muted rounded-md"', 0],
  ])("detects %s", (source, count) => {
    expect(themeProblems(source)).toHaveLength(count);
  });
});

describe("THM-01: tokens.css defines every required token", () => {
  const tokens = readFileSync("styles/tokens.css", "utf-8");
  it.each(
    [
      "bg surface surface-raised text text-muted border primary on-primary accent focus",
      "success warning danger info font-display font-body font-mono radius-sm radius-md radius-lg",
      "border-width space content-max-width shadow-sm shadow-md duration-fast duration-normal",
      "easing-standard",
    ]
      .join(" ")
      .split(" "),
  )("%s", (name) => {
    expect(tokens).toContain(`--cv-${name}:`);
  });
});

describe("UX-03: token contrast meets WCAG AA", () => {
  const tokens = Object.fromEntries(
    [...readFileSync("styles/tokens.css", "utf-8").matchAll(/--cv-([\w-]+): (#[0-9a-f]{6})/g)].map(
      (m) => [m[1], m[2]],
    ),
  ) as Record<string, string>;
  const luminance = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    }) as [number, number, number];
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const contrast = (a: string, b: string) => {
    const [hi, lo] = [luminance(tokens[a]!), luminance(tokens[b]!)].sort((x, y) => y - x) as [
      number,
      number,
    ];
    return (hi + 0.05) / (lo + 0.05);
  };
  it.each([
    ["text", "bg", 4.5],
    ["text-muted", "accent", 4.5],
    ["text-muted", "surface-sunken", 4.5],
    ["text-subtle", "surface", 4.5],
    ["on-primary", "primary", 4.5],
    ["on-primary", "danger", 4.5],
    ["success", "success-soft", 4.5],
    ["warning", "warning-soft", 4.5],
    ["danger", "danger-soft", 4.5],
    ["info", "info-soft", 4.5],
    ["text-muted", "danger-soft", 4.5],
    ["border-control", "bg", 3],
    ["border-control", "surface", 3],
    ["focus", "bg", 3],
    ["focus", "accent", 3],
  ])("%s on %s is at least %s:1", (front, back, least) => {
    expect(contrast(front, back)).toBeGreaterThanOrEqual(least);
  });
});
