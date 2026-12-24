import Link from "next/link";

export default function NotFound() {
  return (
    <main className="page">
      <div className="light" aria-hidden><i /><i /><i /><i /></div>
      <section className="lobby glass">
        <h1>There’s no page here</h1>
        <p>Check the link you were sent, or start a new call.</p>
        <Link className="button primary" href="/">Go to Floorkin</Link>
      </section>
    </main>
  );
}
