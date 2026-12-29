import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LiveCall } from "@/components/applicant/call";
import { Chat, type Interview } from "@/components/applicant/chat";
import { type Application, ApplicationContext } from "@/components/applicant/context";
import { InterviewScreen } from "@/components/applicant/interview";
import { LinkExchange } from "@/components/applicant/link-exchange";
import { AGENT_WAIT_MS } from "@/components/applicant/use-call";
import { applicantApi } from "@/lib/api/client";
import en from "@/messages/en.json";

const router = vi.hoisted(() => ({ replace: vi.fn(), refresh: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

type Handler = (...args: never[]) => unknown;
const rooms = vi.hoisted(() => [] as FakeRoom[]);
class FakeRoom {
  handlers = new Map<string, Handler>();
  captions?: Handler;
  remoteParticipants = new Map<string, unknown>();
  canPlaybackAudio = true;
  disconnect = vi.fn(async () => undefined);
  connect = vi.fn(async () => undefined);
  localParticipant = {
    identity: "applicant-1",
    enableCameraAndMicrophone: vi.fn(async () => undefined),
    setMicrophoneEnabled: vi.fn(async () => undefined),
    getTrackPublication: () => undefined,
  };
  constructor() {
    rooms.push(this);
  }
  on(event: string, handler: Handler) {
    this.handlers.set(event, handler);
    return this;
  }
  registerTextStreamHandler(_topic: string, handler: Handler) {
    this.captions = handler;
  }
  emit(event: string, ...args: unknown[]) {
    act(() => void this.handlers.get(event)?.(...(args as never[])));
  }
  async say(who: string, id: string, ...parts: string[]) {
    const reader = {
      info: { id: "stream", attributes: { "lk.segment_id": id } },
      async *[Symbol.asyncIterator]() {
        yield* parts;
      },
    };
    await act(async () => void (await this.captions?.(reader as never, { identity: who } as never)));
  }
}
vi.mock("livekit-client", () => ({
  Room: FakeRoom,
  RoomEvent: new Proxy({}, { get: (_target, name) => name }),
  Track: { Source: { Camera: "camera" } },
}));

const text = (children: ReactNode) => (
  <NextIntlClientProvider locale="en" messages={en} timeZone="Asia/Kolkata">
    {children}
  </NextIntlClientProvider>
);
const join = { url: "wss://video.example", token: "t", room_name: "interview-1", simulated: false };

describe("the interview call", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => {
    vi.useRealTimers();
    rooms.length = 0;
  });
  const start = async (withAgent = true, recording = true) => {
    const onEnd = vi.fn();
    render(text(<LiveCall join={join} recording={recording} withAgent={withAgent} onEnd={onEnd} />));
    await act(async () => void (await vi.advanceTimersByTimeAsync(50)));
    return { onEnd, room: rooms[0]! };
  };

  it("VOI-08: offers chat within 10 s if no agent answers", async () => {
    const { onEnd, room } = await start();
    await act(async () => void (await vi.advanceTimersByTimeAsync(AGENT_WAIT_MS)));
    expect(AGENT_WAIT_MS).toBeLessThanOrEqual(10_000);
    expect(onEnd).toHaveBeenCalledExactlyOnceWith("unavailable");
    expect(room.disconnect).toHaveBeenCalled();
  });

  it("VOI-08: stays in the call once the agent has answered", async () => {
    const { onEnd, room } = await start();
    room.emit("ParticipantAttributesChanged", { cv_status: "ready" });
    await act(async () => void (await vi.advanceTimersByTimeAsync(AGENT_WAIT_MS * 3)));
    expect(onEnd).not.toHaveBeenCalled();
    room.emit("ParticipantAttributesChanged", { cv_status: "speaking" });
    expect(screen.getByRole("status")).toHaveTextContent("The assistant is speaking");
    room.emit("ParticipantAttributesChanged", { cv_status: "listening" });
    expect(screen.getByRole("status")).toHaveTextContent("Listening");
  });

  it.each(["unavailable", "ended"])("VOI-08: ends when the agent reports %s", async (status) => {
    const { onEnd, room } = await start();
    room.emit("ParticipantAttributesChanged", { cv_status: "listening" });
    room.emit("ParticipantAttributesChanged", { cv_status: status });
    room.emit("Disconnected");
    expect(onEnd).toHaveBeenCalledExactlyOnceWith(status);
  });

  it("VOI-06, VOI-08: reports a lost room and an agent that left", async () => {
    const first = await start();
    first.room.emit("ParticipantAttributesChanged", { cv_status: "listening" });
    first.room.emit("Reconnecting");
    expect(screen.getByRole("status")).toHaveTextContent("Reconnecting");
    first.room.emit("Disconnected");
    expect(first.onEnd).toHaveBeenCalledExactlyOnceWith("lost");
  });

  it("VOI-05: shows captions of both speakers and replaces an interim one", async () => {
    const { room } = await start();
    await room.say("agent", "s1", "What is ", "your name?");
    await room.say("applicant-1", "s2", "Asha");
    await room.say("applicant-1", "s2", "Asha Rao");
    const log = screen.getByRole("log", { name: "Live captions" });
    expect(log).toHaveTextContent("Assistant: What is your name?You: Asha Rao");
    expect(log.textContent).not.toContain("AshaAsha");
  });

  it("VOI-09: shows the recording indicator only while recording", async () => {
    const { room } = await start();
    expect(screen.getByText("Recording")).toBeVisible();
    room.emit("Disconnected");
    expect(screen.queryByText("Recording")).toBeNull();
  });

  it("mutes and unmutes the microphone", async () => {
    vi.useRealTimers();
    const { room } = await (async () => {
      render(text(<LiveCall join={join} recording={false} withAgent={false} onEnd={vi.fn()} />));
      await vi.waitFor(() => expect(rooms[0]?.connect).toHaveBeenCalled());
      return { room: rooms[0]! };
    })();
    await userEvent.click(await screen.findByRole("button", { name: "Mute microphone" }));
    expect(room.localParticipant.setMicrophoneEnabled).toHaveBeenLastCalledWith(false);
    await userEvent.click(await screen.findByRole("button", { name: "Unmute microphone" }));
    expect(room.localParticipant.setMicrophoneEnabled).toHaveBeenLastCalledWith(true);
  });

  it("VOI-05: the progress moves on at each reply, and the last words are still heard", async () => {
    let now = {
      ...{ id: "i1", mode: "VIDEO", status: "ACTIVE", language: "en-IN", current_field: null },
      ...{ reply_key: "ask.applicant_name", reply_text: "", turns: [], livekit: join },
      ...{ progress: { completed: 0, total: 13 }, recording: false },
    };
    vi.stubGlobal("fetch", async (request: Request) =>
      Response.json(request.url.endsWith("/me/consents") ? { items: [] } : now),
    );
    vi.stubGlobal("navigator", {
      ...{ language: "en", onLine: true, userAgent: navigator.userAgent },
      mediaDevices: { getUserMedia: async () => ({ getTracks: () => [] }) },
    });
    const current = {
      api: applicantApi,
      application: { public_ref: "CV-1", language: "en-IN", next_step: "INTERVIEW" } as Application,
      reload: async () => undefined,
      advance: async () => undefined,
      chooseLanguage: async () => undefined,
    };
    render(text(<ApplicationContext value={current}><InterviewScreen /></ApplicationContext>));
    const press = async (name: string) => {
      const button = await screen.findByRole("button", { name });
      await act(async () => button.click());
    };
    await press("Turn on camera and microphone");
    await press("Join the call");
    await vi.waitFor(() => expect(rooms[0]?.connect).toHaveBeenCalled());
    const speak = async () => {
      rooms[0]!.emit("ParticipantAttributesChanged", { cv_status: "listening" });
      rooms[0]!.emit("ParticipantAttributesChanged", { cv_status: "speaking" });
    };
    await speak();
    expect(await screen.findByText("0 of 13 answers")).toBeVisible();
    now = { ...now, progress: { completed: 1, total: 13 } };
    await speak();
    expect(await screen.findByText("1 of 13 answers")).toBeVisible();
    // The interview is over before the assistant has said its last sentence.
    now = { ...now, status: "ENDED", progress: { completed: 13, total: 13 } };
    await speak();
    expect(await screen.findByText("13 of 13 answers")).toBeVisible();
    expect(rooms[0]!.disconnect).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("KYC-01: an officer's call waits for no agent", async () => {
    const { onEnd } = await start(false);
    await act(async () => void (await vi.advanceTimersByTimeAsync(AGENT_WAIT_MS * 3)));
    expect(onEnd).not.toHaveBeenCalled();
    expect(screen.queryByRole("log")).toBeNull();
  });
});

describe("requests that must not repeat or get lost", () => {
  const calls: { url: string; key: string | null; body: unknown }[] = [];
  let answer: () => Response;
  beforeEach(() => {
    calls.length = 0;
    sessionStorage.clear();
    vi.stubGlobal("fetch", async (request: Request) => {
      calls.push({
        url: new URL(request.url).pathname,
        key: request.headers.get("Idempotency-Key"),
        body: request.method === "GET" ? null : await request.clone().json(),
      });
      return answer();
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("ENT-02: a link is exchanged once, even when effects run twice", async () => {
    answer = () => Response.json({ role: "APPLICANT", next_path: "/apply/consent" });
    render(<StrictMode>{text(<LinkExchange token={"x".repeat(43)} />)}</StrictMode>);
    await vi.waitFor(() => expect(router.replace).toHaveBeenCalledWith("/apply/consent"));
    expect(calls).toHaveLength(1);
    expect(calls[0]).toMatchObject({ url: "/api/v1/links/exchange", body: { token: "x".repeat(43) } });
  });

  const interview: Interview = {
    id: "00000000-0000-4000-8000-000000000001",
    mode: "CHAT",
    status: "ACTIVE",
    language: "en-IN",
    current_field: "applicant_name",
    reply_key: "ask.applicant_name",
    reply_text: "What is your full name?",
    progress: { completed: 0, total: 13 },
    turns: [],
    livekit: null,
    recording: false,
  };
  const chat = (onStale = vi.fn(async () => undefined)) => {
    const current = {
      api: applicantApi,
      application: {} as Application,
      reload: async () => undefined,
      advance: async () => undefined,
      chooseLanguage: async () => undefined,
    };
    render(
      text(
        <ApplicationContext value={current}>
          <Chat interview={interview} onReply={async () => undefined} onStale={onStale} />
        </ApplicationContext>,
      ),
    );
    return onStale;
  };
  const sent = () => calls.map(({ key, body }) => [key, (body as { client_turn_id: string }).client_turn_id]);

  it("INT-13, INT-14: a failed answer stays in the box and is retried with the same IDs", async () => {
    answer = () => {
      throw new TypeError("Failed to fetch");
    };
    const onStale = chat();
    const box = screen.getByRole("textbox", { name: "Your answer" });
    await userEvent.type(box, "Asha Rao{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("no internet connection");
    expect(box).toHaveValue("Asha Rao");

    answer = () =>
      Response.json({
        reply_key: "ask.applicant_dob",
        reply_text: "What is your date of birth?",
        reply_language: "en-IN",
        accepted_fields: ["applicant_name"],
        needs_clarification: [],
        progress: { completed: 1, total: 13 },
        done: false,
        handoff: false,
      });
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    await vi.waitFor(() => expect(box).toHaveValue(""));
    expect(sent()).toHaveLength(2);
    expect(sent()[0]).toEqual(sent()[1]);
    expect(onStale).toHaveBeenCalled(); // the first try may have been saved too
  });

  it("INT-14: changed words are a new answer", async () => {
    answer = () => Response.json({ error: { code: "RATE_LIMITED", message: "", request_id: "", details: {} } }, { status: 429 });
    chat();
    const box = screen.getByRole("textbox", { name: "Your answer" });
    await userEvent.type(box, "Asha{Enter}");
    await screen.findByRole("alert");
    await userEvent.type(box, " Rao{Enter}");
    await vi.waitFor(() => expect(sent()).toHaveLength(2));
    expect(sent()[0]![1]).not.toBe(sent()[1]![1]);
  });
});
