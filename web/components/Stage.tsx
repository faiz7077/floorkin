"use client";
import { useEffect, useRef } from "react";
import { type CallState, median } from "@/lib/events";

export type Person = { id: string; name: string; ai: boolean; speaking: boolean; micOff?: boolean };

const OUTCOME = {
  speak: "Speaks", quiet: "Stays quiet", wait: "Waits", stop: "Stops", resume: "Carries on", error: "Problem",
} as const;

function useFollow(length: unknown) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    // Follow new entries unless the reader has scrolled up.
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 160) el.scrollTop = el.scrollHeight;
  }, [length]);
  return ref;
}

export function Stage(props: {
  title: string; note?: string; people: Person[]; state: CallState; children: React.ReactNode;
}) {
  const { people, state } = props;
  const interim = Object.entries(state.interim);
  const transcript = useFollow(state.lines.length + interim.map(([, t]) => t).join().length);
  const decisions = useFollow(state.decisions.at(-1)?.id);
  const typical = median(state.responses);

  return (
    <main className="call">
      <header>
        <h1>{props.title}</h1>
        {props.note && <p>{props.note}</p>}
      </header>

      <ul className="people">
        {people.map((p) => {
          const status = p.ai
            ? state.muted ? "muted" : state.states[p.name] ?? "listening"
            : p.speaking ? "speaking" : p.micOff ? "mic off" : "listening";
          return (
            <li key={p.id} className={`person ${p.ai ? "ai" : ""} ${status.replace(" ", "-")}`}>
              <span className="avatar" aria-hidden>{p.name.slice(0, 1).toUpperCase()}</span>
              <span className="name">{p.name}{p.ai && <small>AI</small>}</span>
              <span className="status">{status}</span>
            </li>
          );
        })}
      </ul>

      <section className="panel transcript" aria-label="Transcript">
        <h2>Transcript</h2>
        <div className="scroll" ref={transcript}>
          {!state.lines.length && !interim.length && <p className="empty">What people say appears here.</p>}
          {state.lines.map((l, i) => (
            <p key={i} className={l.ai ? "ai" : ""}>
              <b>{l.speaker}</b> {l.text}{l.cut && <em> cut off</em>}
            </p>
          ))}
          {interim.map(([speaker, text]) => <p key={speaker} className="interim"><b>{speaker}</b> {text}</p>)}
        </div>
      </section>

      <section className="panel decisions" aria-label="AI decisions">
        <h2>Why the AI did that{typical !== null && <span>typical reply {(typical / 1000).toFixed(1)}s</span>}</h2>
        <div className="scroll" ref={decisions}>
          {!state.decisions.length && <p className="empty">Each choice to speak or stay quiet appears here.</p>}
          {state.decisions.map((d) => (
            <p key={d.id} className={d.outcome}>
              <b>{d.agent ? `${d.agent} ` : ""}{d.agent ? OUTCOME[d.outcome].toLowerCase() : OUTCOME[d.outcome]}</b>
              <span>{d.why}</span>
            </p>
          ))}
        </div>
      </section>

      <footer>{props.children}</footer>
    </main>
  );
}
