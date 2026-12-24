"use client";
import { useEffect, useRef, useState } from "react";
import { type CallState, median } from "@/lib/events";
import { Icon } from "./Icon";

export type Person = {
  id: string; name: string; ai: boolean; speaking: boolean; micOff?: boolean; you?: boolean; weak?: boolean;
  level?: () => number; // how loud they are right now, 0 to 1
};

const OUTCOME = {
  speak: "speaks", quiet: "stays quiet", wait: "waits", stop: "stops", resume: "carries on", error: "had a problem",
} as const;
const list = new Intl.ListFormat("en");

function useFollow(change: unknown) {
  const ref = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  useEffect(() => {
    // Follow new entries unless the reader has scrolled up.
    if (ref.current && following.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [change]);
  const onScroll = () => {
    const el = ref.current;
    if (el) following.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  };
  return { ref, onScroll };
}

/** Who has the floor, in words and as the colour of the room's light. */
export function floorOf(people: Person[], state: CallState): { light: string; main: string; why: string } {
  const last = state.decisions.at(-1);
  const why = last ? last.why.charAt(0).toUpperCase() + last.why.slice(1) : "";
  const quiet = last?.outcome === "quiet" || last?.outcome === "stop" || last?.outcome === "error";
  const talking = people.filter((p) => !p.ai && p.speaking).map((p) => (p.you ? "You" : p.name));
  const agent = people.find((p) => p.ai && state.states[p.name] === "speaking");
  if (talking.length) {
    const plural = talking.length > 1 || talking[0] === "You";
    return { light: "human", main: `${list.format(talking)} ${plural ? "have" : "has"} the floor`, why: "" };
  }
  if (agent) return { light: agent.name.toLowerCase(), main: `${agent.name} has the floor`, why };
  const next = people.find((p) => p.ai && state.states[p.name] === "thinking");
  if (next) return { light: next.name.toLowerCase(), main: `${next.name} is about to speak`, why };
  return { light: "open", main: "The floor is open", why: quiet ? why : "" };
}

/** Speech arrives in pieces. Show what one person says in a row as one entry. */
function turns(lines: CallState["lines"]): CallState["lines"] {
  const out: CallState["lines"] = [];
  for (const l of lines) {
    const last = out.at(-1);
    if (last && last.speaker === l.speaker && !last.cut) out[out.length - 1] = { ...last, text: `${last.text} ${l.text}`, cut: l.cut };
    else out.push(l);
  }
  return out;
}

function Tile({ p, status }: { p: Person; status: string }) {
  const ref = useRef<HTMLLIElement>(null);
  const { level } = p;
  useEffect(() => {
    if (!level) return;
    const timer = setInterval(() => ref.current?.style.setProperty("--level", String(Math.min(1, level() * 1.6))), 80);
    return () => clearInterval(timer);
  }, [level]);
  return (
    <li ref={ref} className={`tile glass ${p.ai ? p.name.toLowerCase() : "human"} ${status.replace(" ", "-")}`}>
      <span className="avatar" aria-hidden><i /><b>{p.name.slice(0, 1).toUpperCase()}</b></span>
      <span className="name">{p.name}{p.ai && <small>AI</small>}{p.you && <small>You</small>}</span>
      <span className="status">{p.micOff && !p.ai && <Icon name="micOff" />}{p.weak ? "weak connection" : status}</span>
    </li>
  );
}

export function People({ people, state }: { people: Person[]; state: CallState }) {
  const floor = floorOf(people, state);
  return (
    <section className="stage" aria-label="People in the call">
      <ul className="tiles" data-count={people.length}>
        {people.map((p) => (
          <Tile
            key={p.id} p={p}
            status={p.ai
              ? !state.ready ? "joining" : state.muted ? "muted" : state.states[p.name] ?? "listening"
              : p.speaking ? "speaking" : p.micOff ? "muted" : "listening"}
          />
        ))}
      </ul>
      <p className="floor"><strong>{floor.main}</strong><span>{floor.why || "\u00a0"}</span></p>
    </section>
  );
}

const TABS = ["Transcript", "Decisions", "Notes"] as const;

export function Panel({ state, onSay, onNotes, onDownload }: {
  state: CallState; onSay?: (text: string) => void; onNotes?: () => void; onDownload?: () => void;
}) {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Transcript");
  const interim = Object.entries(state.interim);
  const follow = useFollow(`${tab}${state.lines.at(-1)?.key}${state.decisions.at(-1)?.id}${interim.join()}`);
  const typical = median(state.responses);
  const tabs = onNotes ? TABS : TABS.slice(0, 2);

  return (
    <section className="panel glass">
      <div className="tabs" role="tablist" aria-label="Call details"
        onKeyDown={(e) => {
          const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
          if (!step) return;
          const next = tabs[(tabs.indexOf(tab) + step + tabs.length) % tabs.length];
          setTab(next);
          document.getElementById(`tab-${next}`)?.focus();
        }}>
        {tabs.map((t) => (
          <button key={t} role="tab" id={`tab-${t}`} aria-selected={t === tab} aria-controls="tab-panel"
            tabIndex={t === tab ? 0 : -1} onClick={() => setTab(t)}>{t}</button>
        ))}
      </div>
      <div className="scroll" id="tab-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} tabIndex={0} {...follow}>
        {tab === "Transcript" && (
          <>
            {!state.lines.length && !interim.length && (
              <p className="empty">What people say appears here. Try “Nova, what should we cook tonight?” or “Rex, what’s wrong with this plan?”</p>
            )}
            {turns(state.lines).map((l) => (
              <p key={l.key} className={`line ${l.ai ? l.speaker.toLowerCase() : "human"}`}>
                <b>{l.speaker}</b>{l.text}{l.cut && <em>cut off</em>}
              </p>
            ))}
            {interim.map(([speaker, text]) => <p key={speaker} className="line human interim"><b>{speaker}</b>{text}</p>)}
          </>
        )}
        {tab === "Decisions" && (
          <>
            <p className="empty">
              Why Nova and Rex speak or stay quiet.{typical !== null && ` They usually start ${(typical / 1000).toFixed(1)}s after you finish.`}
            </p>
            {state.decisions.map((d) => (
              <p key={d.id} className={`decision ${d.outcome}`}>
                <b>{d.agent ?? "AI"} {OUTCOME[d.outcome]}</b><span>{d.why}</span>
              </p>
            ))}
          </>
        )}
        {tab === "Notes" && (state.notes.text
          ? <div className="notes">{state.notes.text}</div>
          : <p className="empty">Get a short summary, the decisions and who’s doing what. Everyone in the call sees the same notes.</p>)}
      </div>
      {tab === "Notes" && (
        <div className="panel-foot">
          <button onClick={onNotes} disabled={!state.ready || state.notes.busy || !state.lines.length}>
            {state.notes.busy ? "Writing notes…" : state.notes.text ? "Update notes" : "Write notes"}
          </button>
          <button onClick={onDownload} disabled={!state.lines.length}><Icon name="download" />Download</button>
        </div>
      )}
      {tab === "Transcript" && onSay && (
        <form className="panel-foot" onSubmit={(e) => {
          e.preventDefault();
          const input = e.currentTarget.elements.namedItem("text") as HTMLInputElement;
          if (!input.value.trim()) return;
          onSay(input.value);
          input.value = "";
        }}>
          <input name="text" aria-label="Type to the group" placeholder="Type to the group" maxLength={500} autoComplete="off" disabled={!state.ready} />
          <button className="round" aria-label="Send" disabled={!state.ready}><Icon name="send" /></button>
        </form>
      )}
    </section>
  );
}

export function Stage({ title, note, people, state, panel, children }: {
  title: string; note?: React.ReactNode; people: Person[]; state: CallState; panel: React.ReactNode; children: React.ReactNode;
}) {
  return (
    <main className="call" data-floor={floorOf(people, state).light}>
      <div className="light" aria-hidden><i /><i /><i /><i /></div>
      <header><h1>{title}</h1>{note}</header>
      <People people={people} state={state} />
      {panel}
      <footer className="dock glass">{children}</footer>
    </main>
  );
}
