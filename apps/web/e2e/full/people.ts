import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import {
  type APIRequestContext,
  test as base,
  type Browser,
  type BrowserContext,
  expect,
  type Page,
  request,
} from "@playwright/test";
import en from "../../messages/en.json" with { type: "json" };

export const t = en;
const ROOT = path.resolve(import.meta.dirname, "../../../..");
const APPLICANT_VIEW = { width: 360, height: 760 };

/** What a person says, by field. Rupees and months are spoken, as in a real answer. */
export type Case = {
  scenario: string;
  requested: string;
  courseCost: string;
  courseCostRupees: number;
  tenure: string;
  income: string;
  obligations: string;
};
export const F1: Case = {
  scenario: "F1",
  requested: "5 lakh",
  courseCost: "8 lakh",
  courseCostRupees: 800_000,
  tenure: "5 years",
  income: "60 thousand per month",
  obligations: "5 thousand",
};

export const F2: Case = {
  scenario: "F2",
  requested: "10 lakh",
  courseCost: "12 lakh",
  courseCostRupees: 1_200_000,
  tenure: "5 years",
  income: "50 thousand per month",
  obligations: "10 thousand",
};
export const F3: Case = {
  scenario: "F3",
  requested: "3 lakh",
  courseCost: "4 lakh",
  courseCostRupees: 400_000,
  tenure: "3 years",
  income: "20 thousand per month",
  obligations: "9 thousand",
};
export const F4: Case = {
  scenario: "F4",
  requested: "4 lakh",
  courseCost: "6 lakh",
  courseCostRupees: 600_000,
  tenure: "4 years",
  income: "80 thousand per month",
  obligations: "0",
};

const PERSON = {
  name: "Asha Rao",
  dob: "2004-05-14",
  pan: "ABCZE1234F",
  institution: "Sahyadri Institute of Technology",
  course: "M.Tech Computer Science",
};
const PARENT = { name: "Ravi Rao", dob: "1972-03-09", pan: "ABCZR5678K" };

function env(name: string): string {
  const line = readFileSync(path.join(ROOT, ".env"), "utf-8")
    .split(/\r?\n/)
    .find((l) => l.startsWith(`${name}=`));
  if (!line) throw new Error(`${name} is not in .env. Run make setup.`);
  return line.slice(name.length + 1);
}

/** Fictional documents from the project's own generator. */
export function documents(who: typeof PERSON | typeof PARENT, feeRupees?: number): string {
  const out = mkdtempSync(path.join(tmpdir(), "cv-docs-"));
  const args = ["run", "python", "-m", "app.verification.synthetic", "--name", who.name];
  args.push("--dob", who.dob, "--pan", who.pan, "--out", out);
  if ("institution" in who) {
    args.push("--institution", who.institution, "--course", who.course, "--fee", String(feeRupees));
  }
  execFileSync("uv", args, { cwd: path.join(ROOT, "apps/api"), stdio: "pipe" });
  return out;
}

// --- Staff through the API -------------------------------------------------------------------

export class Staff {
  private constructor(
    private api: APIRequestContext,
    private headers: Record<string, string>,
  ) {}

  static async signIn(email: string): Promise<Staff> {
    const api = await request.newContext({ baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3100" });
    const response = await api.post("/api/v1/staff/login", {
      data: { email, password: env("SEED_STAFF_PASSWORD") },
    });
    expect(response.status(), await response.text()).toBe(200);
    // Browsers send Secure cookies to localhost. Playwright's request client doesn't.
    const cookies = response
      .headersArray()
      .filter((h) => h.name.toLowerCase() === "set-cookie")
      .map((h) => h.value.split(";")[0]!);
    const csrf = cookies.find((c) => c.startsWith("cv_staff_csrf="))!.split("=")[1]!;
    return new Staff(api, { cookie: cookies.join("; "), "x-csrf-token": csrf });
  }

  async post<T>(url: string, data: unknown = {}, status = [200, 201]): Promise<T> {
    const response = await this.api.post(`/api/v1${url}`, {
      data,
      headers: { ...this.headers, "idempotency-key": crypto.randomUUID() },
    });
    expect(status, `${url}: ${await response.text()}`).toContain(response.status());
    return (await response.json()) as T;
  }

  async get<T>(url: string): Promise<T> {
    const response = await this.api.get(`/api/v1${url}`, { headers: this.headers });
    expect(response.status(), await response.text()).toBe(200);
    return (await response.json()) as T;
  }
}

// --- People in the browser -------------------------------------------------------------------

export async function newPerson(browser: Browser): Promise<Page> {
  const context = await browser.newContext({ viewport: APPLICANT_VIEW });
  return context.newPage();
}

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

async function heading(page: Page, name: string) {
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
}

async function agreeToAll(page: Page) {
  await expect(page.getByRole("radio", { name: t.consent.agree }).first()).toBeVisible();
  for (const yes of await page.getByRole("radio", { name: t.consent.agree, exact: true }).all()) {
    await yes.check();
  }
  await button(page, t.consent.save).click();
}

async function contact(page: Page, phone: string, email: string, pan: string) {
  await page.getByLabel(t.contact.phone.label).fill(phone);
  await page.getByLabel(t.contact.email.label).fill(email);
  await page.getByLabel(t.contact.pan.label).fill(pan);
  await button(page, t.contact.save).click();
  await expect(page.getByText(`******${pan.slice(-4)}`)).toBeVisible();
}

async function upload(page: Page, choose: string, file: string) {
  const chooser = page.waitForEvent("filechooser");
  await button(page, choose).click();
  await (await chooser).setFiles(file);
}

type Interview = { current_field: string | null; reply_key: string; status: string };

async function interview(page: Page): Promise<Interview> {
  return page.evaluate(async () => {
    const response = await fetch("/api/v1/me/interviews/current", {
      headers: { "X-Session-Role": "APPLICANT" },
    });
    return response.json();
  });
}

/** Answers questions in the chat until the interview is over. */
export async function talk(page: Page, given: Case, change: Record<string, string> = {}) {
  const answers: Record<string, string> = {
    applicant_name: PERSON.name,
    applicant_dob: "14 May 2004",
    course_name: PERSON.course,
    institution_name: PERSON.institution,
    course_duration_months: "24 months",
    course_cost_paise: given.courseCost,
    requested_amount_paise: given.requested,
    tenure_months: given.tenure,
    coapplicant_name: PARENT.name,
    coapplicant_relation: "my father",
    coapplicant_employment: "salaried",
    coapplicant_income_monthly_paise: given.income,
    coapplicant_obligations_monthly_paise: given.obligations,
    ...change,
  };
  const box = page.getByRole("textbox", { name: t.interview.answer });
  for (let turn = 0; turn < 30; turn++) {
    const now = await interview(page);
    if (now.status !== "ACTIVE") return;
    const answer = now.reply_key.startsWith("readback.") ? "yes" : answers[now.current_field ?? ""];
    if (!answer) throw new Error(`No answer for ${JSON.stringify(now)}`);
    await box.fill(answer);
    const replied = page.waitForResponse((r) => r.url().includes("/turns"));
    await button(page, t.interview.send).click();
    expect((await replied).status()).toBe(200);
  }
  throw new Error("The interview did not end");
}

export async function openAndConsent(page: Page, link: string) {
  await page.goto(link);
  await expect(page).toHaveURL("/apply/consent");
  await agreeToAll(page);
  await heading(page, t.interview.title);
}

export async function startChat(page: Page) {
  await button(page, t.interview.useChat).click();
  await button(page, t.location.share).click();
  await expect(page.getByRole("textbox", { name: t.interview.answer })).toBeVisible();
}

export async function confirmAnswers(page: Page) {
  await button(page, t.interview.check).click();
  await heading(page, t.confirm.title);
  for (const tick of await page.getByRole("checkbox").all()) await tick.check();
  await button(page, t.confirm.submit).click();
  await heading(page, t.documents.title);
}

export async function sendDocuments(page: Page, given: Case) {
  const folder = documents(PERSON, given.courseCostRupees);
  await contact(page, "9000000001", "asha@demo.example", PERSON.pan);
  await upload(page, t.documents.PAN_CARD.choose, path.join(folder, "pan-card.png"));
  await expect(button(page, t.documents.PAN_CARD.replace)).toBeVisible();
  await upload(page, t.documents.ADMISSION_LETTER.choose, path.join(folder, "admission-letter.pdf"));
  await expect(button(page, t.documents.ADMISSION_LETTER.replace)).toBeVisible();
  await upload(page, t.documents.camera.file, path.join(folder, "selfie.png"));
  await expect(page.getByText(t.documents.accepted, { exact: true })).toHaveCount(3);
  await button(page, t.documents.submit).click();
  await heading(page, t.status.title);
}

export async function inviteCoapplicant(page: Page): Promise<string> {
  await button(page, t.invite.create).click();
  await button(page, t.invite.copy).click();
  return page.evaluate(() => navigator.clipboard.readText());
}

export async function coapplicantTasks(page: Page, link: string) {
  const folder = documents(PARENT);
  await page.goto(link);
  await expect(page).toHaveURL("/co/consent");
  await heading(page, t.co.title);
  await agreeToAll(page);
  await heading(page, t.co.tasksTitle);
  await contact(page, "9000000002", "ravi@demo.example", PARENT.pan);
  await upload(page, t.documents.PAN_CARD.choose, path.join(folder, "pan-card.png"));
  await expect(button(page, t.documents.PAN_CARD.replace)).toBeVisible();
  await button(page, t.co.approve).click();
  await heading(page, t.co.doneTitle);
}

export type Applied = { id: string; publicRef: string; page: Page };

/** Everything the applicant and the co-applicant do before the checks. */
export async function apply(browser: Browser, admin: Staff, given: Case): Promise<Applied> {
  const created = await admin.post<{ id: string; public_ref: string; link: { url: string } }>(
    "/staff/applications",
    { scenario_id: given.scenario },
  );
  const page = await newPerson(browser);
  await openAndConsent(page, created.link.url);
  await startChat(page);
  await talk(page, given);
  await confirmAnswers(page);
  await sendDocuments(page, given);
  const other = await newPerson(browser);
  await coapplicantTasks(other, await inviteCoapplicant(page));
  await other.context().close();
  return { id: created.id, publicRef: created.public_ref, page };
}

/** Waits on the status page until the worker has moved the case to a step. */
export async function waitForStep(page: Page, title: string) {
  await page.goto("/apply/status");
  await expect(page.getByRole("heading", { name: title })).toBeVisible({ timeout: 30_000 });
}

// --- The officer's call ----------------------------------------------------------------------

export async function claim(officer: Page, id: string) {
  await officer.goto(`/staff/cases/${id}`);
  await button(officer, "Claim case").click();
  await expect(officer.getByText("You now hold this case.")).toBeVisible();
}

/** The officer starts, the applicant shares a fresh location, turns on the camera and joins. */
export async function startCall(officer: Page, applied: Applied) {
  await officer.goto(`/staff/cases/${applied.id}/kyc`);
  await button(officer, "Start KYC call").click();
  await expect(officer.getByText("Waiting for the applicant to join.")).toBeVisible();
  const { page } = applied;
  await page.goto("/apply/kyc");
  await button(page, t.location.share).click();
  await button(page, t.devices.turnOn).click();
  await button(page, t.devices.join).click();
  await heading(page, t.kyc.callTitle);
  await expect(officer.getByText("The applicant has joined.")).toBeVisible();
}

export async function passCall(officer: Page) {
  const folder = documents(PERSON, 800_000);
  await officer.getByLabel("Or upload: Customer photo").setInputFiles(path.join(folder, "selfie.png"));
  await expect(officer.getByText("Captured", { exact: true })).toHaveCount(1);
  await officer.getByLabel("Or upload: PAN image").setInputFiles(path.join(folder, "pan-card.png"));
  await expect(officer.getByText("Captured", { exact: true })).toHaveCount(2);
  // KYC-05: the results are help for the officer, and are labelled as uncalibrated.
  const help = officer.getByRole("region", { name: "Assistance" });
  await expect(help.getByText("They never pass or fail anyone.")).toBeVisible();
  await expect(help.getByText("Uncalibrated")).toHaveCount(2);
  for (const box of await officer.getByRole("checkbox").all()) await box.check();
  await button(officer, "Pass KYC").click();
  await expect(officer.getByText("The case is waiting for the auditor.")).toBeVisible();
}

export async function passAudit(auditor: Page, id: string) {
  await auditor.goto(`/staff/audit/${id}`);
  await button(auditor, "Pass and release the offer").click();
  await expect(auditor.getByText("The offer was released to the applicant.")).toBeVisible();
}

// --- Fixtures --------------------------------------------------------------------------------

type Desks = {
  admin: Staff;
  officer: BrowserContext;
  otherOfficer: BrowserContext;
  auditor: BrowserContext;
};

async function signIn(browser: Browser, email: string, home: RegExp): Promise<BrowserContext> {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  await page.goto("/staff/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(env("SEED_STAFF_PASSWORD"));
  await button(page, "Sign in").click();
  await expect(page).toHaveURL(home);
  await page.close();
  return context;
}

/** Staff sign in once for each Playwright worker, because sign-in is rate-limited (SEC-06). */
export const test = base.extend<object, { desks: Desks }>({
  desks: [
    async ({ browser }, use) => {
      const desks = {
        admin: await Staff.signIn("admin@demo.example"),
        officer: await signIn(browser, "officer@demo.example", /staff\/queue$/),
        otherOfficer: await signIn(browser, "officer2@demo.example", /staff\/queue$/),
        auditor: await signIn(browser, "auditor@demo.example", /staff\/audit$/),
      };
      await use(desks);
      for (const desk of [desks.officer, desks.otherOfficer, desks.auditor]) await desk.close();
    },
    { scope: "worker" },
  ],
});
export { expect };

/** Runs a few lines of Python in the API project, for example to act as a database intruder. */
export function python(code: string, ...args: string[]): string {
  return execFileSync("uv", ["run", "python", "-c", code, ...args], {
    cwd: path.join(ROOT, "apps/api"),
    encoding: "utf-8",
  });
}
