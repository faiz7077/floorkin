// Events sent by the conductor (agent/groupcall/conductor.py) over the room's data channel.
export const TOPIC = "groupcall";

export type AgentState = "listening" | "thinking" | "speaking";
export type Line = { id?: number; speaker: string; text: string; ai: boolean; cut: boolean };
export type Decision = {
  outcome: "speak" | "quiet" | "wait" | "stop" | "resume" | "error";
  why: string;
  agent: string | null;
};
export type Trouble = "credit" | "hear" | "reply" | "notes";
export type CallEvent =
  | ({ type: "line" } & Line)
  | { type: "interim"; speaker: string; text: string }
  | { type: "state"; agent: string; state: AgentState }
  | ({ type: "decision" } & Decision)
  | { type: "metric"; name: "judge" | "response"; ms: number }
  | { type: "muted"; muted: boolean }
  | { type: "notes"; text: string; busy: boolean }
  | { type: "trouble"; code: Trouble }
  | { type: "asleep" }
  | {
      type: "snapshot"; lines: Line[]; states: Record<string, AgentState>; muted: boolean;
      call?: string; names?: Record<string, string>;
    };

export type CallState = {
  ready: boolean; // the conductor has said hello
  asleep: boolean; // the AIs left because nobody was talking
  call: string; // which visit of the AIs the line ids belong to
  lines: (Line & { key: string })[];
  names: Record<string, string>; // identity -> the name used in the transcript
  interim: Record<string, string>;
  states: Record<string, AgentState>;
  decisions: (Decision & { id: number })[];
  responses: number[];
  muted: boolean;
  notes: { text: string; busy: boolean };
  trouble: { code: Trouble; id: number } | null;
};

export const initialState: CallState = {
  ready: false, asleep: false, call: "", lines: [], names: {}, interim: {}, states: {}, decisions: [],
  responses: [], muted: false, notes: { text: "", busy: false }, trouble: null,
};

let nextId = 0;

/** Adds lines that aren't here yet, so a late or repeated message never loses or doubles any. */
function merge(have: CallState["lines"], call: string, incoming: Line[]): CallState["lines"] {
  const known = new Set(have.map((l) => l.key));
  const fresh = incoming
    .map((l) => ({
      id: l.id, speaker: l.speaker, text: l.text, ai: l.ai, cut: l.cut, key: `${call}:${l.id ?? `n${nextId++}`}`,
    }))
    .filter((l) => !known.has(l.key));
  return fresh.length ? [...have, ...fresh].slice(-500) : have;
}

export function reduce(s: CallState, e: CallEvent): CallState {
  switch (e.type) {
    case "snapshot": {
      const call = e.call ?? s.call;
      return {
        ...s, ready: true, asleep: false, call, lines: merge(s.lines, call, e.lines), names: e.names ?? s.names,
        states: e.states, muted: e.muted, interim: call === s.call ? s.interim : {},
        notes: call === s.call ? s.notes : { ...s.notes, busy: false },
      };
    }
    case "line": {
      const { [e.speaker]: _, ...interim } = s.interim;
      return { ...s, interim, lines: merge(s.lines, s.call, [e]) };
    }
    case "interim":
      return { ...s, interim: { ...s.interim, [e.speaker]: e.text } };
    case "state":
      return { ...s, states: { ...s.states, [e.agent]: e.state } };
    case "decision":
      return {
        ...s,
        decisions: [...s.decisions, { outcome: e.outcome, why: e.why, agent: e.agent, id: nextId++ }].slice(-60),
      };
    case "metric":
      return e.name === "response" ? { ...s, responses: [...s.responses, e.ms].slice(-50) } : s;
    case "muted":
      return { ...s, muted: e.muted };
    case "notes":
      return { ...s, notes: { text: e.text, busy: e.busy } };
    case "trouble":
      return { ...s, trouble: { code: e.code, id: nextId++ } };
    case "asleep":
      return { ...s, asleep: true, ready: false };
    default:
      return s; // a newer conductor may send events this page doesn't know
  }
}

export function median(values: number[]): number | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.floor(sorted.length / 2)];
}

/** The transcript and notes as a text file. */
export function download(title: string, s: CallState): void {
  const parts = [`${title}\n${new Date().toLocaleString()}`];
  if (s.notes.text) parts.push(`NOTES\n\n${s.notes.text}`);
  parts.push(
    `TRANSCRIPT\n\n${s.lines.map((l) => `${l.speaker}${l.ai ? " (AI)" : ""}: ${l.text}${l.cut ? " [cut off]" : ""}`).join("\n")}`,
  );
  const url = URL.createObjectURL(new Blob([parts.join("\n\n\n") + "\n"], { type: "text/plain" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: "floorkin-call.txt" });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
