import { ANSWERS, CRITICAL, MockApi } from "./applicant-mock";
import {
  answerConsents,
  check,
  expect,
  fillContact,
  LANGUAGE,
  LOCALES,
  NAME,
  onStep,
  test,
  TEXT,
  TOKEN,
  translateLikeChrome,
  uploadWith,
} from "./applicant-helpers";

// The last run walks the same paths with the browser translating the page. Hindi, so that the
// app's own language switch happens on a translated page too.
for (const [locale, translated] of [...LOCALES.map((l) => [l, false] as const), ["hi", true] as const]) {
  const t = TEXT[locale];
  const how = translated ? `${locale}, translated by the browser` : locale;

  test(`UX-01, UX-04: the applicant's whole journey at 360 px in ${how}`, async ({
    page,
    api,
  }) => {
    test.setTimeout(240_000);
    const button = (name: string) => page.getByRole("button", { name, exact: true });

    if (translated) await translateLikeChrome(page);

    // Link: the token is exchanged by a script and leaves the address bar (ENT-02).
    await page.goto(`/a/${TOKEN}`);
    await expect(page).toHaveURL("/apply/consent");
    expect(api.sent("POST /links/exchange")).toHaveLength(1);

    if (translated) await page.waitForFunction(() => "staleLabels" in window);

    // Language first, then consent with nothing chosen in advance (CON-02).
    await page.locator("fieldset").getByText(NAME[locale], { exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("lang", locale);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(t.consent.title);
    await expect(page).toHaveTitle(new RegExp(t.titles.consent));
    await expect(page.locator('input[type="radio"]:not([name="language"]):checked')).toHaveCount(0);
    await check(page, "01-consent");
    await answerConsents(page, locale);
    await button(t.consent.save).click();
    await onStep(page, "/apply/interview", t.interview.title);
    expect(api.sent("POST /me/consents")[0]!.body).toMatchObject({
      text_version: "2026-12-26",
      language: LANGUAGE[locale],
    });

    // Interview in chat, after one location reading (LOC-01, CON-04).
    await check(page, "02-interview-choose");
    await button(t.interview.useChat).click();
    await expect(page.getByRole("heading", { name: t.location.title })).toBeFocused();
    await check(page, "03-interview-location");
    await button(t.location.share).click();
    const box = page.getByRole("textbox", { name: t.interview.answer });
    await expect(box).toBeVisible();
    expect(api.sent("POST /me/device-checks")).toHaveLength(1);
    expect(api.sent("POST /me/device-checks")[0]!.body).toMatchObject({
      session_type: "INTERVIEW",
      lat: 18.52,
      lng: 73.86,
    });
    await box.fill("Asha Rao");
    await box.press("Enter");
    await expect(box).toHaveValue("");
    await expect(box).toBeFocused();
    await check(page, "04-interview-chat");
    for (const answer of ["5 lakh", "yes"]) {
      await box.fill(answer);
      await button(t.interview.send).click();
      if (answer === "5 lakh") await expect(box).toHaveValue("");
    }
    await expect(page.getByRole("heading", { name: t.interview.finishedTitle })).toBeFocused();
    await check(page, "05-interview-finished");
    await button(t.interview.check).click();

    // Confirmation: each critical answer on its own (CNF-01 to CNF-03).
    await onStep(page, "/apply/confirm", t.confirm.title);
    await expect(page.getByText(ANSWERS.requested_amount_paise![1])).toBeVisible();
    await expect(page.getByText("₹5,00,000", { exact: true })).toBeVisible();
    await check(page, "06-confirm");
    if (translated) {
      // A corrected answer changes its badge, and its quote gives way to "typed by you".
      await page.locator("#field-course_name").getByRole("button").click();
      await page.getByRole("textbox", { name: t.fields.course_name, exact: true }).fill("M.Tech Data Science");
      await button(t.confirm.save).click();
      await expect(page.locator("#field-course_name")).toContainText(t.confirm.typed);
      await expect(page.getByText(t.confirm.typed)).toBeVisible();
    }
    const ticks = page.getByRole("checkbox");
    await expect(ticks).toHaveCount(CRITICAL.length);
    for (const tick of await ticks.all()) {
      await expect(tick).not.toBeChecked();
      await tick.check();
    }
    await button(t.confirm.submit).click();
    await onStep(page, "/apply/documents", t.documents.title);
    expect(api.sent("POST /me/fields/confirm")[0]!.body).toEqual({
      critical: Object.fromEntries(CRITICAL.map((key) => [key, 1])),
      confirm_non_critical: true,
    });

    // Contact, documents and the selfie from the camera.
    await fillContact(page, locale);
    expect(api.sent("PUT /me/contact")[0]!.body).toEqual({
      phone: "9876543210",
      email: "asha@mail.example",
      pan: "ABCZE1234F",
    });
    await uploadWith(page, t.documents.PAN_CARD.choose);
    await expect(button(t.documents.PAN_CARD.replace)).toBeVisible();
    await uploadWith(page, t.documents.ADMISSION_LETTER.choose);
    await expect(button(t.documents.ADMISSION_LETTER.replace)).toBeVisible();
    await button(t.documents.camera.open).click();
    await expect(page.locator("video")).toBeVisible();
    await page.waitForFunction(() => document.querySelector("video")!.videoWidth > 0);
    await check(page, "07-documents-camera");
    await button(t.documents.camera.take).click();
    await expect(button(t.documents.camera.again)).toBeVisible();
    const selfie = String(api.sent("POST /me/documents").at(-1)!.body);
    expect(selfie.match(/name="frames"/g)).toHaveLength(5);
    await expect(page.getByText(t.documents.accepted, { exact: true })).toHaveCount(3);
    await check(page, "08-documents-done");
    await button(t.documents.submit).click();

    if (translated) {
      // A withdrawn consent changes its badge and its date.
      await onStep(page, "/apply/status", t.status.title);
      await page.getByRole("link", { name: t.common.myConsents }).click();
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(t.consent.manageTitle);
      await page.getByRole("button", { name: t.consent.withdraw }).nth(2).click();
      await page.getByRole("dialog").getByRole("button", { name: t.consent.withdraw }).click();
      await expect(page.getByText(t.consent.withdrawn)).toBeVisible();
      await check(page, "08b-consents");
      await page.getByRole("link", { name: t.common.myApplication }).click();
    }

    // Invite the co-applicant and wait (COA-01).
    await onStep(page, "/apply/status", t.status.title);
    await check(page, "09-status-invite");
    await button(t.invite.create).click();
    await button(t.invite.copy).click();
    await expect(page.getByText(t.invite.copied)).toBeVisible();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toContain("/co/q");
    await check(page, "10-status-link");
    api.at("WAIT_CHECKS", "CHECKING");
    await expect(page.getByRole("heading", { name: t.next.WAIT_CHECKS.title })).toBeVisible();
    await expect(page.getByText(t.status.simulatedChecks)).toBeVisible();
    await check(page, "11-status-checks");

    // The officer's call: wait, fresh location, camera, call (KYC-02).
    api.at("KYC", "KYC_QUEUED");
    api.application.kyc = { can_join: false, blocked_reason: "WAITING_FOR_OFFICER" };
    await page.getByRole("link", { name: t.common.continue }).click();
    await onStep(page, "/apply/kyc", t.kyc.title);
    await expect(page.getByText(t.kyc.waiting)).toBeVisible();
    await check(page, "12-kyc-wait");
    api.application.state = "KYC_IN_CALL";
    api.application.kyc = { can_join: false, blocked_reason: "LOCATION_NEEDED" };
    await button(t.location.share).click();
    await button(t.devices.turnOn).click();
    await expect(page.getByLabel(t.devices.preview)).toBeVisible();
    await check(page, "13-kyc-devices");
    await button(t.devices.join).click();
    await onStep(page, "/apply/kyc", t.kyc.callTitle);
    await expect(page.getByText(t.common.simulated, { exact: true })).toBeVisible();
    await expect(page.getByText(t.call.recording)).toBeVisible();
    await check(page, "14-kyc-call");
    api.at("WAIT_AUDIT", "AUDIT_QUEUED").application.kyc = null;
    await onStep(page, "/apply/status", t.status.title);
    await expect(page.getByRole("heading", { name: t.next.WAIT_AUDIT.title })).toBeVisible();

    // The offer: "I understand" before "I accept" (OFR-02), then the simulated loan (OFR-09).
    api.at("OFFER", "OFFERED");
    await page.getByRole("link", { name: t.common.continue }).click();
    await onStep(page, "/apply/offer", t.offer.title);
    await page.locator("summary").click();
    await check(page, "15-offer");
    await expect(button(t.offer.accept)).toBeDisabled();
    await button(t.offer.understand).click();
    await expect(page.getByRole("heading", { name: t.offer.acceptTitle })).toBeFocused();
    await check(page, "16-offer-understood");
    await button(t.offer.accept).click();
    await expect(page.getByText(t.offer.preparing)).toBeVisible();
    api.loan().at("LOAN", "DISBURSED_SIMULATED");
    await expect(page.getByRole("heading", { name: t.offer.disbursedTitle })).toBeFocused();
    await check(page, "17-loan");
    await button(t.offer.exit).click();
    await expect(page.getByRole("dialog")).toContainText("₹5,00,000");
    await check(page, "18-loan-exit-dialog");
    await page.getByRole("dialog").getByRole("button", { name: t.offer.exitConfirm }).click();
    await expect(page.getByRole("heading", { name: t.offer.exitedTitle })).toBeFocused();
    await check(page, "19-loan-exited");
    await expect(page.getByRole("heading", { name: t.crash.title })).toHaveCount(0);
  });

  test(`COA-01: the co-applicant's whole journey at 360 px in ${how}`, async ({ page }) => {
    const api = new MockApi("COAPPLICANT");
    await api.install(page);
    if (translated) await translateLikeChrome(page);
    const button = (name: string) => page.getByRole("button", { name, exact: true });

    await page.goto(`/co/${TOKEN}`);
    await expect(page).toHaveURL("/co/consent");
    if (translated) await page.waitForFunction(() => "staleLabels" in window);
    await page.locator("fieldset").getByText(NAME[locale], { exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("lang", locale);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(t.co.title);
    await check(page, "30-co-consent");
    await answerConsents(page, locale);
    await button(t.consent.save).click();

    await onStep(page, "/co/consent", t.co.tasksTitle);
    await fillContact(page, locale);
    await uploadWith(page, t.documents.PAN_CARD.choose);
    await expect(button(t.documents.PAN_CARD.replace)).toBeVisible();
    await check(page, "31-co-tasks");
    await button(t.co.approve).click();
    await onStep(page, "/co/consent", t.co.doneTitle);
    await check(page, "32-co-done");

    expect(api.sent("POST /me/income-link")[0]!.body).toEqual({ approved: true });
    const mine = api.calls.filter((call) => call.name !== "POST /links/exchange");
    expect(new Set(mine.map((call) => call.role))).toEqual(new Set(["COAPPLICANT"]));
    expect(api.sent("PUT /me/language")).toEqual([]);
  });
}
