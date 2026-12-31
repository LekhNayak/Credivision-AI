"use client";

import { MessageSquareText, PencilLine, Video } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Button, buttonClass } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { LoadingState } from "@/components/ui/states";
import { Alert } from "@/components/ui/status";
import { ApiError, type Schemas, unwrap } from "@/lib/api/client";
import { useResource } from "@/lib/use-resource";
import { LiveCall, SimulatedCall } from "./call";
import { Chat, type Interview, Progress } from "./chat";
import { granted, useConsents } from "./consent";
import { once, useApplication } from "./context";
import { Actions, ConfirmButton, Loaded, ProblemAlert, Screen, useAction } from "./parts";
import { DevicesStep, LocationStep } from "./permissions";
import type { CallEnd } from "./use-call";

type Mode = Schemas["InterviewMode"];

/** Kept until the answers are on screen, so a reload of the last screen still leads there. */
export const finishedKey = (ref: string) => `cv_finished_${ref}`;

/** The last interview session, or null before the first one. */
function useInterview() {
  const { api } = useApplication();
  return useResource<Interview | null>(async () => {
    try {
      return await unwrap(api.GET("/api/v1/me/interviews/current"));
    } catch (error) {
      if (error instanceof ApiError && error.code === "NOT_FOUND") return null;
      throw error;
    }
  });
}

export function InterviewScreen() {
  const consents = useConsents();
  const interview = useInterview();
  return (
    <Loaded resource={consents}>
      {(list) => (
        <Loaded resource={interview}>
          {(session) => (
            <InterviewFlow
              consents={list}
              session={session}
              setSession={interview.setData}
              reloadSession={interview.reload}
            />
          )}
        </Loaded>
      )}
    </Loaded>
  );
}

type Step = "choose" | "location" | "devices";

function InterviewFlow({
  consents,
  session,
  setSession,
  reloadSession,
}: {
  consents: Schemas["ConsentList"];
  session: Interview | null;
  setSession: (session: Interview) => void;
  reloadSession: () => Promise<void>;
}) {
  const t = useTranslations("interview");
  const { api, application, reload, advance } = useApplication();
  const { busy, problem, run } = useAction();
  const [mode, setMode] = useState<Mode>("CHAT");
  const [step, setStep] = useState<Step>("choose");
  const [joined, setJoined] = useState(0); // a new number starts a new call
  const [callEnd, setCallEnd] = useState<CallEnd>();
  const [progress, setProgress] = useState<Schemas["Progress"]>(); // newer than the session's
  const ended = finishedKey(application.public_ref);
  const [finished, setFinished] = useState(() => sessionStorage.getItem(ended) === "1");
  const finish = () => {
    sessionStorage.setItem(ended, "1");
    setFinished(true);
  };

  const active = session?.status === "ACTIVE";
  const inCall = active && session.mode === "VIDEO" && joined > 0 && !callEnd;
  const asked = `cv_location_${application.public_ref}`;

  // The agent greets again in the new language when the applicant comes back to the room.
  const language = useRef(application.language);
  useEffect(() => {
    if (language.current === application.language) return;
    language.current = application.language;
    void reloadSession().then(() => setJoined((count) => (count ? count + 1 : 0)));
  }, [application.language, reloadSession]);

  const start = async (next: Mode) => {
    const view = await unwrap(
      api.POST("/api/v1/me/interviews", { params: once(), body: { mode: next } }),
    );
    setSession(view);
    setCallEnd(undefined);
    setProgress(undefined);
    setStep("choose");
    if (next === "VIDEO") setJoined((count) => count + 1);
    await reload();
  };
  const afterLocation = async (next: Mode) => {
    if (next === "VIDEO") setStep("devices");
    else await start(next);
  };
  const choose = (next: Mode) => {
    setMode(next);
    const ask = granted(consents, "LOCATION") && !sessionStorage.getItem(asked);
    if (ask) setStep("location");
    else void run(() => afterLocation(next));
  };
  const typeAnswers = () =>
    run(async () =>
      advance(await unwrap(api.POST("/api/v1/me/fields/manual-entry", { params: once() }))),
    );
  const toChat = () => run(() => start("CHAT"));

  const refresh = async () => void (await Promise.all([reload(), reloadSession()]));
  const onReply = async (reply: Schemas["TurnResponse"]) => {
    if (reply.done) finish();
    if (reply.done || reply.handoff || reply.reply_key === "stopped") await refresh();
  };
  // Not the whole session: its new status would end the call before the assistant's last words.
  const showProgress = async () => {
    const now = await unwrap(api.GET("/api/v1/me/interviews/current")).catch(() => null);
    if (now) setProgress(now.progress);
  };
  const onCallEnd = async (end: CallEnd) => {
    setCallEnd(end);
    if (end === "ended") finish(); // the state loaded next says if that is so
    await refresh();
  };

  if (finished && application.next_step === "CONFIRM") return <Finished />;

  const otherWays = (first?: ReactNode) => (
    <OtherWays busy={busy} onType={() => void typeAnswers()} first={first}>
      {active && <AskForPerson session={session} onDone={refresh} />}
    </OtherWays>
  );
  if (active && session.mode === "CHAT") {
    return (
      <Screen key="chat" title={t("title")} lead={t("chatLead")}>
        <Chat
          key={session.id}
          interview={session}
          onReply={onReply}
          onStale={refresh}
        />
        <ProblemAlert error={problem} />
        {step === "devices" && <DevicesStep onJoin={() => start("VIDEO")} />}
        {otherWays(
          granted(consents, "VIDEO_RECORDING") && step !== "devices" && (
            <Button
              variant="outline"
              onClick={() => {
                setMode("VIDEO");
                setStep("devices");
              }}
            >
              {t("toVideo")}
            </Button>
          ),
        )}
      </Screen>
    );
  }
  if (inCall || (active && session.mode === "VIDEO" && session.livekit?.simulated)) {
    return (
      <Screen key="video" title={t("title")} lead={t("videoLead")}>
        <Progress value={progress ?? session.progress} />
        {session.livekit?.simulated ? (
          <SimulatedCall recording={session.recording} withAgent question={session.reply_text} />
        ) : (
          session.livekit && (
            <LiveCall
              key={joined}
              join={session.livekit}
              recording={session.recording}
              withAgent
              onReply={() => void showProgress()}
              onEnd={(end) => void onCallEnd(end)}
            />
          )
        )}
        <ProblemAlert error={problem} />
        {otherWays(
          <Button
            variant={session.livekit?.simulated ? "primary" : "outline"}
            loading={busy}
            onClick={() => void toChat()}
          >
            {t("toChat")}
          </Button>,
        )}
      </Screen>
    );
  }
  if (active && callEnd === "ended") return <LoadingState label={t("loadingNext")} />;
  if (step === "location") {
    return (
      <Screen key="location" title={t("title")}>
        <LocationStep
          session="INTERVIEW"
          optional
          onDone={() => {
            sessionStorage.setItem(asked, "1");
            return afterLocation(mode);
          }}
        />
      </Screen>
    );
  }
  if (step === "devices" || (active && session.mode === "VIDEO")) {
    const down = callEnd === "unavailable" || callEnd === "lost" ? callEnd : undefined;
    return (
      <Screen key="devices" title={t("title")}>
        {session && <Progress value={session.progress} />}
        {down && (
          <Alert
            tone="warning"
            title={t(`callEnd.${down}`)}
            action={
              <Button loading={busy} onClick={() => void toChat()}>
                {t("toChat")}
              </Button>
            }
          >
            {t("saved")}
          </Alert>
        )}
        <DevicesStep key={callEnd} onJoin={() => start("VIDEO")}>
          {!down && (
            <Button variant="outline" disabled={busy} onClick={() => void toChat()}>
              {t("useChat")}
            </Button>
          )}
        </DevicesStep>
        <ProblemAlert error={problem} />
        {otherWays()}
      </Screen>
    );
  }
  return (
    <Choose
      consents={consents}
      session={session}
      busy={busy}
      problem={problem}
      onChoose={choose}
      onType={() => void typeAnswers()}
    />
  );
}

function Finished() {
  const t = useTranslations("interview");
  const { advance } = useApplication();
  const { busy, problem, run } = useAction();
  return (
    <Screen title={t("finishedTitle")} lead={t("finishedBody")}>
      <ProblemAlert error={problem} />
      <Actions>
        <Button size="lg" loading={busy} onClick={() => void run(() => advance())}>
          {t("check")}
        </Button>
      </Actions>
    </Screen>
  );
}

/** How to answer: a call, a chat, or typing (CON-03). */
function Choose({
  consents,
  session,
  busy,
  problem,
  onChoose,
  onType,
}: {
  consents: Schemas["ConsentList"];
  session: Interview | null;
  busy: boolean;
  problem: ApiError | undefined;
  onChoose: (mode: Mode) => void;
  onType: () => void;
}) {
  const t = useTranslations("interview");
  const { application } = useApplication();
  const ai = granted(consents, "AI_INTERVIEW");
  const video = ai && granted(consents, "VIDEO_RECORDING");
  // Decided once, so leaving for the next step doesn't flash the words for correcting.
  const [correcting] = useState(application.next_step === "CONFIRM");
  const handedOff = session?.status === "HANDED_OFF";
  return (
    <Screen
      title={t(correcting ? "correctTitle" : "title")}
      lead={t(correcting ? "correctLead" : ai ? "lead" : "noAiLead")}
    >
      {handedOff && !correcting && (
        <Alert tone="success" title={t("handoffTitle")}>
          {t("handoffBody")}
        </Alert>
      )}
      {session && !handedOff && !correcting && (
        <Alert tone="info" title={t("resumeTitle")}>
          {t("saved")}
        </Alert>
      )}
      {session && !correcting && <Progress value={session.progress} />}
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,16rem),1fr))] gap-4">
        {ai && (
          <Way
            icon={<MessageSquareText aria-hidden className="size-5" />}
            title={t("chatTitle")}
            body={t("chatBody")}
          >
            <Button loading={busy} onClick={() => onChoose("CHAT")}>
              {t("useChat")}
            </Button>
          </Way>
        )}
        {ai && (
          <Way
            icon={<Video aria-hidden className="size-5" />}
            title={t("videoTitle")}
            body={t(video ? "videoBody" : "noVideo")}
          >
            {video && (
              <Button variant="outline" disabled={busy} onClick={() => onChoose("VIDEO")}>
                {t("useVideo")}
              </Button>
            )}
          </Way>
        )}
        {!correcting && (
          <Way
            icon={<PencilLine aria-hidden className="size-5" />}
            title={t("typeTitle")}
            body={t("typeBody")}
          >
            <Button variant={ai ? "outline" : "primary"} disabled={busy} onClick={onType}>
              {t("type")}
            </Button>
          </Way>
        )}
      </div>
      <ProblemAlert error={problem} />
      {correcting && (
        <div>
          <Link href="/apply/confirm" className={buttonClass({ variant: "outline" })}>
            {t("back")}
          </Link>
        </div>
      )}
    </Screen>
  );
}

function Way({
  icon,
  title,
  body,
  children,
}: {
  icon: ReactNode;
  title: string;
  body: string;
  children: ReactNode;
}) {
  return (
    <Card className="flex flex-col items-start gap-3 transition-shadow hover:shadow-sm">
      <span className="text-text-subtle">{icon}</span>
      <h2 className="text-base font-semibold">{title}</h2>
      <p className="text-sm text-text-muted">{body}</p>
      <div className="mt-auto pt-1">{children}</div>
    </Card>
  );
}

function OtherWays({
  busy,
  onType,
  first,
  children,
}: {
  busy: boolean;
  onType: () => void;
  first?: ReactNode;
  children: ReactNode;
}) {
  const t = useTranslations("interview");
  return (
    <section aria-label={t("other")} className="flex flex-wrap gap-2 border-t border-border pt-4">
      {first}
      <Button variant="ghost" disabled={busy} onClick={onType}>
        {t("type")}
      </Button>
      {children}
    </section>
  );
}

/** INT-09. The request is a normal answer in fixed words, which the API knows without an LLM. */
function AskForPerson({
  session,
  onDone,
}: {
  session: Interview;
  onDone: () => Promise<void>;
}) {
  const t = useTranslations("interview");
  const { api, application } = useApplication();
  return (
    <ConfirmButton
      variant="ghost"
      label={t("person")}
      title={t("person")}
      confirm={t("personConfirm")}
      onConfirm={async () => {
        await unwrap(
          api.POST("/api/v1/me/interviews/{interview_id}/turns", {
            params: { ...once(), path: { interview_id: session.id } },
            body: {
              client_turn_id: `w-${crypto.randomUUID()}`,
              text: t("personWords"),
              language: application.language,
            },
          }),
        );
        await onDone();
      }}
    >
      <p>{t("personBody")}</p>
    </ConfirmButton>
  );
}

