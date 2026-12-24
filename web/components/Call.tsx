"use client";
import { LiveKitRoom, RoomAudioRenderer, StartAudio, useLocalParticipant, useParticipants, useRoomContext } from "@livekit/components-react";
import { RoomEvent } from "livekit-client";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useReducer, useState } from "react";
import { initialState, reduce } from "@/lib/events";
import { Stage } from "./Stage";

const TOPIC = "groupcall";

export function Call({ room, needsPasscode }: { room: string; needsPasscode: boolean }) {
  const router = useRouter();
  const [session, setSession] = useState<{ url: string; token: string } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function join(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const { name, passcode } = Object.fromEntries(new FormData(e.currentTarget));
    setBusy(true);
    setError("");
    try {
      const res = await fetch("/api/token", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ room, name, passcode }),
      });
      const body = await res.json();
      if (res.ok) setSession(body);
      else setError(body.error);
    } catch {
      setError("Couldn't reach the server. Check your connection and try again.");
    }
    setBusy(false);
  }

  if (!session) {
    return (
      <main className="home">
        <h1>Join the call</h1>
        <p>Nova and Rex are AI participants. What you say is turned into text and sent to AI services so they can reply. Headphones work best.</p>
        <form onSubmit={join}>
          <label htmlFor="name">Your first name</label>
          <input id="name" name="name" required maxLength={40} autoComplete="given-name" autoFocus />
          {needsPasscode && (
            <>
              <label htmlFor="passcode">Call passcode</label>
              <input id="passcode" name="passcode" type="password" required autoComplete="off" />
            </>
          )}
          <div className="row">
            <button className="primary" disabled={busy}>{busy ? "Joining…" : "Join"}</button>
          </div>
          {error && <p role="alert" className="error">{error}</p>}
        </form>
      </main>
    );
  }
  return (
    <LiveKitRoom
      serverUrl={session.url} token={session.token} audio connect
      options={{ audioCaptureDefaults: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }}
      onDisconnected={() => router.push("/")}
      onError={(e) => { setSession(null); setError(`Couldn't join the call: ${e.message}`); }}
      onMediaDeviceFailure={() => setError("mic")}
    >
      <InCall micBlocked={error === "mic"} />
      <RoomAudioRenderer />
    </LiveKitRoom>
  );
}

function InCall({ micBlocked }: { micBlocked: boolean }) {
  const room = useRoomContext();
  const participants = useParticipants();
  const { localParticipant, isMicrophoneEnabled } = useLocalParticipant();
  const [state, dispatch] = useReducer(reduce, initialState);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const onData = (data: Uint8Array, from: { identity: string } | undefined, _k: unknown, topic?: string) => {
      // Only the conductor may drive this page, not other people in the call.
      if (topic !== TOPIC || !from || from.identity.startsWith("human-")) return;
      dispatch(JSON.parse(new TextDecoder().decode(data)));
    };
    room.on(RoomEvent.DataReceived, onData);
    return () => { room.off(RoomEvent.DataReceived, onData); };
  }, [room]);

  const people = participants
    .filter((p) => /^(human|ai)-/.test(p.identity)) // hides the conductor's own connection
    .map((p) => ({
      id: p.identity, name: p.name || "Guest", ai: p.identity.startsWith("ai-"),
      speaking: p.isSpeaking, micOff: !p.isMicrophoneEnabled,
    }))
    .sort((a, b) => Number(a.ai) - Number(b.ai));

  const muteAI = () =>
    localParticipant.publishData(
      new TextEncoder().encode(JSON.stringify({ type: "mute_ai", muted: !state.muted })),
      { reliable: true, topic: TOPIC },
    );
  async function invite() {
    await navigator.clipboard.writeText(location.href);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  const note = micBlocked
    ? "Your microphone is blocked. Allow it in the browser's address bar, then turn the mic on."
    : state.ready ? undefined : "Waiting for the AI participants. If they don't appear, check that the agent is running.";
  return (
    <Stage title="Group call" note={note} people={people} state={state}>
      <StartAudio label="Turn on sound" />
      <button onClick={() => localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled)}>
        {isMicrophoneEnabled ? "Mute my mic" : "Turn mic on"}
      </button>
      <button onClick={muteAI} disabled={!state.ready} aria-pressed={state.muted}>
        {state.muted ? "Unmute AI" : "Mute AI"}
      </button>
      <button onClick={invite}>{copied ? "Link copied" : "Copy invite link"}</button>
      <button className="danger" onClick={() => room.disconnect()}>Leave</button>
    </Stage>
  );
}
