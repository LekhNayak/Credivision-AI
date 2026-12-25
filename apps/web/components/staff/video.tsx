"use client";

/** The officer's side of the call. livekit-client loads only for a real room. */
import { type RefObject, useEffect, useState } from "react";
import { Alert, SimulatedBadge } from "@/components/ui/status";
import type { Schemas } from "@/lib/api/client";

export function CallVideo({
  join,
  applicantVideo,
}: {
  join: Schemas["LiveKitJoin"];
  applicantVideo: RefObject<HTMLVideoElement | null>;
}) {
  const [problem, setProblem] = useState<string>();
  const [recording, setRecording] = useState(false);
  // Each poll brings a fresh token. The first one is enough for this room.
  const [first] = useState(join);

  useEffect(() => {
    if (first.simulated) return;
    let leave: (() => void) | undefined;
    let gone = false;
    void (async () => {
      try {
        const { Room, RoomEvent, Track } = await import("livekit-client");
        const room = new Room();
        room.on(RoomEvent.TrackSubscribed, (track) => {
          if (track.kind === Track.Kind.Video && applicantVideo.current) {
            track.attach(applicantVideo.current);
          } else if (track.kind === Track.Kind.Audio) track.attach();
        });
        room.on(RoomEvent.RecordingStatusChanged, setRecording);
        room.on(RoomEvent.Disconnected, () => setProblem("The call disconnected."));
        await room.connect(first.url, first.token);
        setRecording(room.isRecording);
        leave = () => {
          room.removeAllListeners();
          void room.disconnect();
        };
        if (gone) return leave();
        await room.localParticipant.enableCameraAndMicrophone();
      } catch {
        setProblem("The call could not start. Check the camera and microphone permissions.");
      }
    })();
    return () => {
      gone = true;
      leave?.();
    };
  }, [first, applicantVideo]);

  if (first.simulated) {
    return (
      <div className="flex aspect-video flex-col items-center justify-center gap-2 rounded-md border border-border bg-surface-sunken p-4 text-center">
        <SimulatedBadge label="Simulated call" />
        <p className="text-sm text-text-muted">
          No video server is configured, so there is no live picture. Upload the two captures below.
        </p>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <video
        ref={applicantVideo}
        autoPlay
        playsInline
        aria-label="Applicant's live video"
        className="aspect-video w-full rounded-md bg-stage"
      />
      {!recording && !problem && (
        <Alert tone="warning" title="The recording hasn't started yet.">
          It starts after the applicant joins. Wait for it, or the call can&apos;t be audited.
        </Alert>
      )}
      {problem && <Alert tone="danger" title={problem} />}
    </div>
  );
}

/** One still picture from the live video, or nothing while there is no picture. */
export function frameOf(video: HTMLVideoElement | null): Promise<File> {
  const canvas = document.createElement("canvas");
  canvas.width = video?.videoWidth ?? 0;
  canvas.height = video?.videoHeight ?? 0;
  return new Promise((resolve, reject) => {
    const fail = () => reject(new Error("There is no live picture to capture yet."));
    if (!video || !canvas.width) return fail();
    canvas.getContext("2d")?.drawImage(video, 0, 0);
    canvas.toBlob(
      (blob) => (blob ? resolve(new File([blob], "frame.jpg", { type: "image/jpeg" })) : fail()),
      "image/jpeg",
      0.92,
    );
  });
}
