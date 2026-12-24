"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";

export default function Home() {
  const router = useRouter();
  const start = () => router.push(`/r/call-${crypto.randomUUID().slice(0, 8)}`);
  return (
    <main className="home">
      <h1>Floorkin</h1>
      <p>A group call where AI participants listen to everyone, answer when they're needed, and stop when you talk over them.</p>
      <div className="row">
        <button className="primary" onClick={start}>Start a call</button>
        <Link className="button" href="/replay">Watch a sample call</Link>
      </div>
    </main>
  );
}
