import createClient, { type Middleware } from "openapi-fetch";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];
export type Session = "APPLICANT" | "COAPPLICANT" | "STAFF";

/** Any API or network problem. Screens turn `code` into translated text. */
export class ApiError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly status: number,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

function cookie(name: string): string | undefined {
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith(`${name}=`))
    ?.slice(name.length + 1);
}

function headers(session: Session): Middleware {
  return {
    onRequest({ request }) {
      if (session !== "STAFF") request.headers.set("X-Session-Role", session);
      if (request.method === "GET") return request;
      const csrf = cookie(`cv_${session.toLowerCase()}_csrf`);
      if (csrf) request.headers.set("X-CSRF-Token", csrf);
      if (request.method === "POST" && !request.headers.has("Idempotency-Key")) {
        request.headers.set("Idempotency-Key", crypto.randomUUID());
      }
      return request;
    },
  };
}

function client(session: Session) {
  // fetch is looked up on each call, so tests can replace it.
  const api = createClient<paths>({
    baseUrl: typeof window === "undefined" ? "" : window.location.origin,
    fetch: (request) => fetch(request),
  });
  api.use(headers(session));
  return api;
}

export const applicantApi = client("APPLICANT");
export const coapplicantApi = client("COAPPLICANT");
export const staffApi = client("STAFF");

/** Turns a response into data, or throws ApiError. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result;
  try {
    result = await call;
  } catch {
    throw new ApiError("OFFLINE", "You are offline.", 0);
  }
  if (result.response.ok) return result.data as T;
  const body = (result.error as Partial<Schemas["ErrorResponse"]> | undefined)?.error;
  throw new ApiError(
    body?.code ?? "INTERNAL_ERROR",
    body?.message ?? "Something went wrong.",
    result.response.status,
    body?.details ?? {},
  );
}
