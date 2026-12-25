import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, applicantApi, coapplicantApi, unwrap } from "@/lib/api/client";
import { dateTime, percent, rupees } from "@/lib/format";

describe("UX-05: Indian money format", () => {
  it.each([
    [50000000, "₹5,00,000"],
    [1087121, "₹10,871.21"],
    [200000000, "₹20,00,000"],
    [0, "₹0"],
    [10, "₹0.10"],
  ])("%s paise is %s", (paise, text) => expect(rupees(paise)).toBe(text));
  it("formats basis points", () => expect(percent(1152)).toBe("11.52%"));
  it("shows India time", () => expect(dateTime("2026-01-01T00:00:00Z")).toContain("5:30"));
});

describe("API client", () => {
  afterEach(() => vi.unstubAllGlobals());
  const stub = (response: () => Response | Promise<Response>) => {
    const calls: Request[] = [];
    vi.stubGlobal("fetch", async (request: Request) => {
      calls.push(request);
      return response();
    });
    return calls;
  };

  it("SEC-02: sends the CSRF token and an idempotency key on POST", async () => {
    document.cookie = "cv_applicant_csrf=abc";
    const calls = stub(() => Response.json({}));
    await unwrap(applicantApi.POST("/api/v1/me/withdraw", { params: { header: {} as never } }));
    expect(calls[0]!.headers.get("X-CSRF-Token")).toBe("abc");
    expect(calls[0]!.headers.get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    expect(calls[0]!.headers.get("X-Session-Role")).toBe("APPLICANT");
  });

  it("COA-01: the co-applicant client uses its own session", async () => {
    const calls = stub(() => Response.json({}));
    await unwrap(coapplicantApi.GET("/api/v1/me/application"));
    expect(calls[0]!.headers.get("X-Session-Role")).toBe("COAPPLICANT");
  });

  it("section 15.1: turns the error shape into ApiError", async () => {
    stub(() =>
      Response.json(
        { error: { code: "INVALID_TRANSITION", message: "m", request_id: "r", details: { a: 1 } } },
        { status: 409 },
      ),
    );
    await expect(unwrap(applicantApi.GET("/api/v1/me/application"))).rejects.toMatchObject({
      code: "INVALID_TRANSITION",
      status: 409,
      details: { a: 1 },
    });
  });

  it("UX-02: reports a lost connection as OFFLINE", async () => {
    stub(() => Promise.reject(new TypeError("Failed to fetch")));
    const error = await unwrap(applicantApi.GET("/api/v1/me/application")).catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error.code).toBe("OFFLINE");
  });
});
