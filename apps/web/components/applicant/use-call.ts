"use client";

import type { Room } from "livekit-client";
import { useEffect, useRef, useState } from "react";
import type { Schemas } from "@/lib/api/client";

/** VOI-08: chat is offered if no agent has answered by then. */
export const AGENT_WAIT_MS = 10_000;

export type CallEnd = "unavailable" | "lost" | "ended";
export type CallPhase = "connecting" | "live" | "reconnecting" | CallEnd;
export type Caption = { id: string; mine: boolean; text: string };
type AgentStatus = "ready" | "listening" | "speaking" | "unavailable" | "ended";

/**
 * One LiveKit call. In an interview the voice agent reports its state in the participant
 * attribute `cv_status`. In a KYC call the other side is the officer, so there is no such state.
 */
export function useCall(join: Schemas["LiveKitJoin"], withAgent: boolean) {
  const [{ url, token }] = useState(join); // a newer token must not restart a running call
  const [phase, setPhase] = useState<CallPhase>("connecting");
  const [speaking, setSpeaking] = useState(false);
  const [captions, setCaptions] = useState<Caption[]>([]);
  const [muted, setMuted] = useState(false);
  const [soundBlocked, setSoundBlocked] = useState(false);
  const [noDevices, setNoDevices] = useState(false);
  const room = useRef<Room>(null);
  const self = useRef<HTMLVideoElement>(null);
  const others = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let over = false;
    let answered = !withAgent;
    let connected = false;
    let current: Room | undefined;

    const finish = (end: CallEnd) => {
      if (over) return;
      over = true;
      clearTimeout(timer);
      setPhase(end);
      void current?.disconnect();
    };
    const timer = setTimeout(() => answered || finish("unavailable"), AGENT_WAIT_MS);

    const agentSays = (status: string | undefined) => {
      if (over || !withAgent || !status) return;
      if (status === "unavailable" || status === "ended") return finish(status);
      answered = true;
      setSpeaking((status as AgentStatus) === "speaking");
    };
    const caption = (line: Caption) =>
      setCaptions((lines) =>
        lines.some(({ id }) => id === line.id)
          ? lines.map((old) => (old.id === line.id ? line : old))
          : [...lines, line],
      );

    const connect = async () => {
      const { Room: LiveKitRoom, RoomEvent, Track } = await import("livekit-client");
      if (over) return;
      const live = new LiveKitRoom({ adaptiveStream: true, dynacast: true });
      current = room.current = live;
      live
        .on(RoomEvent.TrackSubscribed, (track) => {
          const element = track.attach();
          element.className = "size-full object-contain";
          others.current?.append(element);
        })
        .on(RoomEvent.TrackUnsubscribed, (track) => track.detach().forEach((el) => el.remove()))
        .on(RoomEvent.ParticipantAttributesChanged, (changed) => agentSays(changed.cv_status))
        .on(RoomEvent.ParticipantConnected, (who) => agentSays(who.attributes.cv_status))
        .on(RoomEvent.ParticipantDisconnected, () => withAgent && finish("unavailable"))
        .on(RoomEvent.Reconnecting, () => over || setPhase("reconnecting"))
        .on(RoomEvent.Reconnected, () => over || setPhase("live"))
        .on(RoomEvent.Disconnected, () => finish(connected ? "lost" : "unavailable"))
        .on(RoomEvent.AudioPlaybackStatusChanged, () => setSoundBlocked(!live.canPlaybackAudio));
      live.registerTextStreamHandler("lk.transcription", async (reader, who) => {
        const id = reader.info.attributes?.["lk.segment_id"] ?? reader.info.id;
        const mine = who.identity === live.localParticipant.identity;
        let text = "";
        try {
          for await (const part of reader) caption({ id, mine, text: (text += part) });
        } catch {
          // The stream broke off. What arrived stays on screen.
        }
      });
      await live.connect(url, token);
      if (over) return void live.disconnect();
      connected = true;
      setPhase("live");
      for (const who of live.remoteParticipants.values()) agentSays(who.attributes.cv_status);
      try {
        await live.localParticipant.enableCameraAndMicrophone();
      } catch {
        setNoDevices(true);
      }
      if (over) return;
      const camera = live.localParticipant.getTrackPublication(Track.Source.Camera)?.track;
      if (self.current) camera?.attach(self.current);
    };
    connect().catch(() => finish("unavailable"));

    return () => {
      over = true;
      clearTimeout(timer);
      void current?.disconnect();
    };
  }, [url, token, withAgent]);

  return {
    phase,
    speaking,
    captions,
    muted,
    soundBlocked,
    noDevices,
    self,
    others,
    toggleMute: async () => {
      await room.current?.localParticipant.setMicrophoneEnabled(muted);
      setMuted(!muted);
    },
    startSound: () => room.current?.startAudio(),
  };
}
