"use client";
import { ConnectionState, MediaDeviceFailure, type Room, RoomEvent } from "livekit-client";
import { useCallback, useEffect, useRef, useState } from "react";

export type MicProblem = "blocked" | "missing" | "busy" | "lost" | "silent" | "waiting" | "unsupported" | "failed";

export const MIC_HELP: Record<MicProblem, string> = {
  blocked: "Your browser is blocking the microphone. Allow it from the icon beside the web address, then turn the mic on.",
  missing: "No microphone found. Plug one in or connect your headset, then turn the mic on.",
  busy: "Another app is using your microphone. Close it, then turn the mic on.",
  lost: "Your microphone was disconnected, so you're muted. Turn it on again when you're ready.",
  silent: "Your mic is on, but no sound is coming through. Check that it isn't muted on the headset or in your system settings.",
  waiting: "Your browser is asking to use the microphone. Look for its message near the web address and choose Allow.",
  unsupported: "This browser can't use the microphone here. Open the link in Chrome, Safari, Edge or Firefox.",
  failed: "The microphone didn't start. Try again, or pick another one.",
};

export function micProblem(e: unknown): MicProblem {
  if (typeof navigator !== "undefined" && !navigator.mediaDevices) return "unsupported";
  switch (MediaDeviceFailure.getFailure(e)) {
    case MediaDeviceFailure.PermissionDenied: return "blocked";
    case MediaDeviceFailure.NotFound: return "missing";
    case MediaDeviceFailure.DeviceInUse: return "busy";
    default: return "failed";
  }
}

/**
 * The person's own microphone. What they last asked for always wins: quick repeated presses settle
 * on the final one, and nothing else (a reconnect, a new device) turns the mic on for them.
 */
export function useMic(room: Room, startOn: boolean) {
  const me = room.localParticipant;
  const [on, setOn] = useState(me.isMicrophoneEnabled);
  const [pending, setPending] = useState(false);
  const [problem, setProblem] = useState<MicProblem | null>(null);
  const wanted = useRef(startOn);
  const working = useRef(false);

  const set = useCallback(async (value: boolean) => {
    wanted.current = value;
    if (working.current) return; // the loop below will notice
    working.current = true;
    setPending(true);
    setProblem(null);
    const slow = setTimeout(() => setProblem("waiting"), 4000);
    let failure: MicProblem | null = null;
    try {
      while (me.isMicrophoneEnabled !== wanted.current) await me.setMicrophoneEnabled(wanted.current);
    } catch (e) {
      wanted.current = false;
      failure = micProblem(e);
    }
    clearTimeout(slow);
    setProblem(failure);
    working.current = false;
    setOn(me.isMicrophoneEnabled);
    setPending(false);
  }, [me]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const gone = () => wanted.current && !me.isMicrophoneEnabled && !working.current && room.state === ConnectionState.Connected;
    const check = () => {
      setOn(me.isMicrophoneEnabled);
      clearTimeout(timer);
      // A reconnect takes the mic away for a moment and brings it back, so only call it lost if it
      // stays away.
      if (gone()) {
        timer = setTimeout(() => {
          if (!gone()) return;
          wanted.current = false;
          setProblem("lost");
        }, 1500);
      }
    };
    const silent = () => setProblem("silent");
    const heard = () => { if (me.isSpeaking) setProblem((p) => (p === "silent" ? null : p)); };
    room.on(RoomEvent.Reconnected, check).on(RoomEvent.TrackMuted, check).on(RoomEvent.TrackUnmuted, check)
      .on(RoomEvent.LocalTrackPublished, check).on(RoomEvent.LocalTrackUnpublished, check)
      .on(RoomEvent.LocalAudioSilenceDetected, silent).on(RoomEvent.ActiveSpeakersChanged, heard);
    if (wanted.current) set(true);
    return () => {
      clearTimeout(timer);
      room.off(RoomEvent.Reconnected, check).off(RoomEvent.TrackMuted, check).off(RoomEvent.TrackUnmuted, check)
        .off(RoomEvent.LocalTrackPublished, check).off(RoomEvent.LocalTrackUnpublished, check)
        .off(RoomEvent.LocalAudioSilenceDetected, silent).off(RoomEvent.ActiveSpeakersChanged, heard);
    };
  }, [room, me, set]);

  return { on, pending, problem, set, toggle: () => set(!wanted.current), dismiss: () => setProblem(null) };
}
