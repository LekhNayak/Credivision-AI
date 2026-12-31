"use client";

import { Mic, MicOff, Volume2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { type ReactNode, type Ref, useEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/card";
import { Alert, SimulatedBadge } from "@/components/ui/status";
import type { Schemas } from "@/lib/api/client";
import { cx } from "@/lib/cx";
import { type CallEnd, type CallPhase, type Caption, useCall } from "./use-call";

type Join = Schemas["LiveKitJoin"];

function Stage({
  recording,
  name,
  badge,
  self,
  others,
}: {
  recording: boolean;
  name: string;
  badge?: ReactNode;
  self?: Ref<HTMLVideoElement>;
  others?: Ref<HTMLDivElement>;
}) {
  const t = useTranslations("call");
  return (
    <div className="relative flex h-80 items-center justify-center overflow-hidden rounded-lg bg-stage text-on-primary lg:h-[50dvh] lg:min-h-80">
      <p className="px-4 text-center text-sm">{name}</p>
      {others && <div ref={others} className="absolute inset-0 flex" />}
      {self && (
        <video
          ref={self}
          autoPlay
          muted
          playsInline
          aria-label={t("you")}
          className="absolute right-3 bottom-3 h-28 -scale-x-100 rounded-md"
        />
      )}
      <div className="absolute top-3 left-3 flex flex-wrap items-center gap-2">
        {recording && (
          <p className="flex items-center gap-1.5 rounded-full bg-bg px-2.5 py-0.5 text-xs font-medium text-text">
            <span aria-hidden className="size-2 animate-pulse rounded-full bg-danger" />
            <span>{t("recording")}</span>
          </p>
        )}
        {badge}
      </div>
    </div>
  );
}

/** Both speakers, newest last (VOI-05). */
function Captions({ lines }: { lines: Caption[] }) {
  const t = useTranslations("call");
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines]);
  return (
    <Panel className="bg-surface-raised p-3">
      <h2 className="mb-2 text-sm font-semibold">{t("captions")}</h2>
      <div
        ref={box}
        role="log"
        aria-label={t("captions")}
        tabIndex={0}
        className="flex max-h-48 min-h-16 flex-col gap-2 overflow-y-auto text-sm lg:max-h-96"
      >
        {lines.length === 0 && <p className="text-text-muted">{t("noCaptions")}</p>}
        {lines.map(({ id, mine, text }) => (
          <p key={id} className="animate-arrive">
            <span className="font-semibold">{t(mine ? "youSay" : "agentSays")}</span> <span>{text}</span>
          </p>
        ))}
      </div>
    </Panel>
  );
}

/** The picture on the left and the words on the right, or one above the other on a phone. */
function CallLayout({ picture, beside }: { picture: ReactNode; beside?: ReactNode }) {
  return (
    <div className={cx("grid gap-3 lg:gap-4", Boolean(beside) && "lg:grid-cols-[minmax(0,1fr)_--spacing(80)]")}>
      <div className="flex min-w-0 flex-col gap-3">{picture}</div>
      {beside && <div className="flex min-w-0 flex-col gap-3">{beside}</div>}
    </div>
  );
}

/** A connected LiveKit call. It reports once when the call is over, and the page decides. */
export function LiveCall({
  join,
  recording,
  withAgent,
  onReply,
  onEnd,
}: {
  join: Join;
  recording: boolean;
  withAgent: boolean;
  /** The assistant starts to speak, so the last answer has been saved. */
  onReply?: () => void;
  onEnd: (end: CallEnd) => void;
}) {
  const t = useTranslations("call");
  const call = useCall(join, withAgent);
  const { phase, speaking } = call;
  const latest = useRef({ onReply, onEnd });
  useEffect(() => {
    latest.current = { onReply, onEnd };
  });
  useEffect(() => {
    if (isOver(phase)) latest.current.onEnd(phase);
  }, [phase]);
  useEffect(() => {
    if (speaking) latest.current.onReply?.();
  }, [speaking]);

  const status =
    phase !== "live" ? phase : withAgent ? (speaking ? "speaking" : "listening") : "officer";
  return (
    <CallLayout
      beside={withAgent && <Captions lines={call.captions} />}
      picture={
        <>
          <Stage
            recording={recording && !isOver(phase)}
            name={t(withAgent ? "agent" : "officerName")}
            self={call.self}
            others={call.others}
          />
          <p role="status" className="text-sm font-medium">
            {t(`status.${status}`)}
          </p>
          {call.noDevices && (
            <Alert tone="warning" title={t("noDevicesTitle")}>
              {t("noDevicesBody")}
            </Alert>
          )}
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => void call.toggleMute()}>
              {call.muted ? <MicOff aria-hidden className="size-4" /> : <Mic aria-hidden className="size-4" />}
              {t(call.muted ? "unmute" : "mute")}
            </Button>
            {call.soundBlocked && (
              <Button onClick={() => void call.startSound()}>
                <Volume2 aria-hidden className="size-4" />
                {t("sound")}
              </Button>
            )}
          </div>
        </>
      }
    />
  );
}

function isOver(phase: CallPhase): phase is CallEnd {
  return phase === "unavailable" || phase === "lost" || phase === "ended";
}

/** No video server is configured, so nothing connects and the screen says so (MOC-01). */
export function SimulatedCall({
  recording,
  withAgent,
  question,
}: {
  recording: boolean;
  withAgent: boolean;
  question?: string;
}) {
  const t = useTranslations();
  return (
    <CallLayout
      picture={
        <Stage
          recording={recording}
          name={t("call.simulatedStage")}
          badge={<SimulatedBadge label={t("common.simulated")} />}
        />
      }
      beside={
        <>
          <Alert tone="info" title={t("call.simulatedTitle")}>
            {t(withAgent ? "call.simulatedInterview" : "call.simulatedOfficer")}
          </Alert>
          {question && <Captions lines={[{ id: "question", mine: false, text: question }]} />}
        </>
      }
    />
  );
}
