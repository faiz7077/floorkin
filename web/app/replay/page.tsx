"use client";
import Link from "next/link";
import { useState } from "react";
import { Panel, Stage } from "@/components/Stage";
import { useReplay } from "@/lib/replay";

export default function Replay() {
  const [run, setRun] = useState(0);
  return <Player key={run} again={() => setRun(run + 1)} />;
}

function Player({ again }: { again: () => void }) {
  const { state, people, status } = useReplay();
  return (
    <Stage
      title="Sample call" people={people} state={state} panel={<Panel state={state} />}
      note={<span className="count">{status === "failed" ? "The sample couldn’t be loaded. Reload the page to try again." : "A scripted chat, no sound. The real engine decides who speaks."}</span>}
    >
      <button onClick={again}><span>{status === "ended" ? "Play again" : "Restart"}</span></button>
      <Link className="button primary" href="/"><span>Start your own</span></Link>
    </Stage>
  );
}
