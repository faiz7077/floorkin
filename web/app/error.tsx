"use client";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <main className="page">
      <div className="light" aria-hidden><i /><i /><i /><i /></div>
      <section className="lobby glass">
        <h1>This page stopped working</h1>
        <p>If you were in a call, open the page again to rejoin it.</p>
        <button className="primary" onClick={reset}>Open again</button>
      </section>
    </main>
  );
}
