"use client";
import { useEffect, useReducer, useState } from "react";
import type { Person } from "@/components/Stage";
import { type CallEvent, initialState, reduce } from "./events";

type Entry = { t: number; event: CallEvent | { type: "speaking"; speaker: string; on: boolean } };

/** Plays the recorded sample call through the same state the live call uses. */
export function useReplay() {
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
    ...["Asha", "Ben", "Priya"].map((name) => ({ id: name, name, ai: false, speaking: !!talking[name] })),
    ...["Nova", "Rex"].map((name) => ({ id: name, name, ai: true, speaking: state.states[name] === "speaking" })),
  ];
  return { state, people, status };
}
