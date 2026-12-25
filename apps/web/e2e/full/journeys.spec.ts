/** The end-to-end journeys of SDD 16.2, through the real screens. Journey 9 is in ledger.spec.ts. */
import {
  apply,
  claim,
  confirmAnswers,
  expect,
  F1,
  F2,
  F3,
  F4,
  newPerson,
  openAndConsent,
  passAudit,
  passCall,
  python,
  startCall,
  startChat,
  t,
  talk,
  test,
  waitForStep,
} from "./people";

test("journey 1: happy path, F1 in chat, to acceptance and simulated disbursal", async ({
  browser,
  desks,
}) => {
  const applied = await apply(browser, desks.admin, F1);
  const { page } = applied;
  await waitForStep(page, t.next.KYC.title);

  const officer = await desks.officer.newPage();
  await officer.goto("/staff/queue");
  await officer.getByRole("button", { name: /^KYC \(/ }).click();
  await officer.getByRole("link", { name: applied.publicRef }).click();
  await claim(officer, applied.id);
  await startCall(officer, applied);
  await passCall(officer);
  await waitForStep(page, t.next.WAIT_AUDIT.title);
  await passAudit(await desks.auditor.newPage(), applied.id);

  await page.goto("/apply/offer");
  await expect(page.getByText("₹5,00,000", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("₹10,871.21").first()).toBeVisible();
  await expect(page.getByText("11.52%").first()).toBeVisible();
  const accept = page.getByRole("button", { name: t.offer.accept, exact: true });
  await expect(accept).toBeDisabled();
  await page.getByRole("button", { name: t.offer.understand, exact: true }).click();
  await accept.click();
  await expect(page.getByRole("heading", { name: t.offer.disbursedTitle })).toBeVisible();
  await expect(page.getByText(t.offer.disbursedBody)).toBeVisible();
});

test("journey 2: counter-offer, F2 gets 6,66,000 rupees and is told why", async ({
  browser,
  desks,
}) => {
  const applied = await apply(browser, desks.admin, F2);
  await waitForStep(applied.page, t.next.KYC.title);
  const officer = await desks.officer.newPage();
  await claim(officer, applied.id);
  await startCall(officer, applied);
  await passCall(officer);
  await passAudit(await desks.auditor.newPage(), applied.id);
  const { page } = applied;
  await page.goto("/apply/offer");
  await expect(page.getByText("₹6,66,000", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("You asked for ₹10,00,000")).toBeVisible();
  await expect(page.getByText(/It is the most we can offer/)).toBeVisible();
});

test("journey 3: decline, F3 shows why the offer is below the minimum", async ({
  browser,
  desks,
}) => {
  const { id, page } = await apply(browser, desks.admin, F3);
  await page.goto("/apply/status");
  await expect(page.getByText(/the amount we could offer is below our smallest loan/)).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.getByText("grievance@credivision.example").first()).toBeVisible();
  const officer = await desks.officer.newPage();
  await officer.goto(`/staff/cases/${id}`);
  await expect(officer.getByText(/below our smallest loan/).first()).toBeVisible();
});

test("journey 4: referral, F4 goes to credit review, KYC and audit", async ({ browser, desks }) => {
  const applied = await apply(browser, desks.admin, F4);
  await waitForStep(applied.page, t.next.WAIT_REVIEW.title);
  const officer = await desks.officer.newPage();
  await claim(officer, applied.id);
  await officer.getByRole("button", { name: "Approve", exact: true }).click();
  await officer.getByLabel("Credit profile accepted").check();
  await officer.getByLabel("Notes (required)").fill("Steady income, no other loans");
  await officer.getByRole("button", { name: "Confirm approval" }).click();
  await expect(officer.getByRole("link", { name: "Open KYC call" })).toBeVisible();
  await startCall(officer, applied);
  await passCall(officer);
  await passAudit(await desks.auditor.newPage(), applied.id);
  await applied.page.goto("/apply/offer");
  await expect(applied.page.getByText("₹4,00,000", { exact: true }).first()).toBeVisible();
  await expect(applied.page.getByText("14.65%").first()).toBeVisible();
});

test("journey 5: income is corrected from 50,000 to 15,000 before confirmation", async ({
  browser,
  desks,
}) => {
  const created = await desks.admin.post<{ id: string; link: { url: string } }>(
    "/staff/applications",
    {},
  );
  const page = await newPerson(browser);
  await openAndConsent(page, created.link.url);
  await startChat(page);
  await talk(page, F1, { coapplicant_income_monthly_paise: "50 thousand per month" });
  await page.getByRole("button", { name: t.interview.check, exact: true }).click();
  await expect(page.getByText("₹50,000", { exact: true })).toBeVisible();

  await page.getByText(t.confirm.talk, { exact: true }).click();
  await page.getByRole("button", { name: t.interview.useChat, exact: true }).click();
  const box = page.getByRole("textbox", { name: t.interview.answer });
  const send = page.getByRole("button", { name: t.interview.send, exact: true });
  await box.fill("change the monthly income to 15 thousand per month");
  await send.click();
  await expect(page.getByText(/earns ₹15,000 a month. Is that right/)).toBeVisible();
  await box.fill("yes");
  await send.click();
  await confirmAnswers(page);

  const officer = await desks.officer.newPage();
  await officer.goto(`/staff/cases/${created.id}`);
  await expect(officer.getByText("₹15,000", { exact: true }).first()).toBeVisible();
  await expect(officer.getByText("₹50,000", { exact: true })).toHaveCount(0);
  await expect(officer.getByText("50 thousand per month").first()).toBeVisible(); // still in the transcript
});

test("journey 6: a bureau timeout refers the case and never declines it", async ({
  browser,
  desks,
}) => {
  const applied = await apply(browser, desks.admin, { ...F1, scenario: "BUREAU_TIMEOUT" });
  await waitForStep(applied.page, t.next.WAIT_REVIEW.title);
  const officer = await desks.officer.newPage();
  await officer.goto(`/staff/cases/${applied.id}`);
  await expect(officer.getByText(/could not get the co-applicant's credit report/).first()).toBeVisible();
});

test("journey 7: a dropped KYC call needs a completely new session", async ({ browser, desks }) => {
  const applied = await apply(browser, desks.admin, F1);
  await waitForStep(applied.page, t.next.KYC.title);
  const officer = await desks.officer.newPage();
  await claim(officer, applied.id);
  await startCall(officer, applied);
  await officer.getByRole("button", { name: "Call dropped" }).click();
  await expect(officer.getByText("The call was marked dropped.")).toBeVisible();
  await startCall(officer, applied);
  await expect(officer.getByText("Not captured", { exact: true })).toHaveCount(2);
  await passCall(officer);
  const rooms = python(
    `import sys; from sqlalchemy import text; from app.core.db import engine
with engine().connect() as c:
    rows = c.execute(text("SELECT status, room_name FROM kyc_sessions WHERE application_id = :i ORDER BY created_at"), {"i": sys.argv[1]}).all()
print([r[0] for r in rows], len({r[1] for r in rows}))`,
    applied.id,
  );
  expect(rooms.trim()).toBe("['DROPPED', 'PASSED'] 2");
});

test("journey 8: the KYC officer cannot audit the same case", async ({ browser, desks }) => {
  const applied = await apply(browser, desks.admin, F1);
  await waitForStep(applied.page, t.next.KYC.title);
  const officer = await desks.otherOfficer.newPage();
  await claim(officer, applied.id);
  await startCall(officer, applied);
  await passCall(officer);

  await officer.goto(`/staff/audit/${applied.id}`);
  await expect(officer).toHaveURL(/staff\/queue$/); // the officer role has no audit screen
  const role = (value: string) =>
    python(
      `import sys; from sqlalchemy import text; from app.core.db import engine
with engine().begin() as c: c.execute(text("UPDATE staff_users SET role = :r WHERE email = 'officer2@demo.example'"), {"r": sys.argv[1]})`,
      value,
    );
  role("AUDITOR"); // even after a change of role, the person stays the same
  try {
    await officer.goto(`/staff/audit/${applied.id}`);
    await officer.getByRole("button", { name: "Pass and release the offer" }).click();
    await expect(officer.getByText(/another auditor must review it/)).toBeVisible();
  } finally {
    role("OFFICER");
  }
  await passAudit(await desks.auditor.newPage(), applied.id);
});

test("journey 10: an edited audit event is detected", async ({ browser, desks }) => {
  const applied = await apply(browser, desks.admin, F1);
  await waitForStep(applied.page, t.next.KYC.title);
  const officer = await desks.officer.newPage();
  await claim(officer, applied.id);
  await startCall(officer, applied);
  await passCall(officer);
  const auditor = await desks.auditor.newPage();
  await auditor.goto(`/staff/audit/${applied.id}`);
  await expect(auditor.getByText("Verified", { exact: true })).toBeVisible({ timeout: 30_000 });

  const seq = python(
    `import sys; from sqlalchemy import create_engine, text; from app.core.config import get_settings
with create_engine(get_settings().database_admin_url.get_secret_value()).begin() as c:
    print(c.execute(text("""UPDATE audit_events SET payload_json = jsonb_set(payload_json, '{outcome}', '"DECLINE"')
        WHERE application_id = :i AND event_type = 'DECISION_MADE' RETURNING seq"""), {"i": sys.argv[1]}).scalar_one())`,
    applied.id,
  ).trim();
  await auditor.reload();
  await expect(auditor.getByText("Tampered", { exact: true })).toBeVisible();
  await expect(auditor.getByText(`The first bad record is event ${seq}.`)).toBeVisible();
});
