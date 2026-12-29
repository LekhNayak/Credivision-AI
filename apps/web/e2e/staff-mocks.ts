/** A small stand-in for the API, typed from the contract. */
import type { Page, Route } from "@playwright/test";
import type { components } from "../lib/api/schema";

type S = components["schemas"];

export const ID = "11111111-1111-4111-8111-111111111111";
const SESSION = "22222222-2222-4222-8222-222222222222";
const TURN = "33333333-3333-4333-8333-333333333333";
const DOC = "44444444-4444-4444-8444-444444444444";
const AT = "2026-12-26T06:30:00Z";

const document = (type: S["DocumentType"], id = DOC): S["CaseDocument"] => ({
  id,
  type,
  status: "ACCEPTED",
  reject_code: null,
  created_at: AT,
  person_role: "APPLICANT",
  sha256: "a".repeat(64),
  extracted: { name: "Asha Rao", pan_last4: "234F", reader: "fake-reader-1" },
});

const check = (
  type: S["CheckType"],
  status: S["CheckStatus"],
  result: Record<string, unknown>,
): S["CheckView"] => ({
  id: `check-${type}`,
  type,
  subject_role: "APPLICANT",
  provider: "Fake",
  status,
  result,
  simulated: true,
  calibrated: type === "FACE_MATCH" || type === "LIVENESS" ? false : null,
  created_at: AT,
});

const field = (
  key: string,
  value: string | number,
  quote: string | null = null,
): S["FieldView"] => ({
  key,
  type: typeof value === "number" ? "integer" : "string",
  critical: true,
  status: "CONFIRMED",
  value,
  source: "INTERVIEW",
  source_turn_id: quote ? TURN : null,
  evidence_quote: quote,
  confidence: 0.9,
  version: 1,
  min: null,
  max: null,
  options: null,
});

function baseCase(): S["CaseView"] {
  return {
    id: ID,
    public_ref: "CV-DEMO2345",
    product_code: "EDUCATION",
    state: "CREDIT_REVIEW",
    language: "en-IN",
    flags: ["OFFICER_HANDLING"],
    claimed_by: null,
    claimed_by_me: false,
    people: [
      {
        role: "APPLICANT",
        full_name: "Asha Rao",
        contact: {
          phone_masked: "******0001",
          email_masked: "a***@demo.example",
          pan_masked: "******234F",
        },
      },
      { role: "COAPPLICANT", full_name: "Ravi Rao", contact: null },
    ],
    fields: [
      field("applicant_name", "Asha Rao", "Asha Rao"),
      field("applicant_dob", "2004-05-14"),
      field("course_name", "M.Tech Computer Science"),
      field("institution_name", "Sahyadri Institute of Technology"),
      field("requested_amount_paise", 50000000, "five lakh"),
    ],
    transcript: [
      {
        id: TURN,
        seq: 1,
        speaker: "APPLICANT",
        text: "My name is Asha Rao and I need five lakh.",
        language: "en-IN",
        started_at: AT,
      },
    ],
    documents: [document("PAN_CARD")],
    checks: [check("PAN", "MISMATCH", {}), check("LIVENESS", "OK", { result: "LIKELY_LIVE" })],
    decisions: [
      {
        id: "decision-1",
        policy_version: "edu-demo-1.0",
        outcome: "REFER",
        reasons: [{ code: "PAN_MISMATCH", message: "The PAN details do not match." }],
        terms: {
          requested_amount_paise: 50000000,
          capacity_paise: 90000000,
          offer_amount_paise: 50000000,
          annual_rate_bps: 1100,
          tenure_months: 60,
          emi_paise: 1087121,
          final_instalment_paise: 1087100,
          total_interest_paise: 15227239,
          total_payable_paise: 65227239,
          processing_fee_paise: 500000,
          fee_tax_paise: 90000,
          net_disbursed_paise: 49410000,
          apr_bps: 1150,
        },
        created_at: AT,
      },
    ],
    reviews: [],
    device_checks: [],
    kyc_sessions: [],
    timeline: [
      {
        seq: 1,
        event_type: "DECISION_MADE",
        actor_type: "SYSTEM",
        payload: {},
        occurred_at: AT,
        ledger_status: "ANCHORED",
      },
    ],
  };
}

function newSession(): S["KycSessionView"] {
  return {
    id: SESSION,
    application_id: ID,
    status: "IN_CALL",
    officer_id: "55555555-5555-4555-8555-555555555555",
    officer_name: "Demo Officer",
    questions: [
      "Which college is your course at?",
      "What will the money pay for?",
      "What work does your co-applicant do?",
    ],
    phrase: "river mango window",
    checklist_items: [
      "FACE_VISIBLE",
      "LIVE_INTERACTION",
      "FACE_MATCHES_PAN",
      "NAME_MATCHES",
      "DOB_MATCHES",
      "PAN_CHECK_COMPLETE",
      "LOCATION_ACCEPTABLE",
      "FINANCIAL_PROFILE_CONFIRMED",
      "NO_PROMPTING",
      "RECORDING_CLEAR",
    ],
    applicant_joined: true,
    location: {
      session_type: "KYC",
      lat: 18.5204,
      lng: 73.8567,
      accuracy_m: 20,
      ip_country: null,
      result: "OK",
      created_at: AT,
    },
    customer_photo: null,
    pan_image: null,
    face_match: null,
    liveness: null,
    recording: { status: "IN_PROGRESS", sha256: null, simulated: true },
    livekit: { url: "ws://simulated.invalid", token: "t", room_name: "kyc-1", simulated: true },
    created_at: AT,
    ended_at: null,
  };
}

/** A case whose call passed, waiting for the auditor. */
export function passedCase(): S["CaseView"] {
  const session: S["KycSessionView"] = {
    ...newSession(),
    status: "PASSED",
    livekit: null,
    ended_at: AT,
    recording: { status: "STORED", sha256: "b".repeat(64), simulated: true },
  };
  return {
    ...baseCase(),
    state: "AUDIT_QUEUED",
    flags: [],
    kyc_sessions: [session],
    reviews: [
      {
        id: "review-kyc",
        type: "KYC",
        reviewer_name: "Demo Officer",
        outcome: "PASS",
        reason_codes: ["CHECKLIST_COMPLETE"],
        checklist: Object.fromEntries(session.checklist_items.map((item) => [item, true])),
        notes: null,
        created_at: AT,
      },
    ],
  };
}

export type Mock = {
  role: S["StaffRole"] | null;
  view: S["CaseView"];
  session: S["KycSessionView"] | null;
  chain: S["ChainStatus"];
  posts: { path: string; body: unknown }[];
};

export async function mockApi(page: Page, given: Partial<Mock> = {}): Promise<Mock> {
  const mock: Mock = {
    role: "OFFICER",
    view: baseCase(),
    session: null,
    chain: "VERIFIED",
    posts: [],
    ...given,
  };
  await page.route("**/api/v1/**", (route) => answer(route, mock));
  return mock;
}

function me(role: S["StaffRole"]): S["StaffMe"] {
  return {
    id: "55555555-5555-4555-8555-555555555555",
    email: `${role.toLowerCase()}@demo.example`,
    display_name: `Demo ${role.charAt(0)}${role.slice(1).toLowerCase()}`,
    role,
  };
}

async function answer(route: Route, mock: Mock) {
  const request = route.request();
  const path = new URL(request.url()).pathname.replace("/api/v1", "");
  const method = request.method();
  const json = (body: unknown, status = 200) => route.fulfill({ status, json: body });
  const fail = (code: string, message: string, status: number) =>
    json({ error: { code, message, request_id: "req_1", details: {} } } satisfies S["ErrorResponse"], status);
  if (method === "POST") {
    const type = await request.headerValue("content-type");
    mock.posts.push({ path, body: type?.includes("json") ? request.postDataJSON() : null });
  }

  if (path === "/staff/login") {
    const email = String((request.postDataJSON() as S["LoginRequest"]).email);
    mock.role = email.split("@")[0]!.toUpperCase() as S["StaffRole"];
    return json(me(mock.role));
  }
  if (!mock.role) return fail("UNAUTHENTICATED", "Sign in again.", 401);
  if (path === "/staff/me") return json(me(mock.role));
  if (path === "/staff/logout") {
    mock.role = null;
    return json({ ok: true } satisfies S["Ok"]);
  }

  const { view } = mock;
  if (path.startsWith("/staff/queues/")) {
    const type = path.split("/").at(-1) as S["QueueType"];
    const wanted = mock.role === "AUDITOR" ? "AUDIT" : "CREDIT_REVIEW";
    const item: S["QueueItem"] = {
      id: ID,
      public_ref: view.public_ref,
      state: view.state,
      language: view.language,
      applicant_name: "Asha Rao",
      waiting_since: new Date(Date.now() - 45 * 60_000).toISOString(),
      flags: view.flags,
      claimed_by: view.claimed_by,
      claimed_by_me: view.claimed_by_me,
    };
    return json({ type, items: type === wanted ? [item] : [] } satisfies S["QueueView"]);
  }
  if (path === `/staff/applications/${ID}`) {
    view.kyc_sessions = mock.session ? [mock.session] : view.kyc_sessions;
    return json(view);
  }
  if (path.endsWith("/claim")) {
    if (view.claimed_by && !view.claimed_by_me) {
      return fail("CONFLICT", "Another officer has this case.", 409);
    }
    Object.assign(view, { claimed_by: "Demo Officer", claimed_by_me: true });
    return json(view);
  }
  if (path.endsWith("/release")) {
    Object.assign(view, { claimed_by: null, claimed_by_me: false });
    return json(view);
  }
  if (path.endsWith("/credit-review")) {
    const body = request.postDataJSON() as S["CreditReviewRequest"];
    view.state = body.outcome === "APPROVE" ? "KYC_QUEUED" : "DECLINED";
    return json(view);
  }
  if (path.endsWith("/reveal")) return json({ value: "ABCZE1234F" } satisfies S["RevealView"]);
  if (path.endsWith("/kyc-sessions")) {
    mock.session = newSession();
    view.state = "KYC_IN_CALL";
    return json(mock.session, 201);
  }
  if (path.endsWith("/audit/verify")) {
    return json({
      status: mock.chain,
      first_bad_seq: mock.chain === "TAMPERED" ? 4 : null,
      ledger_backend: "fake",
      events: [
        {
          seq: 1,
          event_type: "DECISION_MADE",
          occurred_at: AT,
          event_hash: "c".repeat(64),
          anchored: true,
          ledger_status: "ANCHORED",
          tx_id: "fake-1",
        },
      ],
    } satisfies S["ChainVerification"]);
  }
  if (path.endsWith("/audit-review")) {
    if (view.state !== "AUDIT_QUEUED") {
      return fail("CONFLICT", "This case is not waiting for an audit.", 409);
    }
    const body = request.postDataJSON() as S["AuditReviewRequest"];
    view.state = body.outcome === "PASS" ? "OFFERED" : "KYC_QUEUED";
    return json(view);
  }
  if (path === `/staff/kyc-sessions/${SESSION}` && mock.session) return json(mock.session);
  if (path.endsWith("/captures") && mock.session) {
    const pan = request.postDataBuffer()?.includes("KYC_PAN_IMAGE");
    if (pan) mock.session.pan_image = document("KYC_PAN_IMAGE", "doc-pan");
    else mock.session.customer_photo = document("KYC_CUSTOMER_PHOTO", "doc-photo");
    mock.session.liveness = check("LIVENESS", "OK", { result: "LIKELY_LIVE", score: 0.91 });
    mock.session.face_match = check("FACE_MATCH", "OK", { result: "MATCH", score: 0.82 });
    return json(mock.session);
  }
  if (path.endsWith("/complete") && mock.session) {
    const body = request.postDataJSON() as S["KycCompleteRequest"];
    const status = ({ PASS: "PASSED", FAIL: "FAILED", DROPPED: "DROPPED" } as const)[body.outcome];
    const done: S["KycSessionView"] = { ...mock.session, status, livekit: null, ended_at: AT };
    view.state = ({ PASS: "AUDIT_QUEUED", FAIL: "DECLINED", DROPPED: "KYC_QUEUED" } as const)[
      body.outcome
    ];
    mock.session = null;
    view.kyc_sessions = [done];
    return json(done);
  }

  if (path === "/staff/applications" && method === "GET") {
    return json({
      items: [
        {
          id: ID,
          public_ref: view.public_ref,
          state: view.state,
          language: "en-IN",
          scenario_id: "F1",
          created_at: AT,
        },
      ],
      scenarios: [{ id: "F1", label: "All checks pass" }],
    } satisfies S["AdminApplicationList"]);
  }
  const link: S["LinkIssued"] = {
    url: "http://localhost:3120/a/demo-token-shown-once",
    expires_at: "2027-01-02T06:30:00Z",
  };
  if (path === "/staff/applications") {
    return json({ id: ID, public_ref: view.public_ref, link } satisfies S["ApplicationCreated"], 201);
  }
  if (path.endsWith("/links")) return json(link, 201);
  if (path === "/staff/metrics") {
    return json({
      applications_by_state: { CREDIT_REVIEW: 1, KYC_QUEUED: 2 },
      outbox_by_status: { ANCHORED: 12, FAILED: 1 },
      interviews_by_mode: { CHAT: 3 },
      decisions_by_outcome: { REFER: 1 },
      health: { status: "ok", checks: { database: true, redis: true } },
    } satisfies S["MetricsView"]);
  }
  if (path === "/staff/ledger/retry") return json({ requeued: 1 } satisfies S["LedgerRetryView"]);
  return fail("NOT_FOUND", "Not found.", 404);
}
