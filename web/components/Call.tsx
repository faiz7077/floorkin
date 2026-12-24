"use client";
import { RoomAudioRenderer, RoomContext, useAudioPlayback, useConnectionState, useMediaDeviceSelect, useParticipants } from "@livekit/components-react";
import { ConnectionQuality, ConnectionState, DisconnectReason, type Participant, Room, RoomEvent } from "livekit-client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { type CallState, download, initialState, reduce, TOPIC, type Trouble } from "@/lib/events";
import { MIC_HELP, useMic } from "@/lib/mic";
import { Icon } from "./Icon";
import { type JoinDetails, Lobby } from "./Lobby";
import { Panel, type Person, Stage } from "./Stage";

const TROUBLE: Record<Trouble, string> = {
  credit: "This app’s AI credit is used up, so Nova and Rex can’t listen or reply. You can keep talking to each other.",
  hear: "Speech recognition dropped out for a moment. If Nova or Rex missed something, say it again.",
  reply: "The AI couldn’t reply that time. Try asking again.",
  notes: "The notes couldn’t be written. Try again in a moment.",
};
const WAKE_AFTER = 10_000; // the server only asks again if the last request got stuck
const SLOW_AFTER = 25_000;

type Session = { room: Room; token: string; micOn: boolean; since: number };

export function Call({ room: roomName, needsPasscode }: { room: string; needsPasscode: boolean }) {
  const [session, setSession] = useState<Session | null>(null);
  const [ended, setEnded] = useState<{ why: string; minutes: number } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [state, dispatch] = useReducer(reduce, initialState);
  const joining = useRef(false);

  async function join({ name, passcode, micOn, deviceId }: JoinDetails) {
    if (joining.current) return;
    joining.current = true;
    setBusy(true);
    setError("");
    try {
      const res = await fetch("/api/token", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ room: roomName, name, passcode }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.error);
      const room = new Room({
        audioCaptureDefaults: { deviceId, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        // Muting really lets go of the microphone, so the browser's recording light goes off too.
        publishDefaults: { stopMicTrackOnMute: true },
      });
      room.on(RoomEvent.DataReceived, (data, from, _kind, topic) => {
        // Only the conductor may drive this page, not other people in the call.
        if (topic !== TOPIC || !from || from.identity.startsWith("human-")) return;
        try { dispatch(JSON.parse(new TextDecoder().decode(data))); } catch { /* not for us */ }
      });
      const since = Date.now();
      await room.connect(body.url, body.token).catch((e) => {
        throw new Error(/full|limit|max/i.test(String(e?.message))
          ? "This call is full. Up to 5 people can join."
          : "Couldn’t connect to the call. Check your connection and try again.");
      });
      room.on(RoomEvent.Disconnected, (reason) => {
        setSession(null);
        setEnded({
          why: reason === DisconnectReason.CLIENT_INITIATED ? "You left the call"
            : reason === DisconnectReason.ROOM_DELETED ? "The call has ended" : "The connection was lost",
          minutes: Math.max(1, Math.round((Date.now() - since) / 60_000)),
        });
      });
      setEnded(null);
      setSession({ room, token: body.token, micOn, since });
    } catch (e) {
      setError(e instanceof TypeError || e instanceof SyntaxError
        ? "Couldn’t reach the server. Check your connection and try again."
        : (e as Error).message);
    }
    joining.current = false;
    setBusy(false);
  }

  if (ended) {
    return (
      <main className="page">
        <div className="light" aria-hidden><i /><i /><i /><i /></div>
        <section className="lobby glass">
          <h1>{ended.why}</h1>
          <p>{ended.minutes} {ended.minutes === 1 ? "minute" : "minutes"}. {state.lines.length ? "The transcript is only on this page, so download it if you want to keep it." : "Nothing was said, so there’s no transcript."}</p>
          {state.notes.text && <div className="notes">{state.notes.text}</div>}
          <button className="primary" onClick={() => setEnded(null)}>Rejoin</button>
          {state.lines.length > 0 && <button onClick={() => download("Floorkin call", state)}><Icon name="download" />Download transcript</button>}
          <Link href="/" className="plain">Back to home</Link>
        </section>
      </main>
    );
  }
  if (!session) return <Lobby needsPasscode={needsPasscode} busy={busy} error={error} onJoin={join} />;
  return (
    <RoomContext.Provider value={session.room}>
      <InCall session={session} state={state} />
      <RoomAudioRenderer />
    </RoomContext.Provider>
  );
}

function InCall({ session, state }: { session: Session; state: CallState }) {
  const { room } = session;
  const mic = useMic(room, session.micOn);
  const connection = useConnectionState(room);
  const sound = useAudioPlayback(room);
  const participants = useParticipants({ updateOnlyOn: [
    RoomEvent.ActiveSpeakersChanged, RoomEvent.TrackMuted, RoomEvent.TrackUnmuted, RoomEvent.LocalTrackPublished,
    RoomEvent.LocalTrackUnpublished, RoomEvent.TrackPublished, RoomEvent.TrackUnpublished, RoomEvent.ConnectionQualityChanged,
  ] });
  const [invited, setInvited] = useState<"" | "copied" | "failed">("");
  const [hiddenTrouble, hideTrouble] = useState<number>();

  const send = useCallback((message: object) => {
    room.localParticipant
      .publishData(new TextEncoder().encode(JSON.stringify(message)), { reliable: true, topic: TOPIC })
      .catch(() => {}); // the reconnecting notice already says why
  }, [room]);

  const humans = participants.filter((p) => p.identity.startsWith("human-"));
  const aiHere = participants.some((p) => p.identity.startsWith("ai-"));
  const ready = state.ready && aiHere;
  const online = connection === ConnectionState.Connected;

  // Ask for the state of the call until it arrives, and again after a dropped connection.
  useEffect(() => {
    if (!online) return;
    send({ type: "hello" });
    if (ready) return;
    const timer = setInterval(() => send({ type: "hello" }), 3000);
    return () => clearInterval(timer);
  }, [online, ready, send]);

  // If the AIs are missing, one person's page asks the server to bring them back.
  const wake = useCallback(
    () => fetch("/api/wake", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: session.token }) }).catch(() => {}),
    [session.token],
  );
  const first = humans.map((p) => p.identity).sort()[0] === room.localParticipant.identity;
  useEffect(() => {
    if (!online || aiHere || state.asleep || !first) return;
    const timer = setInterval(wake, WAKE_AFTER);
    return () => clearInterval(timer);
  }, [online, aiHere, state.asleep, first, wake]);

  const [slow, setSlow] = useState(false);
  useEffect(() => {
    setSlow(false);
    if (!online || ready || state.asleep) return;
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER);
    return () => clearTimeout(timer);
  }, [online, ready, state.asleep]);

  // M mutes and unmutes, unless the person is typing.
  const { toggle } = mic;
  const toggleRef = useRef(toggle);
  toggleRef.current = toggle;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement).closest?.("input, select, textarea");
      if (e.key.toLowerCase() === "m" && !e.repeat && !typing && !e.metaKey && !e.ctrlKey && !e.altKey) toggleRef.current();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Keep a phone's screen on, because locking it can cut the microphone.
  useEffect(() => {
    let lock: WakeLockSentinel | undefined;
    let over = false;
    const keep = () => {
      if (document.visibilityState === "visible") {
        navigator.wakeLock?.request("screen").then((l) => { if (over) void l.release(); else lock = l; }).catch(() => {});
      }
    };
    keep();
    document.addEventListener("visibilitychange", keep);
    return () => { over = true; document.removeEventListener("visibilitychange", keep); void lock?.release(); };
  }, []);

  const levels = useMemo(() => new WeakMap<Participant, () => number>(), []);
  const people = participants
    .filter((p) => /^(human|ai)-/.test(p.identity)) // hides the conductor's own connection
    .map((p): Person => {
      if (!levels.has(p)) levels.set(p, () => p.audioLevel);
      const you = p === room.localParticipant;
      return {
        id: p.identity, name: state.names[p.identity] ?? (p.name || "Guest"), ai: p.identity.startsWith("ai-"), you,
        speaking: p.isSpeaking, micOff: you ? !mic.on : !p.isMicrophoneEnabled,
        weak: p.connectionQuality === ConnectionQuality.Poor || p.connectionQuality === ConnectionQuality.Lost,
        level: levels.get(p),
      };
    })
    .sort((a, b) => Number(a.ai) - Number(b.ai) || Number(!!b.you) - Number(!!a.you) || (a.ai ? a.name.localeCompare(b.name) : 0));

  async function invite() {
    const url = location.href;
    try {
      if (navigator.share && matchMedia("(pointer: coarse)").matches) return await navigator.share({ title: "Join my Floorkin call", url });
      await navigator.clipboard.writeText(url);
      setInvited("copied");
    } catch (e) {
      if ((e as Error).name === "AbortError") return; // they closed the share sheet
      setInvited("failed");
    }
    setTimeout(() => setInvited(""), 2500);
  }

  const trouble = state.trouble && state.trouble.id !== hiddenTrouble ? state.trouble : null;
  const notices = [
    !online && <p key="net" role="status" className="notice bad">Connection dropped. Reconnecting…</p>,
    !sound.canPlayAudio && <p key="sound" role="alert" className="notice"><span>Your browser has paused the sound.</span><button onClick={() => sound.startAudio()}>Turn on sound</button></p>,
    mic.problem && <p key="mic" role="alert" className="notice bad"><span>{MIC_HELP[mic.problem]}</span><button className="round small" aria-label="Dismiss" onClick={mic.dismiss}><Icon name="close" /></button></p>,
    trouble && <p key="ai" role="alert" className="notice bad"><span>{TROUBLE[trouble.code]}</span><button className="round small" aria-label="Dismiss" onClick={() => hideTrouble(trouble.id)}><Icon name="close" /></button></p>,
    online && state.asleep && !aiHere && <p key="asleep" role="status" className="notice"><span>Nova and Rex left because nobody had spoken for a while.</span><button onClick={wake}>Bring them back</button></p>,
    online && !ready && !state.asleep && <p key="wait" role="status" className="notice">{slow ? "Nova and Rex are taking longer than usual. They may be busy in other calls, and will join when they’re free. You can talk in the meantime." : "Nova and Rex are on their way. This can take up to 20 seconds."}</p>,
  ].filter(Boolean);

  return (
    <Stage
      title="Floorkin" people={people} state={{ ...state, ready }}
      note={<><span className="count">{humans.length} of 5 people</span>{notices.length > 0 && <div className="notices">{notices}</div>}</>}
      panel={<Panel state={{ ...state, ready }} onSay={(text) => send({ type: "say", text })} onNotes={() => send({ type: "notes" })} onDownload={() => download("Floorkin call", state)} />}
    >
      <div className="split">
        <button className={`mic ${mic.on ? "" : "off"}`} onClick={mic.toggle} aria-pressed={mic.on} aria-busy={mic.pending}
          title="Shortcut: M" aria-label={mic.on ? "Mute your microphone" : "Turn your microphone on"}>
          <Icon name={mic.on ? "mic" : "micOff"} /><span>{mic.pending ? (mic.on ? "Muting…" : "Starting…") : mic.on ? "Mic on" : "Muted"}</span>
        </button>
        <DevicePicker room={room} />
      </div>
      <button onClick={() => send({ type: "mute_ai", muted: !state.muted })} disabled={!ready} aria-pressed={state.muted} className={state.muted ? "off" : ""}
        aria-label={state.muted ? "Let the AIs speak" : "Keep the AIs quiet"}>
        <Icon name={state.muted ? "aiOff" : "ai"} /><span>{state.muted ? "AI quiet" : "AI on"}</span>
      </button>
      <button onClick={invite} aria-label="Invite people">
        <Icon name="invite" /><span aria-live="polite">{invited === "copied" ? "Link copied" : invited === "failed" ? "Copy the address" : "Invite"}</span>
      </button>
      <button className="danger" onClick={() => room.disconnect()} aria-label="Leave the call"><Icon name="leave" /><span>Leave</span></button>
    </Stage>
  );
}

function DevicePicker({ room }: { room: Room }) {
  const { devices, activeDeviceId, setActiveMediaDevice } = useMediaDeviceSelect({ kind: "audioinput", room, requestPermissions: false });
  const named = devices.filter((d) => d.deviceId && d.label);
  if (named.length < 2) return null;
  return (
    <label className="picker" title="Choose a microphone">
      <Icon name="chevron" />
      <select aria-label="Choose a microphone" value={activeDeviceId} onChange={(e) => setActiveMediaDevice(e.target.value).catch(() => {})}>
        {named.map((d) => <option key={d.deviceId} value={d.deviceId}>{d.label}</option>)}
      </select>
    </label>
  );
}
