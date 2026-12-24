"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { floorOf, People } from "@/components/Stage";
import { useReplay } from "@/lib/replay";

export default function Home() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [run, setRun] = useState(0);
  function open(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const text = String(new FormData(e.currentTarget).get("link")).trim().toLowerCase();
    const room = text.match(/\/r\/([a-z0-9-]{3,40})/)?.[1] ?? text.match(/^[a-z0-9-]{3,40}$/)?.[0];
    if (room) router.push(`/r/${room}`);
    else setError("That doesn’t look like a call link. Paste the whole link you were sent.");
  }
  return (
    <main className="page home">
      <section className="pitch">
        <p className="brand">Floorkin</p>
        <h1>Group calls where the AI knows when to talk.</h1>
        <p>Nova and Rex join your call as two more voices. They answer when you need them, stay out of it when you don’t, and stop the moment you talk over them.</p>
        <div className="row">
          <button className="primary" onClick={() => router.push(`/r/call-${crypto.randomUUID().slice(0, 8)}`)}>Start a call</button>
          <Link className="button" href="/replay">Watch a sample call</Link>
        </div>
        <form onSubmit={open} className="open-link">
          <label htmlFor="link">Have a link?</label>
          <div className="row">
            <input id="link" name="link" required placeholder="Paste a call link" autoComplete="off" onChange={() => setError("")} />
            <button>Open</button>
          </div>
          {error && <p className="error" role="alert">{error}</p>}
        </form>
      </section>
      <Preview key={run} again={() => setRun(run + 1)} />
    </main>
  );
}

function Preview({ again }: { again: () => void }) {
  const { state, people, status } = useReplay();
  const [speaker, text] = Object.entries(state.interim).at(-1) ?? [state.lines.at(-1)?.speaker, state.lines.at(-1)?.text];
  return (
    <div className="preview" data-floor={floorOf(people, state).light} aria-label="A sample call, without sound" role="group">
      <div className="light" aria-hidden><i /><i /><i /><i /></div>
      <People people={people} state={state} />
      <p className="caption">{speaker ? <><b>{speaker}</b> {text}</> : "\u00a0"}</p>
      {status === "ended" && <button onClick={again}>Play again</button>}
    </div>
  );
}
