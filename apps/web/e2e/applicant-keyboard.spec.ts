import type { Locator, Page } from "@playwright/test";
import { expect, onStep, PNG, test, TEXT, TOKEN } from "./applicant-helpers";

const t = TEXT.en;

/** Moves with Tab only, so a control that can't be reached fails the test. */
async function tabTo(page: Page, target: Locator): Promise<void> {
  await expect(target).toBeVisible();
  for (let i = 0; i < 80; i++) {
    if (await target.evaluate((el) => el === document.activeElement)) {
      // Focus must be visible: an outline on the control, or on the label around a hidden radio.
      const outlined = await target.evaluate((el) =>
        [el, el.closest("label")].some((node) => node && getComputedStyle(node).outlineStyle !== "none"),
      );
      expect(outlined, "visible focus").toBe(true);
      return;
    }
    await page.keyboard.press("Tab");
  }
  throw new Error(`Tab never reached ${target}`);
}

test("UX-03: the main journey works with the keyboard alone", async ({ page, api }) => {
  test.setTimeout(180_000);
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const press = async (target: Locator, key = "Enter") => {
    await tabTo(page, target);
    await page.keyboard.press(key);
  };

  await page.goto(`/a/${TOKEN}`);
  await expect(page).toHaveURL("/apply/consent");
  for (const purpose of Object.values(t.purpose).slice(0, 5)) {
    const card = page.getByRole("group", { name: purpose.title });
    await press(card.getByRole("radio", { name: t.consent.agree }), "Space");
    await expect(card.getByRole("radio", { name: t.consent.agree })).toBeChecked();
  }
  await press(button(t.consent.save));

  await onStep(page, "/apply/interview", t.interview.title);
  await press(button(t.interview.useChat));
  await press(button(t.location.share));
  await tabTo(page, page.getByRole("textbox", { name: t.interview.answer }));
  for (const answer of ["Asha Rao", "5 lakh", "yes"]) {
    await page.keyboard.type(answer);
    await page.keyboard.press("Enter");
    if (answer !== "yes") {
      // The focus stays in the box, ready for the next answer.
      const box = page.getByRole("textbox", { name: t.interview.answer });
      await expect(box).toHaveValue("");
      await expect(box).toBeFocused();
    }
  }
  await press(button(t.interview.check));

  await onStep(page, "/apply/confirm", t.confirm.title);
  const cost = page.locator("#field-course_cost_paise");
  await press(cost.getByRole("button", { name: t.confirm.edit }));
  await expect(cost.getByRole("textbox")).toBeFocused();
  await page.keyboard.press("Control+A");
  await page.keyboard.type("750000");
  await page.keyboard.press("Enter");
  await expect(cost).toContainText("₹7,50,000");
  await expect(cost).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  for (const tick of await page.getByRole("checkbox").all()) {
    if (await tick.isChecked()) continue;
    await tick.evaluate((el) => el.scrollIntoView());
    await press(tick, "Space");
  }
  await press(button(t.confirm.submit));

  await onStep(page, "/apply/documents", t.documents.title);
  await tabTo(page, page.getByLabel(t.contact.phone.label));
  await page.keyboard.type("9876543210");
  await page.keyboard.press("Tab");
  await page.keyboard.type("asha@mail.example");
  await page.keyboard.press("Tab");
  await page.keyboard.type("abcze1234f");
  await page.keyboard.press("Enter");
  await expect(page.locator("#contact")).toBeFocused();
  for (const label of [t.documents.PAN_CARD.choose, t.documents.ADMISSION_LETTER.choose, t.documents.camera.file]) {
    const chooser = page.waitForEvent("filechooser");
    await press(button(label));
    await (await chooser).setFiles(PNG);
    await expect(page.getByText(t.documents.sending)).toHaveCount(0);
  }
  await expect(page.getByText(t.documents.accepted, { exact: true })).toHaveCount(3);
  await press(button(t.documents.submit));

  await onStep(page, "/apply/status", t.status.title);
  await press(button(t.invite.create));
  await press(button(t.invite.copy));
  await expect(page.getByText(t.invite.copied)).toBeVisible();

  // A dialog keeps the focus inside, closes on Escape and gives the focus back.
  await press(button(t.withdraw.label));
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(button(t.withdraw.label)).toBeFocused();

  api.at("OFFER", "OFFERED");
  await page.goto("/apply/offer");
  await onStep(page, "/apply/offer", t.offer.title);
  await press(button(t.offer.understand));
  await expect(page.getByRole("heading", { name: t.offer.acceptTitle })).toBeFocused();
  await press(button(t.offer.accept));
  await expect(page.getByRole("heading", { name: t.offer.acceptedTitle })).toBeFocused();
});

test("UX-03, WCAG 2.4.11: the demo notice never covers the focused control", async ({ page, api }) => {
  api.answered().at("CONFIRM", "CONFIRMING");
  await page.goto("/apply/confirm");
  await page.getByRole("button", { name: t.confirm.submit }).focus();
  const notice = page.getByText(t.common.demoNotice);
  const covered: string[] = [];
  for (let i = 0; i < 20; i++) {
    await page.keyboard.press("Shift+Tab"); // backwards, towards the notice at the top
    const edge = await notice.evaluate((el) => el.getBoundingClientRect().bottom);
    const [name, top] = await page.evaluate(() => {
      const el = document.activeElement!;
      return [el.outerHTML.slice(0, 80), el.getBoundingClientRect().top] as const;
    });
    if (top < edge) covered.push(name);
  }
  expect(covered).toEqual([]);
});
