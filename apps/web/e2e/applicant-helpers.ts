import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";
import en from "../messages/en.json" with { type: "json" };
import hi from "../messages/hi.json" with { type: "json" };
import mr from "../messages/mr.json" with { type: "json" };
import { MockApi } from "./applicant-mock";

export { expect };
export const TEXT = { en, hi, mr };
export type Locale = keyof typeof TEXT;
export const LOCALES = Object.keys(TEXT) as Locale[];
export const LANGUAGE = { en: "en-IN", hi: "hi-IN", mr: "mr-IN" } as const;
export const NAME = { en: "English", hi: "हिन्दी", mr: "मराठी" };
export const TOKEN = "k".repeat(43);

/** A tiny valid PNG. The mock API never opens it. */
export const PNG = {
  name: "card.png",
  mimeType: "image/png",
  buffer: Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
    "base64",
  ),
};

/**
 * Acts like Chrome's translator: every text node is swapped for <font><font>text</font></font>.
 * React still holds the old node, so a later write to it never reaches the screen.
 */
export async function translateLikeChrome(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const replaced: [Text, string][] = [];
    const ours = new WeakSet<Node>();
    const translate = () => {
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      const found: Text[] = [];
      while (walker.nextNode()) {
        const node = walker.currentNode as Text;
        const skip = node.parentElement?.closest("script, style, textarea, option");
        if (!ours.has(node) && !skip && node.data.trim()) found.push(node);
      }
      for (const node of found) {
        const outer = document.createElement("font");
        const inner = outer.appendChild(document.createElement("font"));
        const copy = inner.appendChild(document.createTextNode(node.data));
        ours.add(copy);
        replaced.push([node, node.data]);
        node.replaceWith(outer);
      }
    };
    // After hydration, as when a person presses "Translate" on a page they are reading.
    addEventListener("load", () =>
      setTimeout(() => {
        translate();
        new MutationObserver(translate).observe(document.body, {
          childList: true,
          subtree: true,
          characterData: true,
        });
        Object.assign(window, {
          staleLabels: () =>
            replaced.filter(([node, was]) => node.data !== was).map(([node, was]) => [was, node.data]),
        });
      }, 500),
    );
  });
}

/** Labels that changed in React but not on the screen. Empty without the translator. */
export async function expectNothingStale(page: Page, name: string): Promise<void> {
  const stale = await page.evaluate(
    () => (window as { staleLabels?: () => string[][] }).staleLabels?.() ?? [],
  );
  expect(stale, `${name}: stale after browser translation`).toEqual([]);
}

/** Every test gets a mock API, and fails on a crash or a missing translation. */
export const test = base.extend<{ api: MockApi }>({
  api: [async ({ page }, use) => {
    const api = new MockApi("APPLICANT");
    const problems: string[] = [];
    page.on("pageerror", (error) => problems.push(error.message));
    page.on("console", (message) => {
      if (/MISSING_MESSAGE|IntlError|FORMATTING_ERROR|Hydration/i.test(message.text())) {
        problems.push(message.text());
      }
    });
    await api.install(page);
    await use(api);
    expect(problems).toEqual([]);
  }, { auto: true }],
});

/** UX-01, UX-03: one visible heading, no sideways scrolling, no axe violations. */
export async function check(page: Page, name: string): Promise<void> {
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expectNothingStale(page, name);
  const locale = await page.locator("html").getAttribute("lang");
  if (process.env.SHOTS_DIR) {
    await page.screenshot({
      path: path.join(process.env.SHOTS_DIR, `${locale}-${name}.png`),
      fullPage: true,
    });
  }
  const wide = await page.evaluate(() =>
    document.documentElement.scrollWidth > innerWidth
      ? [...document.querySelectorAll("main *, header *")]
          .filter((el) => el.getBoundingClientRect().right > innerWidth + 1)
          .map((el) => `${el.tagName}.${el.className}`)
          .slice(-3)
      : [],
  );
  expect(wide, `${name}: wider than the screen`).toEqual([]);
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(
    violations.map(({ id, nodes }) => `${id}: ${nodes.map((node) => node.html).join(" | ")}`),
    `${name}: axe`,
  ).toEqual([]);
}

export async function onStep(page: Page, url: string, title: string): Promise<void> {
  await expect(page).toHaveURL(url);
  const heading = page.getByRole("heading", { level: 1, name: title });
  await expect(heading).toBeVisible();
  await expect(heading).toBeFocused(); // a new step takes the focus
}

/** Answers every consent card. `no` lists the purposes to refuse. */
export async function answerConsents(page: Page, locale: Locale, no: string[] = []) {
  const { consent, purpose } = TEXT[locale];
  const cards = page.getByRole("group").filter({ has: page.getByText(consent.why) });
  await expect(cards.first()).toBeVisible();
  for (const [key, text] of Object.entries(purpose)) {
    const card = cards.filter({ hasText: text.title });
    if (!(await card.count())) continue;
    const label = no.includes(key) ? consent.disagree : consent.agree;
    await card.getByRole("radio", { name: label, exact: true }).check();
  }
}

export async function fillContact(page: Page, locale: Locale) {
  const { contact } = TEXT[locale];
  await page.getByLabel(contact.phone.label).fill("98765 43210");
  await page.getByLabel(contact.email.label).fill("asha@mail.example");
  await page.getByLabel(contact.pan.label).fill("abcze1234f");
  await page.getByRole("button", { name: contact.save }).click();
  await expect(page.getByText("******234F")).toBeVisible();
}

/** Uploads through the button, as a person does. */
export async function uploadWith(page: Page, button: string, file = PNG) {
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: button }).click();
  await (await chooser).setFiles(file);
}
