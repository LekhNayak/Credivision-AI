"use client";

import { MapPin, Video } from "lucide-react";
import { useTranslations } from "next-intl";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Alert } from "@/components/ui/status";
import { type Schemas, unwrap } from "@/lib/api/client";
import { cx } from "@/lib/cx";
import { once, useApplication } from "./context";
import { type CameraProblem, cameraProblem, readPosition, stopStream } from "./media";
import { FocusHeading, ProblemAlert, useAction } from "./parts";

/** Explains first, then asks the browser, once (CON-04, LOC-01). */
export function LocationStep({
  session,
  optional,
  onDone,
}: {
  session: Schemas["SessionType"];
  /** The interview can go on without a location. The officer's call can't. */
  optional?: boolean;
  onDone: () => Promise<unknown> | void;
}) {
  const t = useTranslations("location");
  const { api } = useApplication();
  const { busy, problem, run } = useAction();
  const [result, setResult] = useState<Schemas["DeviceCheckResult"]>();

  const check = (share: boolean) =>
    run(async () => {
      const position = share ? await readPosition() : null;
      const view = await unwrap(
        api.POST("/api/v1/me/device-checks", {
          params: once(),
          body: { session_type: session, ...position },
        }),
      );
      if (view.result !== "OK") setResult(view.result);
      if (view.result === "OK" || !optional) await onDone();
    });

  return (
    <Card className="flex flex-col gap-3">
      <MapPin aria-hidden className="size-5 text-text-subtle" />
      <FocusHeading>{t("title")}</FocusHeading>
      <p className="text-sm text-text-muted">{t(session === "KYC" ? "whyCall" : "why")}</p>
      <p className="text-sm text-text-muted">{t("once")}</p>
      {result && (
        <Alert tone="warning" title={t(`${result as "LOCATION_REVIEW" | "UNAVAILABLE"}.title`)}>
          {t(`${result as "LOCATION_REVIEW" | "UNAVAILABLE"}.${optional ? "interview" : "call"}`)}
        </Alert>
      )}
      <ProblemAlert error={problem} />
      <div className="flex flex-wrap gap-2">
        {result && optional ? (
          <Button loading={busy} onClick={() => void run(async () => onDone())}>
            {t("goOn")}
          </Button>
        ) : (
          <Button loading={busy} onClick={() => void check(true)}>
            {t(result ? "again" : "share")}
          </Button>
        )}
        {optional && !result && (
          <Button variant="outline" disabled={busy} onClick={() => void check(false)}>
            {t("skip")}
          </Button>
        )}
      </div>
    </Card>
  );
}

/** Shows a camera stream. The picture is mirrored, as people expect of themselves. */
export function Preview({ stream, label }: { stream: MediaStream; label: string }) {
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (video.current) video.current.srcObject = stream;
  }, [stream]);
  return (
    <video
      ref={video}
      autoPlay
      muted
      playsInline
      aria-label={label}
      // A fixed shape, so the layout doesn't depend on when the stream reports its size.
      className="aspect-4/3 max-h-80 w-full -scale-x-100 rounded-md bg-stage object-contain"
    />
  );
}

/** Explains the camera and microphone, asks for them, and shows a preview before the call. */
export function DevicesStep({
  onJoin,
  children,
}: {
  onJoin: () => Promise<unknown>;
  /** Other ways to go on, such as chat. */
  children?: ReactNode;
}) {
  const t = useTranslations("devices");
  const { busy, problem, run } = useAction();
  const [stream, setStream] = useState<MediaStream>();
  const [failed, setFailed] = useState<CameraProblem>();
  useEffect(() => () => stopStream(stream), [stream]);
  const opening = useRef(false);

  const open = async () => {
    if (opening.current) return; // a double press would open a second stream
    opening.current = true;
    setFailed(undefined);
    try {
      setStream(await navigator.mediaDevices.getUserMedia({ video: true, audio: true }));
    } catch (error) {
      setFailed(cameraProblem(error));
    }
    opening.current = false;
  };
  const join = () => {
    stopStream(stream); // some phones can't open the camera twice
    void run(onJoin).then((joined) => joined || setStream(undefined));
  };

  return (
    <Card className={cx("grid items-center gap-4 lg:gap-6", stream && "lg:grid-cols-2")}>
      {stream && (
        <div className="animate-arrive">
          <Preview stream={stream} label={t("preview")} />
        </div>
      )}
      <div className="flex flex-col gap-3">
        <Video aria-hidden className="size-5 text-text-subtle" />
        <FocusHeading>{t("title")}</FocusHeading>
        <p className="text-sm text-text-muted">{t(stream ? "ready" : "why")}</p>
        {failed && (
          <Alert tone="danger" title={t(`${failed}.title`)}>
            {t(`${failed}.body`)}
          </Alert>
        )}
        <ProblemAlert error={problem} />
        <div className="flex flex-wrap gap-2">
          {stream ? (
            <Button loading={busy} onClick={join}>
              {t("join")}
            </Button>
          ) : (
            <Button loading={busy} onClick={() => void open()}>
              {t(failed ? "again" : "turnOn")}
            </Button>
          )}
          {children}
        </div>
      </div>
    </Card>
  );
}
