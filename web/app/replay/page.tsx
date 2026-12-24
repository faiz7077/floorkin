"use client";
import Link from "next/link";
import { useEffect, useReducer, useState } from "react";
import { Stage, type Person } from "@/components/Stage";
import { type CallEvent, initialState, reduce } from "@/lib/events";

type Entry = { t: number; event: CallEvent | { type: "speaking"; speaker: string; on: boolean } };
const PEOPLE = ["Asha", "Ben", "Priya"];

export default function Replay() {
  const [run, setRun] = useState(0);
  return <Player key={run} again={() => setRun(run + 1)} />;
}

function Player({ again }: { again: () => void }) {
  const [state, dispatch] = useReducer(reduce, initialState);
  const [talking, setTalking] = useState<Record<string, boolean>>({});
  const [status, setStatus] = useState<"playing" | "ended" | "failed">("playing");

  useEffect(() => {
    let timers: ReturnType<typeof setTimeout>[] = [];
    let cancelled = false;
    fetch("/replay.json")
      .then((r) => r.json())
      .then((entries: Entry[]) => {
        if (cancelled) return;
        timers = entries.map(({ t, event }) =>
          setTimeout(() => {
            if (event.type === "speaking") setTalking((s) => ({ ...s, [event.speaker]: event.on }));
            else dispatch(event);
          }, t * 1000),
        );
        timers.push(setTimeout(() => setStatus("ended"), (entries.at(-1)!.t + 1) * 1000));
      })
      .catch(() => !cancelled && setStatus("failed"));
    return () => { cancelled = true; timers.forEach(clearTimeout); };
  }, []);

  const people: Person[] = [
    ...PEOPLE.map((name) => ({ id: name, name, ai: false, speaking: !!talking[name] })),
    ...["Nova", "Rex"].map((name) => ({ id: name, name, ai: true, speaking: state.states[name] === "speaking" })),
  ];
  return (
    <Stage title="Sample call" note={status === "failed" ? "The sample couldn't be loaded. Reload the page to try again." : "Scripted conversation, no sound. The decisions are made by the real engine."} people={people} state={state}>
      <button onClick={again}>{status === "ended" ? "Play again" : "Restart"}</button>
      <Link className="button" href="/">Leave</Link>
    </Stage>
  );
}
