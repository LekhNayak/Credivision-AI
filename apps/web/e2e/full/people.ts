import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { type APIRequestContext, type Browser, expect, type Page, request } from "@playwright/test";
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
