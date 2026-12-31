import type { Page } from "@playwright/test";
import { CRITICAL, type Failure, MockApi, type Schemas } from "./applicant-mock";
import {
  answerConsents,
  check,
  expect,
  fillContact,
  onStep,
  PNG,
  test,
  TEXT,
  TOKEN,
  uploadWith,
} from "./applicant-helpers";

const t = TEXT.en;
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const dialog = (page: Page) => page.getByRole("dialog");
const alert = (page: Page) => page.getByRole("main").getByRole("alert");

test.describe("the secure link", () => {
  const cases: [Failure, string][] = [
    [{ status: 410, code: "LINK_EXPIRED" }, t.link.LINK_EXPIRED.title],
    [{ status: 410, code: "LINK_USED" }, t.link.LINK_USED.title],
    [{ status: 404, code: "NOT_FOUND" }, t.link.NOT_FOUND.title],
    [{ status: 429, code: "RATE_LIMITED" }, t.link.RATE_LIMITED.title],
  ];
  for (const [failure, title] of cases) {
    test(`ENT-03: ${failure.code} has a clear screen without applicant data`, async ({ page, api }) => {
      api.fail("POST /links/exchange", failure);
      await page.goto(`/a/${TOKEN}`);
      await expect(page.getByRole("heading", { name: title })).toBeFocused();
      await expect(page.getByRole("main")).not.toContainText(api.application.public_ref);
      await check(page, `40-link-${failure.code}`);
    });
  }

  test("ENT-03: a link that was cut off in copying reads as a wrong link", async ({ page, api }) => {
    api.fail("POST /links/exchange", { status: 422, code: "VALIDATION_ERROR" });
    await page.goto("/a/half");
    await expect(page.getByRole("heading", { name: t.link.NOT_FOUND.title })).toBeVisible();
  });

  test("ENT-02: opening the page alone doesn't use the link, and going offline keeps it", async ({ page, api }) => {
    const html = await (await page.request.get(`/a/${TOKEN}`)).text();
    expect(html).toContain(t.link.opening);
    expect(api.calls).toEqual([]);
    api.fail("POST /links/exchange", "offline");
    await page.goto(`/a/${TOKEN}`);
    await expect(alert(page)).toContainText(t.errors.OFFLINE);
    await button(page, t.common.retry).click();
    await expect(page).toHaveURL("/apply/consent");
  });
});

test.describe("consent", () => {
  test("CON-02, CON-03: each question needs its own answer, and refusing the required one is explained", async ({ page, api }) => {
    await page.goto("/apply/consent");
    await button(page, t.consent.save).click();
    await expect(page.getByText(t.consent.choose)).toHaveCount(5);
    await expect(page.getByRole("group", { name: t.purpose.DATA_PROCESSING.title })).toBeFocused();
    await answerConsents(page, "en", ["DATA_PROCESSING"]);
    await button(page, t.consent.save).click();
    await expect(page.getByText(t.consent.neededTitle)).toBeVisible();
    expect(api.sent("POST /me/consents")).toEqual([]);
    await check(page, "41-consent-needed");
  });

  test("CON-05: consent can be viewed, withdrawn and given again", async ({ page, api }) => {
    api.at("DOCUMENTS", "DOCUMENTS").consent({ FACE_CHECK: false });
    await page.goto("/apply/status");
    await page.getByRole("link", { name: t.common.myConsents }).click();
    await onStep(page, "/apply/consent", t.consent.manageTitle);
    await check(page, "42-consent-manage");
    const card = (title: string) => page.locator("section").filter({ hasText: title });
    await card(t.purpose.LOCATION.title).getByRole("button", { name: t.consent.withdraw }).click();
    await expect(dialog(page)).toContainText(t.purpose.LOCATION.refuse);
    await check(page, "43-consent-withdraw-dialog");
    await dialog(page).getByRole("button", { name: t.consent.withdraw }).click();
    await expect(card(t.purpose.LOCATION.title).getByText(t.consent.withdrawn)).toBeVisible();
    await card(t.purpose.FACE_CHECK.title).getByRole("button", { name: t.consent.allow }).click();
    await dialog(page).getByRole("button", { name: t.consent.agree }).click();
    await expect(card(t.purpose.FACE_CHECK.title).getByText(t.consent.allowed)).toBeVisible();
    expect(api.sent("POST /me/consents")[0]!.body).toMatchObject({
      items: [{ purpose: "FACE_CHECK", granted: true }],
    });
  });

  test("CON-05: withdrawing the basic consent warns first and closes the application", async ({ page, api }) => {
    api.at("CONFIRM", "CONFIRMING");
    await page.goto("/apply/consent");
    await button(page, t.consent.withdraw).first().click();
    await expect(dialog(page)).toContainText(t.consent.withdrawAllBody);
    await dialog(page).getByRole("button", { name: t.consent.withdrawAll }).click();
    await page.getByRole("link", { name: t.common.myApplication }).click();
    await onStep(page, "/apply/status", t.closed.WITHDRAWN.title);
  });
});

test.describe("CON-03: refusing an optional consent never blocks without an explanation", () => {
  const refuse = async (page: Page, purpose: string) => {
    await page.goto("/apply/consent");
    await answerConsents(page, "en", [purpose]);
    await button(page, t.consent.save).click();
    await onStep(page, "/apply/interview", t.interview.title);
  };

  test("AI_INTERVIEW: the form is offered instead", async ({ page }) => {
    await refuse(page, "AI_INTERVIEW");
    await expect(page.getByText(t.interview.noAiLead)).toBeVisible();
    await expect(button(page, t.interview.useChat)).toHaveCount(0);
    await check(page, "44-refused-ai");
    await button(page, t.interview.type).click();
    await onStep(page, "/apply/confirm", t.confirm.title);
  });
  test("VIDEO_RECORDING: chat is offered", async ({ page }) => {
    await refuse(page, "VIDEO_RECORDING");
    await expect(page.getByText(t.interview.noVideo)).toBeVisible();
    await expect(button(page, t.interview.useVideo)).toHaveCount(0);
    await button(page, t.interview.useChat).click();
    await button(page, t.location.share).click();
    await expect(page.getByRole("log")).toBeVisible();
    await expect(button(page, t.interview.toVideo)).toHaveCount(0);
  });
  test("LOCATION: nobody asks for it, and the officer's call says why it can't start", async ({ page, api }) => {
    await refuse(page, "LOCATION");
    await button(page, t.interview.useChat).click();
    await expect(page.getByRole("log")).toBeVisible();
    expect(api.sent("POST /me/device-checks")).toEqual([]);
    api.at("KYC", "KYC_IN_CALL").application.kyc = { can_join: false, blocked_reason: "LOCATION_NEEDED" };
    await page.goto("/apply/kyc");
    await expect(page.getByText(t.kyc.noLocationBody)).toBeVisible();
    await check(page, "45-refused-location-kyc");
    await page.getByRole("link", { name: t.kyc.openConsents }).click();
    await onStep(page, "/apply/consent", t.consent.manageTitle);
  });
  test("FACE_CHECK: an officer compares the photo", async ({ page, api }) => {
    await refuse(page, "FACE_CHECK");
    api.at("DOCUMENTS", "DOCUMENTS");
    await page.goto("/apply/documents");
    await expect(page.getByText(t.documents.noFaceCheck)).toBeVisible();
    await expect(page.getByText(t.documents.officer.title)).toHaveCount(0);
  });

  test("COA-01: a co-applicant who refuses the income check can still finish", async ({ page }) => {
    const co = new MockApi("COAPPLICANT");
    await co.install(page);
    await page.goto("/co/consent");
    await answerConsents(page, "en", ["ACCOUNT_AGGREGATOR", "BUREAU_CHECK"]);
    await button(page, t.consent.save).click();
    await onStep(page, "/co/consent", t.co.tasksTitle);
    await expect(page.getByText(t.co.incomeRefused)).toBeVisible();
    await expect(button(page, t.co.approve)).toHaveCount(0);
    await button(page, t.co.finish).click();
    await expect(alert(page)).toContainText(t.errors.CONTACT_REQUIRED);
    await fillContact(page, "en");
    await expect(alert(page)).toHaveCount(0);
    await uploadWith(page, t.documents.PAN_CARD.choose);
    await expect(button(page, t.documents.PAN_CARD.replace)).toBeVisible();
    await button(page, t.co.finish).click();
    await onStep(page, "/co/consent", t.co.doneTitle);
    expect(co.sent("POST /me/income-link").at(-1)!.body).toEqual({ approved: false });
  });
});

test.describe("the interview", () => {
  const chatting = async (page: Page, api: MockApi) => {
    api.at("INTERVIEW", "CONSENTED");
    await page.goto("/apply/interview");
    await button(page, t.interview.useChat).click();
    await button(page, t.location.share).click();
    const box = page.getByRole("textbox", { name: t.interview.answer });
    await expect(box).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused(); // a new step
    return box;
  };

  test("a reload of the last screen still leads to checking the answers", async ({ page, api }) => {
    const box = await chatting(page, api);
    for (const answer of ["Asha Rao", "5 lakh", "yes"]) {
      await box.fill(answer);
      await button(page, t.interview.send).click();
      if (answer !== "yes") await expect(box).toHaveValue("");
    }
    const last = page.getByRole("heading", { name: t.interview.finishedTitle });
    await expect(last).toBeVisible();
    await page.reload();
    await expect(last).toBeVisible();
    await button(page, t.interview.check).click();
    await onStep(page, "/apply/confirm", t.confirm.title);
    // Once the answers were seen, coming back here is for correcting them.
    await page.getByRole("link", { name: t.confirm.talk }).click();
    await onStep(page, "/apply/interview", t.interview.correctTitle);
  });

  test("a double press opens the camera once, and the buttons stay inside their card", async ({ page, api }) => {
    await page.addInitScript(() => {
      const open = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      Object.assign(window, { opened: 0 });
      navigator.mediaDevices.getUserMedia = (wanted) => {
        (window as unknown as { opened: number }).opened++;
        return open(wanted);
      };
    });
    api.at("INTERVIEW", "CONSENTED");
    await page.goto("/apply/interview");
    await button(page, t.interview.useVideo).click();
    await button(page, t.location.share).click();
    await button(page, t.devices.turnOn).dblclick();
    await page.waitForFunction(() => document.querySelector("video")?.videoWidth);
    expect(await page.evaluate(() => (window as unknown as { opened: number }).opened)).toBe(1);
    const card = await page.locator("section").filter({ has: page.locator("video") }).boundingBox();
    const join = await button(page, t.devices.join).boundingBox();
    expect(join!.y + join!.height).toBeLessThan(card!.y + card!.height);
  });

  test("ENT-04, VOI-06: a reload resumes the chat, and asks for the location only once", async ({ page, api }) => {
    const box = await chatting(page, api);
    await box.fill("Asha Rao");
    await box.press("Enter");
    await expect(box).toHaveValue("");
    await box.fill("half an ans");
    await page.reload();
    await expect(page.getByRole("log")).toContainText("Asha Rao");
    await expect(page.getByRole("log")).toContainText("How much loan would you like");
    await expect(box).toHaveValue("half an ans"); // a draft survives a reload
    await expect(page.getByText("4 of 13 answers").first()).toBeVisible();
    expect(api.sent("POST /me/device-checks")).toHaveLength(1);
    expect(api.sent("POST /me/interviews")).toHaveLength(1);
  });

  test("INT-13, UX-02: a lost connection keeps the answer and sends it once", async ({ page, api }) => {
    const box = await chatting(page, api);
    api.fail("POST /me/interviews/{id}/turns", "offline");
    await box.fill("Asha Rao");
    await box.press("Enter");
    await expect(alert(page)).toContainText(t.errors.OFFLINE);
    await expect(box).toHaveValue("Asha Rao");
    await check(page, "46-chat-offline");
    await button(page, t.common.retry).click();
    await expect(box).toHaveValue("");
    const [first, second] = api.sent("POST /me/interviews/{id}/turns");
    expect(second).toEqual(first);
    await expect(page.getByRole("log").getByText("Asha Rao", { exact: true })).toHaveCount(1);
  });

  test("VOI-05: the language changes in the middle without losing progress", async ({ page, api }) => {
    const box = await chatting(page, api);
    await box.fill("Asha Rao");
    await box.press("Enter");
    await expect(box).toHaveValue("");
    await page.getByRole("combobox", { name: t.common.language }).selectOption("mr");
    await expect(page.locator("html")).toHaveAttribute("lang", "mr");
    await expect(page.getByRole("log")).toContainText("तुम्हाला किती रुपयांचं कर्ज हवं आहे?");
    await expect(page.getByRole("log").getByText("Asha Rao", { exact: true })).toHaveCount(1);
  });

  test("INT-09: a person can be asked for, and there is a way on", async ({ page, api }) => {
    await chatting(page, api);
    await button(page, t.interview.person).click();
    await check(page, "47-ask-person");
    await dialog(page).getByRole("button", { name: t.interview.personConfirm }).click();
    await expect(page.getByText(t.interview.handoffTitle)).toBeVisible();
    await check(page, "48-handed-off");
    await button(page, t.interview.type).click();
    await onStep(page, "/apply/confirm", t.confirm.title);
  });

  test("VOI-05, MOC-01: a simulated call is labelled and offers chat", async ({ page, api }) => {
    api.at("INTERVIEW", "CONSENTED");
    await page.goto("/apply/interview");
    await button(page, t.interview.useVideo).click();
    await button(page, t.location.skip).click();
    await button(page, t.location.goOn).click();
    await expect(page.getByRole("heading", { name: t.devices.title })).toBeFocused();
    await check(page, "49-devices");
    await button(page, t.devices.turnOn).click();
    await expect(page.getByLabel(t.devices.preview)).toBeVisible();
    await button(page, t.devices.join).click();
    await expect(page.getByText(t.call.simulatedTitle)).toBeVisible();
    await expect(page.getByText(t.common.simulated, { exact: true })).toBeVisible();
    await expect(page.getByText(t.call.recording)).toBeVisible();
    await expect(page.getByRole("log")).toContainText("What is your full name");
    await check(page, "50-simulated-call");
    await button(page, t.interview.toChat).click();
    await expect(page.getByRole("textbox", { name: t.interview.answer })).toBeVisible();
  });

  test("VOI-08: chat is offered when video can't start or the call fails", async ({ page, api }) => {
    api.at("INTERVIEW", "CONSENTED").simulatedVideo = false;
    api.fail("POST /me/interviews", { status: 503, code: "PROVIDER_UNAVAILABLE" });
    await page.goto("/apply/interview");
    await button(page, t.interview.useVideo).click();
    await button(page, t.location.share).click();
    await button(page, t.devices.turnOn).click();
    await button(page, t.devices.join).click();
    await expect(alert(page)).toContainText(t.errors.PROVIDER_UNAVAILABLE);
    await button(page, t.devices.turnOn).click();
    await button(page, t.devices.join).click(); // the room can't be reached
    await expect(page.getByText(t.interview.callEnd.unavailable)).toBeVisible({ timeout: 12_000 });
    await check(page, "51-call-unavailable");
    await button(page, t.interview.toChat).click();
    await expect(page.getByRole("textbox", { name: t.interview.answer })).toBeVisible();
  });

  test("CON-04: a blocked camera is explained, and chat stays open", async ({ page, api }) => {
    await page.addInitScript(() => {
      navigator.mediaDevices.getUserMedia = async () => {
        throw new DOMException("no", "NotAllowedError");
      };
    });
    api.at("INTERVIEW", "CONSENTED");
    await page.goto("/apply/interview");
    await button(page, t.interview.useVideo).click();
    await button(page, t.location.share).click();
    await button(page, t.devices.turnOn).click();
    await expect(alert(page)).toContainText(t.devices.denied.body);
    await check(page, "52-camera-denied");
    await button(page, t.interview.useChat).click();
    await expect(page.getByRole("log")).toBeVisible();
  });

  test("LOC-02: a location outside India is explained, and the interview goes on", async ({ page, api, context }) => {
    await context.setGeolocation({ latitude: 51.5, longitude: -0.12 });
    api.at("INTERVIEW", "CONSENTED").application.demo_location_override = true;
    await page.goto("/apply/interview");
    await expect(page.getByText(t.common.demoLocation)).toBeVisible();
    await button(page, t.interview.useChat).click();
    await button(page, t.location.share).click();
    await expect(page.getByText(t.location.LOCATION_REVIEW.interview)).toBeVisible();
    await check(page, "53-location-outside");
    await button(page, t.location.goOn).click();
    await expect(page.getByRole("log")).toBeVisible();
  });
});

test.describe("confirmation", () => {
  test("INT-07, CON-03, D-12: missing answers are typed, in rupees, and saved as paise", async ({ page, api }) => {
    api.answered().at("CONFIRM", "CONFIRMING");
    for (const field of api.fields) {
      if (["requested_amount_paise", "coapplicant_relation", "applicant_dob"].includes(field.key)) {
        Object.assign(field, { value: null, status: "MANUAL", version: 2, evidence_quote: null });
      }
    }
    await page.goto("/apply/confirm");
    await button(page, t.confirm.submit).click();
    await expect(page.locator("#field-applicant_dob")).toBeFocused(); // points at the first problem
    await page.getByLabel(t.fields.requested_amount_paise).fill("50,000");
    await page.getByLabel(t.fields.applicant_dob).fill("2015-01-01");
    await button(page, t.confirm.saveMissing).click();
    await expect(page.getByLabel(t.fields.requested_amount_paise)).toHaveAttribute("aria-invalid", "true");
    await expect(page.getByLabel(t.fields.applicant_dob)).toHaveAttribute("aria-invalid", "true");
    await expect(page.getByText("Enter an amount from ₹1,00,000 to ₹20,00,000.")).toHaveCount(1);
    await check(page, "54-confirm-missing");
    await page.getByLabel(t.fields.requested_amount_paise).fill("5,00,000.50");
    await expect(page.getByText("₹5,00,000.50.")).toBeVisible();
    await page.getByLabel(t.fields.applicant_dob).fill("2004-05-14");
    await page.getByLabel(t.fields.coapplicant_relation).selectOption("SIBLING");
    await button(page, t.confirm.saveMissing).click();
    await expect(button(page, t.confirm.saveMissing)).toHaveCount(0);
    expect(api.sent("PATCH /me/fields/requested_amount_paise").at(-1)!.body).toEqual({
      value: 50000050,
      version: 2,
    });
    await expect(page.locator("#field-requested_amount_paise")).toContainText("₹5,00,000.50");
    await expect(page.locator("#field-requested_amount_paise")).toContainText(t.confirm.typed);
  });

  test("CNF-02, CNF-03: an edit removes the tick, and an old version is reloaded", async ({ page, api }) => {
    api.answered().at("CONFIRM", "CONFIRMING");
    await page.goto("/apply/confirm");
    const income = page.locator("#field-coapplicant_income_monthly_paise");
    await income.getByRole("checkbox").check();
    await expect(income.getByText(t.confirm.status.TICKED)).toBeVisible();
    await income.getByRole("button", { name: t.confirm.edit }).click();
    await expect(income.getByRole("textbox")).toBeFocused();
    await income.getByRole("textbox").fill("15000");
    await check(page, "55-confirm-edit");
    await income.getByRole("button", { name: t.confirm.save }).click();
    await expect(income).toContainText("₹15,000");
    await expect(income.getByRole("checkbox")).not.toBeChecked();
    expect(api.sent("PATCH /me/fields/coapplicant_income_monthly_paise")[0]!.body).toEqual({
      value: 1500000,
      version: 1,
    });

    const cost = page.locator("#field-course_cost_paise");
    await cost.getByRole("button", { name: t.confirm.edit }).click();
    api.fields.find((field) => field.key === "course_cost_paise")!.version = 9;
    await cost.getByRole("button", { name: t.confirm.save }).click();
    await expect(cost.getByRole("alert")).toContainText(t.errors.VERSION_CONFLICT);
    await cost.getByRole("button", { name: t.confirm.save }).click();
    await expect(cost.getByRole("textbox")).toHaveCount(0);
  });

  test("CNF-03: the API can still name an unconfirmed answer", async ({ page, api }) => {
    api.answered().at("CONFIRM", "CONFIRMING");
    api.fail("POST /me/fields/confirm", {
      status: 422,
      code: "VALIDATION_ERROR",
      details: { missing: ["tenure_months"] },
    });
    await page.goto("/apply/confirm");
    await expect(page.getByRole("checkbox")).toHaveCount(CRITICAL.length);
    for (const tick of await page.getByRole("checkbox").all()) await tick.check();
    api.fields.find((field) => field.key === "tenure_months")!.version = 2; // changed elsewhere
    await button(page, t.confirm.submit).click();
    await expect(page.locator("#field-tenure_months")).toBeFocused();
    await expect(page.locator("#field-tenure_months")).toContainText(t.confirm.needsTick);
    expect(api.sent("POST /me/fields/confirm")).toHaveLength(1);
  });

  test("section 3.1: answers can be corrected by talking", async ({ page, api }) => {
    api.answered().at("CONFIRM", "CONFIRMING");
    await page.goto("/apply/confirm");
    await page.getByRole("link", { name: t.confirm.talk }).click();
    await onStep(page, "/apply/interview", t.interview.correctTitle);
    await check(page, "56-correct-by-talking");
    await page.getByRole("link", { name: t.interview.back }).click();
    await onStep(page, "/apply/confirm", t.confirm.title);
  });
});

test.describe("documents", () => {
  test("DOC-04, FAC-06: each refusal says what to do", async ({ page, api }) => {
    api.at("DOCUMENTS", "DOCUMENTS");
    await page.goto("/apply/documents");
    for (const [code, message] of Object.entries(t.reject)) {
      api.rejectNext = code;
      await uploadWith(page, t.documents.ADMISSION_LETTER.choose);
      await expect(page.locator("#document-ADMISSION_LETTER").getByRole("alert")).toContainText(message);
    }
    await check(page, "57-document-rejected");
  });

  test("DOC-01: a file over 10 MB is refused before it is sent", async ({ page, api }) => {
    api.at("DOCUMENTS", "DOCUMENTS");
    await page.goto("/apply/documents");
    const huge = { ...PNG, buffer: Buffer.alloc(10 * 1024 * 1024 + 1) };
    await uploadWith(page, t.documents.PAN_CARD.choose, huge);
    await expect(alert(page)).toContainText(t.errors.FILE_TOO_LARGE);
    expect(api.sent("POST /me/documents")).toEqual([]);
    // Only the newest file's problem is shown, not an older refusal beside it.
    api.rejectNext = "UNREADABLE";
    await uploadWith(page, t.documents.PAN_CARD.choose);
    await expect(alert(page)).toContainText(t.reject.UNREADABLE);
    await uploadWith(page, t.documents.PAN_CARD.choose, huge);
    await expect(alert(page)).toContainText(t.errors.FILE_TOO_LARGE);
    await expect(alert(page)).toHaveCount(1);
  });

  test("section 8.2: sending too early points at what is missing", async ({ page, api }) => {
    api.at("DOCUMENTS", "DOCUMENTS");
    await page.goto("/apply/documents");
    await button(page, t.contact.save).click();
    await expect(page.getByLabel(t.contact.phone.label)).toBeFocused();
    await expect(page.getByText(t.contact.pan.error)).toBeVisible();
    await button(page, t.documents.submit).click();
    await expect(page.locator("#contact")).toBeFocused();
    await expect(alert(page).filter({ hasText: t.errors.CONTACT_REQUIRED })).toBeVisible();
    await check(page, "58-documents-contact-missing");
    await fillContact(page, "en");
    await expect(alert(page)).toHaveCount(0); // what it asked for is there now
    await button(page, t.documents.submit).click();
    await expect(page.locator("#document-PAN_CARD")).toBeFocused();
    await expect(alert(page)).toContainText(t.errors.DOCUMENTS_REQUIRED);
    for (const kind of ["PAN_CARD", "ADMISSION_LETTER"] as const) {
      await uploadWith(page, t.documents[kind].choose);
      // The button was blocked while sending, so the card takes the focus back.
      await expect(page.locator(`#document-${kind}`)).toBeFocused();
    }
    await uploadWith(page, t.documents.camera.file);
    await expect(page.locator("#document-SELFIE")).toBeFocused();
    await expect(alert(page)).toHaveCount(0);
  });

  test("SC-08: a PAN that could be real is refused", async ({ page, api }) => {
    api.at("DOCUMENTS", "DOCUMENTS");
    await page.goto("/apply/documents");
    await page.getByLabel(t.contact.phone.label).fill("9876543210");
    await page.getByLabel(t.contact.email.label).fill("asha@mail.example");
    await page.getByLabel(t.contact.pan.label).fill("ABCPE1234F");
    await button(page, t.contact.save).click();
    await expect(page.getByText(t.contact.pan.error)).toBeVisible();
    expect(api.sent("PUT /me/contact")).toEqual([]);
  });

  test("FAC-05: after two failed selfies an officer can take over", async ({ page, api }) => {
    api.at("DOCUMENTS", "DOCUMENTS");
    await page.goto("/apply/documents");
    for (let i = 0; i < 2; i++) {
      api.rejectNext = "NO_FACE";
      await uploadWith(page, t.documents.camera.file);
      await expect.poll(() => api.documents.length).toBe(i + 1);
    }
    await expect(page.getByText(t.documents.officer.body)).toBeVisible();
    await check(page, "59-selfie-officer");
    await button(page, t.documents.officer.use).click();
    await dialog(page).getByRole("button", { name: t.documents.officer.confirm }).click();
    await expect(page.getByText(t.documents.noFaceCheck)).toBeVisible();
    expect(api.sent("POST /me/consents/{id}/withdraw")).toHaveLength(1);
    await uploadWith(page, t.documents.camera.file);
    await expect(page.locator("#document-SELFIE").getByText(t.documents.accepted, { exact: true })).toBeVisible();
  });

  test("CON-04: without a camera a photo can be chosen", async ({ page, api }) => {
    await page.addInitScript(() => {
      navigator.mediaDevices.getUserMedia = async () => {
        throw new DOMException("no", "NotFoundError");
      };
    });
    api.at("DOCUMENTS", "DOCUMENTS");
    await page.goto("/apply/documents");
    await button(page, t.documents.camera.open).click();
    await expect(page.getByText(t.documents.camera.missing)).toBeVisible();
    await expect(button(page, t.documents.camera.file)).toBeEnabled();
  });
});

test.describe("status", () => {
  test("UX-08: a decline shows reasons and a contact, and no advice on scores", async ({ page, api }) => {
    api.at("CLOSED", "DECLINED").application.decline_reasons = [
      {
        code: "OFFER_BELOW_MIN",
        message:
          "Based on the co-applicant's verified income and monthly payments, and the course cost, the amount we could offer is below our smallest loan.",
      },
    ];
    await page.goto("/apply/offer"); // a wrong address leads to the right page
    await onStep(page, "/apply/status", t.closed.DECLINED.title);
    const main = page.getByRole("main");
    await expect(main).toContainText("below our smallest loan");
    await expect(main.getByRole("link", { name: api.application.grievance.email })).toBeVisible();
    await expect(main).not.toContainText(/improve|raise your score|650/i);
    await expect(button(page, t.withdraw.label)).toHaveCount(0);
    await check(page, "60-declined");
  });

  test("section 3.1: withdrawing asks first", async ({ page, api }) => {
    api.at("WAIT_REVIEW", "CREDIT_REVIEW").application.officer_handling = true;
    await page.goto("/apply/status");
    await expect(page.getByText(t.status.officerTitle)).toBeVisible();
    await check(page, "61-status-review");
    await button(page, t.withdraw.label).click();
    await dialog(page).getByRole("button", { name: t.common.cancel }).click();
    expect(api.sent("POST /me/withdraw")).toEqual([]);
    await button(page, t.withdraw.label).click();
    await dialog(page).getByRole("button", { name: t.withdraw.confirm }).click();
    await onStep(page, "/apply/status", t.closed.WITHDRAWN.title);
    await check(page, "62-withdrawn");
  });

  test("ENT-04: a new co-applicant link says that the old one stops working", async ({ page, api }) => {
    api.at("WAIT_COAPPLICANT", "COAPPLICANT_PENDING").application.coapplicant = {
      invited: true,
      consented: true,
      completed: false,
    };
    await page.goto("/apply/status");
    await button(page, t.invite.replace).click();
    await expect(dialog(page)).toContainText(t.invite.replaceBody);
    await dialog(page).getByRole("button", { name: t.invite.replace }).click();
    await expect(page.getByText("/co/q")).toBeVisible();
    await check(page, "63-status-coapplicant");
  });

  test("an expired application says so", async ({ page, api }) => {
    api.at("CLOSED", "EXPIRED");
    await page.goto("/apply/kyc");
    await onStep(page, "/apply/status", t.closed.EXPIRED.title);
  });
});

test.describe("the officer's call", () => {
  test("KYC-08: a dropped call is never rejoined, and a new one starts from the location", async ({ page, api }) => {
    api.at("KYC", "KYC_IN_CALL").application.kyc = { can_join: true, blocked_reason: null };
    await page.goto("/apply/kyc");
    await button(page, t.devices.turnOn).click();
    await button(page, t.devices.join).click();
    await onStep(page, "/apply/kyc", t.kyc.callTitle);
    api.at("KYC", "KYC_QUEUED").application.kyc = { can_join: false, blocked_reason: "WAITING_FOR_OFFICER" };
    await onStep(page, "/apply/kyc", t.kyc.endedTitle);
    await expect(page.getByText(t.kyc.endedBody)).toBeVisible();
    await expect(button(page, t.devices.turnOn)).toHaveCount(0);
    await check(page, "64-kyc-dropped");
    api.at("KYC", "KYC_IN_CALL").application.kyc = { can_join: false, blocked_reason: "LOCATION_NEEDED" };
    await expect(button(page, t.location.share)).toBeVisible();
  });

  test("KYC-02, LOC-02: a location outside India blocks the call and can be read again", async ({ page, api, context }) => {
    await context.setGeolocation({ latitude: 51.5, longitude: -0.12 });
    api.at("KYC", "KYC_IN_CALL").application.kyc = { can_join: false, blocked_reason: "LOCATION_NEEDED" };
    await page.goto("/apply/kyc");
    await button(page, t.location.share).click();
    await expect(page.getByRole("heading", { level: 1, name: t.kyc.blockedTitle })).toBeVisible();
    await expect(page.getByText(t.location.LOCATION_REVIEW.call)).toBeVisible();
    await check(page, "65-kyc-blocked");
    await context.setGeolocation({ latitude: 18.52, longitude: 73.86 });
    await button(page, t.location.again).click();
    await expect(button(page, t.devices.turnOn)).toBeVisible();
  });
});

test.describe("the offer", () => {
  test("OFR-01, journey 2: a lower offer is explained and every key fact is there", async ({ page, api }) => {
    api.at("OFFER", "OFFERED").offerTerms({
      requested_amount_paise: 100000000,
      capacity_paise: 66600000,
      offer_amount_paise: 66600000,
      annual_rate_bps: 1250,
      emi_paise: 1498363,
      final_instalment_paise: 1498342,
      total_interest_paise: 23301759,
      total_payable_paise: 89901759,
      processing_fee_paise: 666000,
      fee_tax_paise: 119880,
      net_disbursed_paise: 65814120,
      apr_bps: 1303,
    });
    const message =
      "This is less than you asked for. It is the most we can offer with the co-applicant's verified income and existing monthly payments.";
    api.offer.explanation = [{ code: "OFFER_LIMITED_BY_CAPACITY", message }];
    await page.goto("/apply/offer");
    const main = page.getByRole("main");
    await expect(main).toContainText("You asked for ₹10,00,000");
    await expect(main).toContainText(message);
    for (const fact of [
      "KFS-4N8R2TQWXZ", "₹6,66,000", "60 months", "12.50%", "₹14,983.63", "₹6,660", "₹1,198.80",
      "13.03%", "₹2,33,017.59", "₹8,99,017.59", "₹6,58,141.20", t.offer.cooling,
      api.application.grievance.email,
    ]) {
      await expect(main).toContainText(fact);
    }
    await page.locator("summary").click();
    await expect(page.getByRole("row")).toHaveCount(61);
    await expect(page.getByRole("link", { name: t.offer.pdf })).toHaveAttribute("href", "/api/v1/me/offer/kfs.pdf");
    await check(page, "66-offer-lower");
  });

  test("OFR-03: an offer that expires while open closes the application", async ({ page, api }) => {
    api.at("OFFER", "OFFERED");
    await page.goto("/apply/offer");
    await expect(button(page, t.offer.understand)).toBeVisible();
    api.fail("POST /me/offer/acknowledge", { status: 409, code: "OFFER_EXPIRED" });
    await button(page, t.offer.understand).click();
    await expect(alert(page)).toContainText(t.errors.OFFER_EXPIRED);
    api.at("CLOSED", "EXPIRED");
    await page.reload();
    await onStep(page, "/apply/status", t.closed.EXPIRED.title);
  });

  test("OFR-08: after the window there is no exit", async ({ page, api }) => {
    api.loan({ exit_quote_paise: null }).at("LOAN", "ACTIVE").offer.accepted_at = "2026-12-26T06:30:00Z";
    await page.goto("/apply/offer");
    await expect(page.getByText(t.offer.windowOver)).toBeVisible();
    await expect(button(page, t.offer.exit)).toHaveCount(0);
    await check(page, "67-loan-active");
  });
});

test.describe("UX-02: loading, error and offline states", () => {
  const screens: [path: string, step: Schemas["NextStep"], state: Schemas["State"], resource: string][] = [
    ["/apply/consent", "CONSENT", "CREATED", "GET /me/consents"],
    ["/apply/interview", "INTERVIEW", "CONSENTED", "GET /me/interviews/current"],
    ["/apply/confirm", "CONFIRM", "CONFIRMING", "GET /me/fields"],
    ["/apply/documents", "DOCUMENTS", "DOCUMENTS", "GET /me/documents"],
    ["/apply/status", "WAIT_REVIEW", "CREDIT_REVIEW", "GET /me/application"],
    ["/apply/kyc", "KYC", "KYC_QUEUED", "GET /me/application"],
    ["/apply/offer", "OFFER", "OFFERED", "GET /me/offer"],
  ];
  for (const [path, step, state, resource] of screens) {
    test(path, async ({ page, api, context }) => {
      api.answered().at(step, state).delay(resource, 700);
      if (step === "KYC") api.application.kyc = { can_join: false, blocked_reason: "WAITING_FOR_OFFICER" };
      api.fail(resource, { status: 500, code: "INTERNAL_ERROR" });
      await page.goto(path);
      await expect(page.getByRole("status").filter({ hasText: t.common.loading })).toBeVisible();
      await expect(alert(page)).toContainText(t.errors.INTERNAL_ERROR);
      await button(page, t.common.retry).click();
      await expect(alert(page)).toHaveCount(0);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(page.getByRole("status").filter({ hasText: /^Loading$/ })).toHaveCount(0);

      await context.setOffline(true);
      await expect(page.getByText(t.common.offlineTitle)).toBeVisible();
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await check(page, `70-offline-${path.split("/").at(-1)}`);
      await context.setOffline(false);
      await expect(page.getByText(t.common.offlineTitle)).toHaveCount(0);
    });
  }

  test("ENT-04: without a session the person is told to open the link again", async ({ page, api }) => {
    api.fail("GET /me/application", { status: 401, code: "UNAUTHENTICATED" }, 99);
    await page.goto("/apply/documents");
    await expect(page.getByText(t.common.signedOutTitle)).toBeVisible();
    await expect(page.getByRole("main")).not.toContainText(api.application.public_ref);
  });

  test("ENT-04: old addresses lead to the current step", async ({ page, api }) => {
    api.answered().at("CONFIRM", "CONFIRMING");
    for (const path of ["/apply/offer", "/apply/kyc", "/apply/documents"]) {
      await page.goto(path);
      await expect(page).toHaveURL("/apply/confirm");
    }
  });
});

test("OFR-09: the page stops asking for the loan once it is there", async ({ page, api }) => {
  api.at("OFFER", "OFFERED");
  await page.goto("/apply/offer");
  await button(page, t.offer.understand).click();
  await button(page, t.offer.accept).click();
  await expect(page.getByText(t.offer.preparing)).toBeVisible();
  api.loan().at("LOAN", "DISBURSED_SIMULATED");
  await expect(page.getByRole("heading", { name: t.offer.disbursedTitle })).toBeVisible();
  await page.waitForTimeout(500); // the last read may still be on its way
  const asked = api.sent("GET /me/offer").length;
  await page.waitForTimeout(5_000); // more than two of the old two-second rounds
  expect(api.sent("GET /me/offer")).toHaveLength(asked);
});

test("UX-01: on a wide screen every step fills one rectangle, and the journey says where you are", async ({ page, api }) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  for (const [step, state, path, stage] of [
    ["CONSENT", "CREATED", "consent", "consent"],
    ["INTERVIEW", "CONSENTED", "interview", "interview"],
    ["CONFIRM", "CONFIRMING", "confirm", "confirm"],
    ["DOCUMENTS", "DOCUMENTS", "documents", "documents"],
    ["WAIT_CHECKS", "CHECKING", "status", "checks"],
    ["KYC", "KYC_QUEUED", "kyc", "kyc"],
    ["OFFER", "OFFERED", "offer", "offer"],
  ] as const) {
    api.answered().at(step, state);
    await page.goto(`/apply/${path}`);
    await expect(page.locator("main section").first()).toBeVisible();
    await expect(page.locator("[aria-current=step]")).toContainText(t.stage[stage]);
    const gaps = await page.evaluate(() => {
      const box = (el: Element) => el.getBoundingClientRect();
      const [header, main] = [document.querySelector("header")!, document.querySelector("main")!].map(box);
      const rail = box(document.querySelector("[aria-current=step]")!.closest("section")!.parentElement!);
      const inner = parseFloat(getComputedStyle(document.querySelector("main")!).paddingRight);
      const cards = [...document.querySelectorAll("main section")].map((el) => box(el).right);
      return {
        left: header!.left - rail.left,
        right: header!.right - main!.right,
        between: main!.left - rail.right,
        // The rightmost card ends where the padding starts (a scrollbar may take some of it).
        empty: main!.right - inner - Math.max(...cards),
      };
    });
    expect({ ...gaps, empty: gaps.empty <= 20 }, path).toEqual({ left: 0, right: 0, between: 8, empty: true });
    expect(await page.locator("header").evaluate((el) => el.getBoundingClientRect().left), "side space").toBe(8);
    await check(page, `60-wide-${path}`);
  }
});
