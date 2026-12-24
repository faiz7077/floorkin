"use client";
import Link from "next/link";
import { createAudioAnalyser, createLocalAudioTrack, type LocalAudioTrack, Room } from "livekit-client";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { MIC_HELP, type MicProblem, micProblem } from "@/lib/mic";
import { Icon } from "./Icon";

export type JoinDetails = { name: string; passcode: string; micOn: boolean; deviceId?: string };

/** The page before the call: your name, and a microphone you can see working. */
export function Lobby({ needsPasscode, busy, error, onJoin }: {
  needsPasscode: boolean; busy: boolean; error: string; onJoin: (d: JoinDetails) => void;
}) {
  const [micOn, setMicOn] = useState(true);
  const [track, setTrack] = useState<LocalAudioTrack | null>(null);
  const [problem, setProblem] = useState<MicProblem | null>(null);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState<string>();
  const [name, setName] = useState("");
  const meter = useRef<HTMLDivElement>(null);
  const latest = useRef(0);

  const test = useCallback(async (id?: string) => {
    const mine = ++latest.current;
    const slow = setTimeout(() => mine === latest.current && setProblem("waiting"), 4000);
    try {
      const t = await createLocalAudioTrack({ deviceId: id, echoCancellation: true, noiseSuppression: true });
      if (mine !== latest.current) return void t.stop(); // closed or switched while the browser asked
      setTrack(t);
      setMicOn(true);
      setProblem(null);
      setDevices((await Room.getLocalDevices("audioinput", false)).filter((d) => d.deviceId));
      setDeviceId(id ?? (await t.getDeviceId()));
    } catch (e) {
      if (mine === latest.current) { setProblem(micProblem(e)); setMicOn(false); }
    } finally {
      clearTimeout(slow);
    }
  }, []);

  useEffect(() => {
    setName(localStorage.getItem("floorkin-name") ?? "");
    // Only start by itself if the person has already allowed this site to use the mic.
    navigator.permissions?.query({ name: "microphone" as PermissionName })
      .then((p) => p.state === "granted" && test()).catch(() => {});
    return () => { latest.current = -1; };
  }, [test]);

  useEffect(() => {
    if (!track) return;
    const { calculateVolume, cleanup } = createAudioAnalyser(track, { minDecibels: -90, maxDecibels: -30 });
    const timer = setInterval(() => meter.current?.style.setProperty("--level", String(Math.min(1, calculateVolume() * 2.5))), 60);
    return () => { clearInterval(timer); void cleanup(); track.stop(); };
  }, [track]);

  function off() {
    latest.current++;
    setTrack(null);
    setMicOn(false);
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const passcode = String(new FormData(e.currentTarget).get("passcode") ?? "");
    localStorage.setItem("floorkin-name", name.trim());
    onJoin({ name: name.trim(), passcode, micOn, deviceId });
  }

  return (
    <main className="page">
      <div className="light" aria-hidden><i /><i /><i /><i /></div>
      <form className="lobby glass" onSubmit={submit}>
        <h1>Ready to join?</h1>
        <div className="field">
          <label htmlFor="name">Your first name</label>
          <input id="name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={40} autoComplete="given-name" autoFocus />
          <small>Nova and Rex use it when they talk to you.</small>
        </div>
        {needsPasscode && (
          <div className="field">
            <label htmlFor="passcode">Call passcode</label>
            <input id="passcode" name="passcode" type="password" required autoComplete="off" />
          </div>
        )}
        <div className="field">
          <span className="label" id="mic-label">Microphone</span>
          <div className="mic-check" role="group" aria-labelledby="mic-label">
            <button type="button" className={`round ${micOn ? "" : "off"}`} aria-pressed={micOn}
              aria-label={micOn ? "Join with your mic off" : "Join with your mic on"}
              onClick={() => (micOn && track ? off() : test(deviceId))}>
              <Icon name={micOn ? "mic" : "micOff"} />
            </button>
            {track
              ? <div className="meter" ref={meter} role="img" aria-label="Microphone level"><i /></div>
              : <button type="button" className="plain" onClick={() => test(deviceId)}>{micOn ? "Test your mic" : "You’ll join muted. Turn mic on"}</button>}
          </div>
          {track && devices.length > 1 && (
            <select aria-label="Choose a microphone" value={deviceId} onChange={(e) => test(e.target.value)}>
              {devices.map((d) => <option key={d.deviceId} value={d.deviceId}>{d.label || "Microphone"}</option>)}
            </select>
          )}
          {problem && <p className="error" role="alert">{MIC_HELP[problem]}{problem !== "waiting" && " You can still join, listen and type."}</p>}
        </div>
        <button className="primary" disabled={busy}>{busy ? "Joining…" : "Join call"}</button>
        {error && <p className="error" role="alert">{error}</p>}
        <p className="fine">Nova and Rex are AI. Speech is turned into text by AI services so they can reply, and the text isn’t saved by Floorkin after the call. Headphones stop the AIs from hearing themselves.</p>
        <Link href="/" className="plain">Back to home</Link>
      </form>
    </main>
  );
}
