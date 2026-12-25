import type { Page, Route } from "@playwright/test";
import type { components } from "../lib/api/schema";

/** A small stand-in for the API. Every body has a generated type, so a contract change that
 * matters to these screens stops the tests from compiling. */
export type Schemas = components["schemas"];
type Purpose = Schemas["Purpose"];
type Field = Schemas["FieldView"];

const NOW = "2026-12-26T06:30:00Z";
const LATER = "2026-12-31T18:29:59Z";
const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;

const APPLICANT: Purpose[] = [
  "DATA_PROCESSING",
  "AI_INTERVIEW",
  "VIDEO_RECORDING",
  "LOCATION",
  "FACE_CHECK",
];
const COAPPLICANT: Purpose[] = ["DATA_PROCESSING", "BUREAU_CHECK", "ACCOUNT_AGGREGATOR"];
export const GRIEVANCE: Schemas["GrievanceContact"] = {
  name: "Grievance Desk (fictional)",
  email: "grievance@credivision.example",
  phone: "1800-000-0000",
};

/** Three of the real questions stand for all 13. */
const QUESTIONS: Record<Schemas["Language"], string[]> = {
  "en-IN": [
    "Hello! You are speaking with an AI assistant, not a person. What is your full name, as written on your ID?",
    "How much loan would you like to apply for?",
    "You would like to apply for ₹5,00,000. Is that right?",
    "Thank you, that was the last question.",
  ],
  "hi-IN": [
    "नमस्ते! आप एक एआई सहायक से बात कर रहे हैं, किसी इंसान से नहीं। आपका पूरा नाम क्या है, जैसा आपके पहचान पत्र पर लिखा है?",
    "आपको कितने रुपये का लोन चाहिए?",
    "आपको ₹5,00,000 का लोन चाहिए। क्या यह सही है?",
    "धन्यवाद, यह आख़िरी सवाल था।",
  ],
  "mr-IN": [
    "नमस्कार! तुम्ही एका एआय सहायकाशी बोलत आहात, माणसाशी नाही. तुमचं पूर्ण नाव काय आहे, ओळखपत्रावर आहे तसं?",
    "तुम्हाला किती रुपयांचं कर्ज हवं आहे?",
    "तुम्हाला ₹5,00,000 कर्ज हवं आहे. बरोबर आहे का?",
    "धन्यवाद, हा शेवटचा प्रश्न होता.",
  ],
};

const RULES: Pick<Field, "key" | "type" | "critical" | "min" | "max" | "options">[] = [
  { key: "applicant_name", type: "string", critical: true, min: 2, max: 100, options: null },
  { key: "applicant_dob", type: "date", critical: true, min: null, max: null, options: null },
  { key: "course_name", type: "string", critical: false, min: 2, max: 150, options: null },
  { key: "institution_name", type: "string", critical: false, min: 2, max: 150, options: null },
  { key: "course_duration_months", type: "integer", critical: false, min: 1, max: 72, options: null },
  { key: "course_cost_paise", type: "integer", critical: true, min: 1, max: null, options: null },
  { key: "requested_amount_paise", type: "integer", critical: true, min: 10000000, max: 200000000, options: null },
  { key: "tenure_months", type: "integer", critical: true, min: 12, max: 120, options: null },
  { key: "coapplicant_name", type: "string", critical: true, min: 2, max: 100, options: null },
  { key: "coapplicant_relation", type: "enum", critical: false, min: null, max: null, options: ["PARENT", "SPOUSE", "SIBLING", "GUARDIAN", "OTHER"] },
  { key: "coapplicant_employment", type: "enum", critical: false, min: null, max: null, options: ["SALARIED", "SELF_EMPLOYED", "RETIRED", "OTHER"] },
  { key: "coapplicant_income_monthly_paise", type: "integer", critical: true, min: 0, max: null, options: null },
  { key: "coapplicant_obligations_monthly_paise", type: "integer", critical: true, min: 0, max: null, options: null },
];
/** Case F1 in SDD 10.7. */
export const ANSWERS: Record<string, [value: string | number, quote: string]> = {
  applicant_name: ["Asha Rao", "मेरा नाम Asha Rao है"],
  applicant_dob: ["2004-05-14", "14 May 2004"],
  course_name: ["M.Tech Computer Science", "M.Tech Computer Science"],
  institution_name: ["Sahyadri Institute of Technology", "Sahyadri Institute of Technology"],
  course_duration_months: [24, "two years"],
  course_cost_paise: [80000000, "आठ लाख"],
  requested_amount_paise: [50000000, "पाँच लाख"],
  tenure_months: [60, "5 years"],
  coapplicant_name: ["Ravi Rao", "my father, Ravi Rao"],
  coapplicant_relation: ["PARENT", "my father"],
  coapplicant_employment: ["SALARIED", "he has a job"],
  coapplicant_income_monthly_paise: [6000000, "साठ हज़ार"],
  coapplicant_obligations_monthly_paise: [500000, "पाँच हज़ार"],
};
export const CRITICAL = RULES.filter((rule) => rule.critical).map((rule) => rule.key);

export function terms(over: Partial<Schemas["Terms"]> = {}): Schemas["Terms"] {
  return {
    requested_amount_paise: 50000000,
    capacity_paise: 114900000,
    offer_amount_paise: 50000000,
    annual_rate_bps: 1100,
    tenure_months: 60,
    emi_paise: 1087121,
    final_instalment_paise: 1087131,
    total_interest_paise: 15227270,
    total_payable_paise: 65227270,
    processing_fee_paise: 500000,
    fee_tax_paise: 90000,
    net_disbursed_paise: 49410000,
    apr_bps: 1152,
    ...over,
  };
}

/** Good enough to look at. The exact figures are tested in the API. */
function schedule({ offer_amount_paise, annual_rate_bps, emi_paise, tenure_months }: Schemas["Terms"]) {
  const rows: Schemas["Instalment"][] = [];
  let opening = offer_amount_paise;
  for (let number = 1; number <= tenure_months; number++) {
    const interest = Math.round((opening * annual_rate_bps) / 120000);
    const principal = number === tenure_months ? opening : emi_paise - interest;
    const closing = opening - principal;
    rows.push({
      number,
      opening_paise: opening,
      instalment_paise: principal + interest,
      principal_paise: principal,
      interest_paise: interest,
      closing_paise: closing,
    });
    opening = closing;
  }
  return rows;
}

export type Failure = { status: number; code: string; details?: Record<string, unknown> };
export type Call = { name: string; body: unknown; key: string | null; role: string | null };

export class MockApi {
  application: Schemas["ApplicationView"];
  consents: Schemas["ConsentList"];
  interview: Schemas["InterviewView"] | null = null;
  fields: Field[];
  documents: Schemas["DocumentView"][] = [];
  offer: Schemas["OfferView"];
  calls: Call[] = [];
  /** What the next upload of any kind gets. Null means accepted. */
  rejectNext: string | null = null;
  simulatedVideo = true;
  private question = 0;
  private failures = new Map<string, { failure: Failure | "offline"; left: number }>();
  private delays = new Map<string, number>();
  private readonly turns = new Map<string, Schemas["TurnResponse"]>();

  constructor(readonly role: Schemas["PersonRole"] = "APPLICANT") {
    const applicant = role === "APPLICANT";
    this.application = {
      public_ref: "CV-7KQ2M9XA",
      product_code: "EDUCATION",
      language: "en-IN",
      role,
      state: applicant ? "CREATED" : "COAPPLICANT_PENDING",
      next_step: "CONSENT",
      officer_handling: false,
      demo_location_override: false,
      contact: null,
      interview: null,
      coapplicant: applicant ? { invited: false, consented: false, completed: false } : null,
      coapplicant_tasks: applicant
        ? null
        : { contact: false, pan_document: false, income_link: false },
      kyc: null,
      decline_reasons: [],
      grievance: GRIEVANCE,
    };
    this.consents = {
      text_version: "2026-12-26",
      purposes: applicant ? APPLICANT : COAPPLICANT,
      required: ["DATA_PROCESSING"],
      items: [],
    };
    this.fields = RULES.map((rule) => ({
      ...rule,
      status: "MISSING",
      value: null,
      source: null,
      source_turn_id: null,
      evidence_quote: null,
      confidence: null,
      version: 0,
    }));
    const t = terms();
    this.offer = {
      kfs: {
        proposal_no: "KFS-4N8R2TQWXZ",
        language: "en-IN",
        issued_at: NOW,
        valid_until: LATER,
        lender_name: "Credivision Demo Lender (fictional)",
        borrower_name: "Asha Rao",
        coapplicant_name: "Ravi Rao",
        terms: t,
        schedule: schedule(t),
        cooling_off_days: 3,
        grievance: GRIEVANCE,
        simulated: true,
      },
      explanation: [],
      acknowledged_at: null,
      accepted_at: null,
      loan: null,
    };
  }

  // --- Set-up helpers ------------------------------------------------------------------------

  /** Jump to a step, with everything before it done. */
  at(step: Schemas["NextStep"], state: Schemas["State"]): this {
    this.application.next_step = step;
    this.application.state = state;
    if (step !== "CONSENT" && !this.consents.items.length) this.consent({});
    return this;
  }
  consent(answers: Partial<Record<Purpose, boolean>>): this {
    this.consents.items = this.consents.purposes.map((purpose, index) => ({
      id: uuid(100 + index),
      purpose,
      granted: answers[purpose] ?? true,
      text_version: "2026-12-26",
      language: this.application.language,
      created_at: NOW,
      withdrawn_at: null,
    }));
    return this;
  }
  answered(): this {
    this.fields = this.fields.map((field) => {
      const [value, quote] = ANSWERS[field.key]!;
      return { ...field, value, evidence_quote: quote, source: "INTERVIEW", status: "CANDIDATE", confidence: 0.95, version: 1 };
    });
    return this;
  }
  offerTerms(over: Partial<Schemas["Terms"]>): this {
    const t = terms(over);
    this.offer.kfs = { ...this.offer.kfs, terms: t, schedule: schedule(t) };
    return this;
  }
  loan(over: Partial<Schemas["LoanView"]> = {}): this {
    this.offer.loan = {
      disbursed_at: NOW,
      cooling_off_until: LATER,
      exited_at: null,
      exit_amount_paise: null,
      exit_quote_paise: 50000000,
      simulated: true,
      ...over,
    };
    return this;
  }
  contact(): this {
    this.application.contact = {
      phone_masked: "******3210",
      email_masked: "a***@mail.example",
      pan_masked: "******234F",
    };
    return this;
  }

  /** `name` is a method and a path without /api/v1, such as "POST /me/consents". */
  fail(name: string, failure: Failure | "offline", times = 1): this {
    this.failures.set(name, { failure, left: times });
    return this;
  }
  delay(name: string, ms: number): this {
    this.delays.set(name, ms);
    return this;
  }
  sent(name: string): Call[] {
    return this.calls.filter((call) => call.name === name);
  }

  // --- The endpoints -------------------------------------------------------------------------

  async install(page: Page): Promise<void> {
    await page.route("**/api/v1/**", (route) => this.handle(route));
  }

  private async handle(route: Route): Promise<void> {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace("/api/v1", "");
    const generic = path.replace(/[0-9a-f]{8}-[0-9a-f-]{27}/g, "{id}");
    const name = `${request.method()} ${generic}`;
    const headers = request.headers();
    const form = headers["content-type"]?.startsWith("multipart/");
    const body: unknown = form ? request.postDataBuffer()?.toString("latin1") : request.postDataJSON();
    const key = headers["idempotency-key"] ?? null;
    this.calls.push({ name, body, key, role: headers["x-session-role"] ?? null });

    const delay = this.delays.get(name);
    if (delay) await new Promise((resolve) => setTimeout(resolve, delay));
    const planned = this.failures.get(name);
    if (planned && planned.left-- > 0) {
      if (planned.failure === "offline") return route.abort("internetdisconnected");
      return this.refuse(route, planned.failure);
    }
    if (request.method() === "POST" && !key) {
      return this.refuse(route, { status: 422, code: "VALIDATION_ERROR" });
    }
    const result = this.answer(name, path, body as Record<string, unknown>);
    if ("code" in result) return this.refuse(route, result as Failure);
    await route.fulfill({ status: request.method() === "POST" ? 201 : 200, json: result });
  }

  private refuse(route: Route, { status, code, details = {} }: Failure): Promise<void> {
    const body: Schemas["ErrorResponse"] = {
      error: { code, message: `Mock ${code}`, request_id: "req_mock", details },
    };
    return route.fulfill({ status, json: body });
  }

  private answer(name: string, path: string, body: Record<string, unknown>): object | Failure {
    const app = this.application;
    switch (name) {
      case "POST /links/exchange": {
        const next = app.role === "APPLICANT" ? "/apply/consent" : "/co/consent";
        return { role: app.role, next_path: next } satisfies Schemas["SessionInfo"];
      }
      case "GET /me/application":
        return app;
      case "PUT /me/language":
        app.language = (body as Schemas["LanguageRequest"]).language;
        if (this.interview) this.interview = this.view(this.interview.mode);
        return app;
      case "GET /me/consents":
        return this.consents;
      case "POST /me/consents":
        return this.giveConsents(body as Schemas["ConsentRequest"]);
      case "POST /me/consents/{id}/withdraw": {
        const id = path.split("/").at(-2);
        const item = this.consents.items.find((consent) => consent.id === id)!;
        item.withdrawn_at = NOW;
        if (item.purpose === "DATA_PROCESSING") this.at("CLOSED", "WITHDRAWN");
        else app.officer_handling = true;
        return this.consents;
      }
      case "POST /me/device-checks": {
        const { session_type, lat } = body as Schemas["DeviceCheckRequest"];
        const result = lat == null ? "UNAVAILABLE" : lat < 8 || lat > 37 ? "LOCATION_REVIEW" : "OK";
        if (session_type === "KYC") {
          app.kyc =
            result === "OK"
              ? { can_join: true, blocked_reason: null }
              : { can_join: false, blocked_reason: "LOCATION_REVIEW" };
        }
        return { result, demo_override: false } satisfies Schemas["DeviceCheckView"];
      }
      case "GET /me/interviews/current":
        return this.interview ?? { status: 404, code: "NOT_FOUND" };
      case "POST /me/interviews":
        this.at("INTERVIEW", "INTERVIEWING");
        this.interview = this.view((body as Schemas["InterviewRequest"]).mode);
        return this.interview;
      case "POST /me/interviews/{id}/turns":
        return this.takeTurn(body as Schemas["TurnRequest"]);
      case "POST /me/fields/manual-entry":
        this.interview = this.interview && { ...this.interview, status: "ENDED" };
        this.fields = this.fields.map((field) =>
          field.value === null ? { ...field, status: "MANUAL" } : field,
        );
        this.at("CONFIRM", "CONFIRMING");
        return app;
      case "GET /me/fields":
        return { items: this.fields } satisfies Schemas["FieldList"];
      case "POST /me/fields/confirm":
        return this.confirm(body as Schemas["ConfirmRequest"]);
      case "PUT /me/contact":
        return this.contact().application.contact!;
      case "GET /me/documents":
        return this.documentList();
      case "POST /me/documents":
        return this.addDocument(String(body));
      case "POST /me/documents/submit": {
        const missing = this.documentList().required.filter((item) => !item.accepted);
        if (!app.contact) return { status: 409, code: "CONTACT_REQUIRED" };
        if (missing.length) {
          return { status: 409, code: "DOCUMENTS_REQUIRED", details: { missing: missing.map((m) => m.type) } };
        }
        return this.at("INVITE_COAPPLICANT", "COAPPLICANT_PENDING").application;
      }
      case "POST /me/coapplicant-link":
        app.next_step = "WAIT_COAPPLICANT";
        app.coapplicant = { invited: true, consented: false, completed: false };
        return {
          url: `http://localhost:3110/co/${"q".repeat(43)}`,
          expires_at: LATER,
        } satisfies Schemas["LinkIssued"];
      case "POST /me/income-link":
        if (!app.contact) return { status: 409, code: "CONTACT_REQUIRED" };
        if (!this.documentList().required.every((item) => item.accepted)) {
          return { status: 409, code: "DOCUMENTS_REQUIRED", details: { missing: ["PAN_CARD"] } };
        }
        return this.at("WAIT_CHECKS", "CHECKING").application;
      case "POST /me/kyc/join":
        return {
          session_id: uuid(7),
          livekit: this.room("kyc"),
          recording: true,
        } satisfies Schemas["KycJoinView"];
      case "GET /me/offer":
        return this.offer;
      case "POST /me/offer/acknowledge":
        this.offer.acknowledged_at = NOW;
        return this.offer;
      case "POST /me/offer/accept":
        if (!this.offer.acknowledged_at) return { status: 409, code: "OFFER_NOT_ACKNOWLEDGED" };
        this.offer.accepted_at = NOW;
        this.at("LOAN", "ACCEPTED");
        return this.offer;
      case "POST /me/loan/cooling-off-exit":
        this.loan({ exited_at: NOW, exit_amount_paise: 50000000, exit_quote_paise: null });
        this.at("LOAN", "COOLING_OFF_EXITED");
        return this.offer;
      case "POST /me/withdraw":
        return this.at("CLOSED", "WITHDRAWN").application;
    }
    if (name.startsWith("PATCH /me/fields/")) {
      return this.patch(path.split("/").at(-1)!, body as Schemas["FieldPatch"]);
    }
    throw new Error(`The mock has no ${name}`);
  }

  private giveConsents({ items, language }: Schemas["ConsentRequest"]): object {
    this.application.language = language;
    for (const { purpose, granted } of items) {
      const old = this.consents.items.filter((item) => item.purpose !== purpose);
      this.consents.items = [
        ...old,
        {
          id: uuid(200 + old.length + this.calls.length * 10),
          purpose,
          granted,
          text_version: "2026-12-26",
          language,
          created_at: NOW,
          withdrawn_at: null,
        },
      ];
    }
    if (this.application.next_step === "CONSENT") {
      if (this.role === "APPLICANT") this.at("INTERVIEW", "CONSENTED");
      else this.application.next_step = "COAPPLICANT_TASKS";
      this.application.officer_handling = this.role === "APPLICANT" && items.some((i) => !i.granted);
    }
    return this.consents;
  }

  private room(name: string): Schemas["LiveKitJoin"] {
    return {
      url: this.simulatedVideo ? "ws://simulated.invalid" : "ws://127.0.0.1:9",
      token: "mock",
      room_name: name,
      simulated: this.simulatedVideo,
    };
  }

  private view(mode: Schemas["InterviewMode"]): Schemas["InterviewView"] {
    const text = QUESTIONS[this.application.language][this.question]!;
    return {
      id: this.interview?.mode === mode ? this.interview.id : uuid(mode === "CHAT" ? 1 : 2),
      mode,
      status: "ACTIVE",
      language: this.application.language,
      current_field: "applicant_name",
      reply_key: "ask.applicant_name",
      reply_text: text,
      progress: { completed: this.question * 4, total: 13 },
      turns: this.interview?.turns.length
        ? this.interview.turns
        : [this.turn("AGENT", text)],
      livekit: mode === "VIDEO" ? this.room("interview-1") : null,
      recording: mode === "VIDEO",
    };
  }
  private turn(speaker: Schemas["Speaker"], text: string): Schemas["TurnView"] {
    const seq = (this.interview?.turns.length ?? 0) + 1;
    return {
      id: uuid(1000 + seq + (speaker === "AGENT" ? 500 : 0)),
      seq,
      speaker,
      text,
      language: this.application.language,
      started_at: NOW,
    };
  }

  private takeTurn({ client_turn_id, text }: Schemas["TurnRequest"]): object {
    const seen = this.turns.get(client_turn_id);
    if (seen) return seen;
    const { language } = this.application;
    const person = /person|इंसान|माणसाशी/.test(text);
    if (!person) this.question++;
    const last = this.question === 3;
    const reply: Schemas["TurnResponse"] = {
      reply_key: person ? "handoff" : last ? "closing" : "ask.requested_amount_paise",
      reply_text: person ? "Of course. I will stop here." : QUESTIONS[language][this.question]!,
      reply_language: language,
      accepted_fields: [],
      needs_clarification: [],
      progress: { completed: last ? 13 : this.question * 4, total: 13 },
      done: last && !person,
      handoff: person,
    };
    const session = this.interview!;
    session.turns = [...session.turns, this.turn("APPLICANT", text)];
    session.turns = [...session.turns, this.turn("AGENT", reply.reply_text)];
    session.progress = reply.progress;
    session.reply_text = reply.reply_text;
    if (person) session.status = "HANDED_OFF";
    if (reply.done) {
      session.status = "ENDED";
      this.answered().at("CONFIRM", "CONFIRMING");
    }
    this.turns.set(client_turn_id, reply);
    return reply;
  }

  private patch(key: string, { value, version }: Schemas["FieldPatch"]): object {
    const field = this.fields.find((item) => item.key === key)!;
    if (field.version !== version) return { status: 409, code: "VERSION_CONFLICT" };
    const next: Field = {
      ...field,
      value,
      version: version + 1,
      status: "CANDIDATE",
      source: "APPLICANT_EDIT",
      evidence_quote: null,
    };
    this.fields = this.fields.map((item) => (item.key === key ? next : item));
    return next;
  }
  private confirm({ critical }: Schemas["ConfirmRequest"]): object {
    const missing = this.fields
      .filter((field) => field.critical && critical[field.key] !== field.version)
      .map((field) => field.key);
    if (missing.length) return { status: 422, code: "VALIDATION_ERROR", details: { missing } };
    return this.at("DOCUMENTS", "DOCUMENTS").application;
  }

  private documentList(): Schemas["DocumentList"] {
    const types: Schemas["DocumentType"][] =
      this.role === "APPLICANT" ? ["PAN_CARD", "ADMISSION_LETTER", "SELFIE"] : ["PAN_CARD"];
    return {
      required: types.map((type) => ({
        type,
        accepted: this.documents.some((item) => item.type === type && item.status === "ACCEPTED"),
      })),
      items: this.documents,
    };
  }
  private addDocument(form: string): Schemas["DocumentView"] {
    const type = /name="type"\r\n\r\n(\w+)/.exec(form)![1] as Schemas["DocumentType"];
    const view: Schemas["DocumentView"] = {
      id: uuid(300 + this.documents.length),
      type,
      status: this.rejectNext ? "REJECTED" : "ACCEPTED",
      reject_code: this.rejectNext,
      created_at: NOW,
    };
    this.rejectNext = null;
    this.documents = [...this.documents, view];
    return view;
  }
}
