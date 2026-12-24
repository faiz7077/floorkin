// Events sent by the conductor (agent/groupcall/conductor.py) over the room's data channel.
export type AgentState = "listening" | "thinking" | "speaking";
export type Line = { speaker: string; text: string; ai: boolean; cut: boolean };
export type Decision = {
  outcome: "speak" | "quiet" | "wait" | "stop" | "resume" | "error";
  why: string;
  agent: string | null;
};
export type CallEvent =
  | ({ type: "line" } & Line)
  | { type: "interim"; speaker: string; text: string }
  | { type: "state"; agent: string; state: AgentState }
  | ({ type: "decision" } & Decision)
  | { type: "metric"; name: "judge" | "response"; ms: number }
  | { type: "muted"; muted: boolean }
  | { type: "snapshot"; lines: Line[]; states: Record<string, AgentState>; muted: boolean };

export type CallState = {
  ready: boolean; // the conductor has said hello
  lines: Line[];
  interim: Record<string, string>;
  states: Record<string, AgentState>;
  decisions: (Decision & { id: number })[];
  responses: number[];
  muted: boolean;
};

export const initialState: CallState = {
  ready: false, lines: [], interim: {}, states: {}, decisions: [], responses: [], muted: false,
};

let nextId = 0;

export function reduce(s: CallState, e: CallEvent): CallState {
  switch (e.type) {
    case "snapshot":
      return { ...s, ready: true, lines: e.lines, states: e.states, muted: e.muted };
    case "line": {
      const { [e.speaker]: _, ...interim } = s.interim;
      const line = { speaker: e.speaker, text: e.text, ai: e.ai, cut: e.cut };
      return { ...s, interim, lines: [...s.lines, line].slice(-200) };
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
    default:
      return s; // a newer conductor may send events this page doesn't know
  }
}

export function median(values: number[]): number | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.floor(sorted.length / 2)];
}
