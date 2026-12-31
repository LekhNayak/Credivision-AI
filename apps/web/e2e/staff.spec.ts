import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { ID, mockApi, passedCase } from "./staff-mocks";

const SHOTS = process.env.STAFF_SHOTS;
const PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
  "base64",
);

async function checkScreen(page: Page, name: string) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.target}`)).toEqual([]);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
}

/** The shell scrolls inside itself, so grow the window to see a whole page in one picture. */
const tall = (page: Page, width: number) => page.setViewportSize({ width, height: 2600 });
const uploadCaptures = async (page: Page) => {
  for (const label of ["Or upload: Customer photo", "Or upload: PAN image"]) {
    await page.getByLabel(label).setInputFiles({ name: "a.png", mimeType: "image/png", buffer: PNG });
  }
  await expect(page.getByText("Captured", { exact: true })).toHaveCount(2);
};

test("SEC-01: signing in leads each role to its page, and sign out works", async ({ page }) => {
  const mock = await mockApi(page, { role: null });
  await page.goto("/staff/queue");
  await expect(page).toHaveURL(/\/staff\/login$/);
  await page.getByLabel("Email").fill("officer@demo.example");
  await page.getByLabel("Password").fill("demo-password-1");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/staff\/queue$/);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/staff\/login$/);
  expect(mock.posts.map((p) => p.path)).toEqual(["/staff/login", "/staff/logout"]);
});

for (const [role, wrong, home] of [
  ["AUDITOR", "/staff/admin", /\/staff\/audit$/],
  ["OFFICER", "/staff/audit", /\/staff\/queue$/],
  ["ADMIN", `/staff/cases/${ID}`, /\/staff\/admin$/],
] as const) {
  test(`SEC-01: ${role} is redirected from a page of another role`, async ({ page }) => {
    await mockApi(page, { role });
    await page.goto(wrong);
    await expect(page).toHaveURL(home);
    await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link")).toHaveCount(1);
  });
}

test("OFF-02 to OFF-07: the officer reviews and approves a case", async ({ page }) => {
  const mock = await mockApi(page);
  await page.goto("/staff/queue");
  await expect(page.getByRole("button", { name: "Credit review (1)" })).toBeVisible();
  await page.getByRole("link", { name: "CV-DEMO2345" }).click();
  await page.getByRole("button", { name: "Claim case" }).click();
  await expect(page.getByText("You now hold this case.")).toBeVisible();

  await page.getByRole("button", { name: "“Asha Rao”" }).click();
  await expect(page.locator("[aria-current=true]")).toContainText("My name is Asha Rao");
  await expect(page.getByText("Uncalibrated")).toBeVisible();

  await page.getByRole("button", { name: "Reveal a value" }).click();
  await page.getByRole("button", { name: "Reveal", exact: true }).click();
  await expect(page.getByText("ABCZE1234F")).toBeVisible();
  await page.getByRole("button", { name: "Close" }).first().click();
  await expect(page.getByText("ABCZE1234F")).toHaveCount(0);

  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByText("Choose at least one reason.")).toBeVisible();
  await page.getByLabel("Identity accepted").check();
  await page.getByLabel("Notes (required)").fill("Checked the card");
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByRole("link", { name: "Open KYC call" })).toBeVisible();
  expect(mock.posts.at(-1)?.body).toEqual({
    outcome: "APPROVE",
    reason_codes: ["IDENTITY_ACCEPTED"],
    notes: "Checked the card",
  });
});

test("KYC-09: a call passes only with every item and both captures", async ({ page }) => {
  const mock = await mockApi(page);
  Object.assign(mock.view, { state: "KYC_QUEUED", claimed_by: "Demo Officer", claimed_by_me: true });
  await page.goto(`/staff/cases/${ID}/kyc`);
  await page.getByRole("button", { name: "Start KYC call" }).click();
  await expect(page.getByText("Simulated call")).toBeVisible();
  const pass = page.getByRole("button", { name: "Pass KYC" });
  await expect(pass).toBeDisabled();
  await uploadCaptures(page);
  for (const box of await page.getByRole("checkbox").all()) await box.check();
  await pass.click();
  await expect(page.getByText("waiting for the auditor")).toBeVisible();
  expect(mock.posts.at(-1)?.body).toMatchObject({ outcome: "PASS" });
});

test("KYC-06: failing needs notes and records prompting", async ({ page }) => {
  const mock = await mockApi(page);
  Object.assign(mock.view, { state: "KYC_QUEUED", claimed_by: "Demo Officer", claimed_by_me: true });
  await page.goto(`/staff/cases/${ID}/kyc`);
  await page.getByRole("button", { name: "Start KYC call" }).click();
  await page.getByRole("button", { name: "Fail", exact: true }).click();
  const confirm = page.getByRole("button", { name: "Confirm fail" });
  await expect(confirm).toBeDisabled();
  await page.getByRole("dialog").getByLabel("Notes (required)").fill("Someone read the answers");
  await confirm.click();
  await expect(page.getByText("KYC failed.")).toBeVisible();
  expect(mock.posts.at(-1)?.body).toMatchObject({
    outcome: "FAIL",
    reason_codes: ["PROMPTING_OBSERVED"],
  });
});

test("KYC-08: a dropped call offers a new session", async ({ page }) => {
  const mock = await mockApi(page);
  Object.assign(mock.view, { state: "KYC_QUEUED", claimed_by: "Demo Officer", claimed_by_me: true });
  await page.goto(`/staff/cases/${ID}/kyc`);
  await page.getByRole("button", { name: "Start KYC call" }).click();
  await page.getByRole("button", { name: "Call dropped" }).click();
  await expect(page.getByText("The call was marked dropped.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Start KYC call" })).toBeVisible();
});

test("AUD-03: the auditor passes a case", async ({ page }) => {
  const mock = await mockApi(page, { role: "AUDITOR", view: passedCase() });
  await page.goto("/staff/audit");
  await page.getByRole("link", { name: "CV-DEMO2345" }).click();
  await expect(page.getByText("Verified", { exact: true })).toBeVisible();
  await expect(page.getByText("Built-in fake ledger")).toBeVisible();
  await page.getByRole("button", { name: "Pass and release the offer" }).click();
  await expect(page.getByText("The offer was released")).toBeVisible();
  expect(mock.posts.at(-1)?.body).toMatchObject({ outcome: "PASS" });
});

test("AUD-04: a return needs notes, and tampering is named", async ({ page }) => {
  const mock = await mockApi(page, { role: "AUDITOR", view: passedCase(), chain: "TAMPERED" });
  await page.goto(`/staff/audit/${ID}`);
  await expect(page.getByText("The first bad record is event 4.")).toBeVisible();
  await page.getByRole("button", { name: "Return for a new call" }).click();
  await expect(page.getByText("Add notes to explain the return.")).toBeVisible();
  await page.getByLabel("Notes (required to return)").fill("Too dark");
  await page.getByRole("button", { name: "Return for a new call" }).click();
  await expect(page.getByText("Returned for a new KYC call.")).toBeVisible();
  expect(mock.posts.at(-1)?.body).toMatchObject({ outcome: "RETURN", notes: "Too dark" });
});

test("ENT-01: the admin creates an application and sees the link once", async ({ page }) => {
  await mockApi(page, { role: "ADMIN" });
  await page.goto("/staff/admin");
  await page.getByRole("button", { name: "Create and get link" }).click();
  await expect(page.getByText("demo-token-shown-once")).toBeVisible();
});

for (const width of [1280, 768]) {
  test(`UX-01, UX-03: every staff screen passes axe at ${width} px`, async ({ page }) => {
    test.setTimeout(120_000);
    await tall(page, width);
    const mock = await mockApi(page, { role: null });
    await page.goto("/staff/login");
    await checkScreen(page, `login-${width}`);

    mock.role = "OFFICER";
    await page.goto("/staff/queue");
    await expect(page.getByRole("link", { name: "CV-DEMO2345" })).toBeVisible();
    await checkScreen(page, `queue-${width}`);
    await page.goto(`/staff/cases/${ID}`);
    await page.getByRole("button", { name: "Claim case" }).click();
    await expect(page.getByText("You now hold this case.")).toBeVisible();
    await checkScreen(page, `case-${width}`);
    await page.getByRole("button", { name: "Approve", exact: true }).click();
    await checkScreen(page, `case-dialog-${width}`);

    mock.view.state = "KYC_QUEUED";
    await page.goto(`/staff/cases/${ID}/kyc`);
    await page.getByRole("button", { name: "Start KYC call" }).click();
    await uploadCaptures(page);
    await checkScreen(page, `kyc-${width}`);

    mock.role = "AUDITOR";
    mock.view = passedCase();
    mock.session = null;
    await page.goto("/staff/audit");
    await expect(page.getByRole("link", { name: "CV-DEMO2345" })).toBeVisible();
    await checkScreen(page, `audit-queue-${width}`);
    await page.goto(`/staff/audit/${ID}`);
    await expect(page.getByText("Verified", { exact: true })).toBeVisible();
    await checkScreen(page, `audit-${width}`);

    mock.role = "ADMIN";
    await page.goto("/staff/admin");
    await page.getByRole("button", { name: "Create and get link" }).click();
    await expect(page.getByText("demo-token-shown-once")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Ledger queue" })).toBeVisible();
    await checkScreen(page, `admin-${width}`);
  });
}

test("SEC-01: an expired session goes back to sign in", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const mock = await mockApi(page, { role: "ADMIN" });
  await page.goto("/staff/admin");
  await expect(page.getByRole("heading", { name: "Ledger queue" })).toBeVisible();
  mock.role = null;
  await page.getByRole("button", { name: "Create and get link" }).click();
  await expect(page).toHaveURL(/\/staff\/login$/);
  expect(errors).toEqual([]);
});

test("OFF-01: a lost claim shows who holds the case", async ({ page }) => {
  const mock = await mockApi(page);
  await page.goto(`/staff/cases/${ID}`);
  const claim = page.getByRole("button", { name: "Claim case" });
  await expect(claim).toBeEnabled();
  mock.view.claimed_by = "Officer Khan";
  await claim.click();
  await expect(page.getByText("Officer Khan is working on this case.")).toBeVisible();
  await expect(claim).toBeDisabled();
});

test("AUD-03: a case already decided elsewhere stops offering a decision", async ({ page }) => {
  const mock = await mockApi(page, { role: "AUDITOR", view: passedCase() });
  await page.goto(`/staff/audit/${ID}`);
  const pass = page.getByRole("button", { name: "Pass and release the offer" });
  await expect(pass).toBeVisible();
  mock.view.state = "OFFERED";
  await pass.click();
  await expect(page.getByText("This case is not waiting for an audit.")).toBeVisible();
  await expect(pass).toHaveCount(0);
});

test("OFF-01: Back from a case returns to the same queue", async ({ page }) => {
  await mockApi(page);
  await page.goto("/staff/queue");
  const kyc = page.getByRole("button", { name: "KYC (0)", exact: true });
  await kyc.click();
  await page.goto(`/staff/cases/${ID}`);
  await expect(page.getByRole("heading", { name: "Case CV-DEMO2345" })).toBeVisible();
  await page.goBack();
  await expect(kyc).toHaveAttribute("aria-pressed", "true");
});

test("a message is scrolled into view when its button is far down the page", async ({ page }) => {
  await mockApi(page, { role: "ADMIN" });
  await page.setViewportSize({ width: 768, height: 500 });
  await page.goto("/staff/admin");
  await page.getByRole("button", { name: "Retry failed ledger items" }).click();
  await expect(page.getByText("Failed ledger items were queued again.")).toBeInViewport();
});

test("KYC-08: an officer who does not lead the call sees why dropping it was refused", async ({
  page,
}) => {
  const mock = await mockApi(page);
  Object.assign(mock.view, { state: "KYC_QUEUED", claimed_by: "Demo Officer", claimed_by_me: true });
  await page.goto(`/staff/cases/${ID}/kyc`);
  await page.getByRole("button", { name: "Start KYC call" }).click();
  await expect(page.getByText("Simulated call")).toBeVisible();
  mock.session!.livekit = null;
  await expect(page.getByText("leads this call.")).toBeVisible();
  await page.route("**/complete", (route) =>
    route.fulfill({
      status: 409,
      json: { error: { code: "CONFLICT", message: "This call has already ended." } },
    }),
  );
  await page.getByRole("button", { name: "Call dropped" }).click();
  const checklist = page.getByRole("region", { name: "Checklist and outcome" });
  await expect(checklist.getByText("This call has already ended.")).toBeInViewport();
});

test("UX-01: long unbroken notes stay inside the page at 768 px", async ({ page }) => {
  const view = passedCase();
  view.reviews[0]!.notes = "x".repeat(300);
  await mockApi(page, { role: "AUDITOR", view });
  await page.setViewportSize({ width: 768, height: 900 });
  await page.goto(`/staff/audit/${ID}`);
  await expect(page.getByText("x".repeat(300))).toBeVisible();
  const overflow = () => page.locator("main").evaluate((m) => m.scrollWidth - m.clientWidth);
  expect(await overflow()).toBeLessThanOrEqual(0);
});

/** What browser translation does: each text node is swapped for <font> elements (SC: translated pages). */
function translateText() {
  const wrap = () => {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const found: Text[] = [];
    while (walker.nextNode()) {
      const node = walker.currentNode as Text;
      if (node.data.trim() && !node.parentElement?.closest("font, script, style, textarea")) {
        found.push(node);
      }
    }
    for (const node of found) {
      const outer = document.createElement("font");
      outer.appendChild(document.createElement("font")).textContent = node.data;
      node.replaceWith(outer);
    }
  };
  wrap();
  new MutationObserver(wrap).observe(document.body, {
    childList: true,
    subtree: true,
    characterData: true,
  });
}

/** Translates once the page has drawn, as a browser does. */
async function translated(page: Page, path: string, ready: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { name: ready }).first()).toBeVisible();
  await page.evaluate(translateText);
  await expect(page.locator("main font").first()).toBeAttached();
}

test("a translated page neither crashes nor keeps old text", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const mock = await mockApi(page);
  const second = "66666666-6666-4666-8666-666666666666";
  mock.view.transcript.push({ ...mock.view.transcript[0]!, id: second, seq: 2, text: "Five lakh." });
  mock.view.fields.at(-1)!.source_turn_id = second;
  await translated(page, `/staff/cases/${ID}`, "Case CV-DEMO2345");
  await page.getByRole("button", { name: "Claim case" }).click();
  await expect(page.getByText("Claimed by you")).toBeVisible();
  await page.getByRole("button", { name: "“Asha Rao”" }).click();
  await page.getByRole("button", { name: "“five lakh”" }).click();
  await expect(page.getByText("(selected source)")).toHaveCount(1);

  mock.view.state = "KYC_QUEUED";
  await translated(page, `/staff/cases/${ID}/kyc`, "KYC call, case CV-DEMO2345");
  await page.getByRole("button", { name: "Start KYC call" }).click();
  await expect(page.getByText("Before passing: 10 checklist items")).toBeVisible();
  await page.getByRole("checkbox").first().check();
  await expect(page.getByText("Before passing: 9 checklist items")).toBeVisible();
  await uploadCaptures(page);

  mock.role = "AUDITOR";
  mock.view = passedCase();
  mock.session = null;
  mock.chain = "PENDING";
  await translated(page, `/staff/audit/${ID}`, "Audit case CV-DEMO2345");
  await expect(page.getByText("Pending", { exact: true })).toBeVisible();
  mock.chain = "VERIFIED";
  await page.getByRole("button", { name: "Verify again" }).click();
  await expect(page.getByText("Verified", { exact: true })).toBeVisible();
  await expect(page.getByText("Pending", { exact: true })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("UX-01: the content has the same side edges as the bar above it", async ({ page }) => {
  await mockApi(page);
  for (const width of [1280, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(`/staff/cases/${ID}`);
    const timeline = page.getByRole("region", { name: "Timeline" });
    await expect(timeline).toBeVisible();
    const [bar, card] = await Promise.all([
      page.getByRole("navigation", { name: "Breadcrumb" }).boundingBox(),
      timeline.boundingBox(),
    ]);
    expect(card!.x).toBe(bar!.x);
    expect(bar!.x + bar!.width - card!.x - card!.width).toBeLessThanOrEqual(16); // a scrollbar
  }
});
