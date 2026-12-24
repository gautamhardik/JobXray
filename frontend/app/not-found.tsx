import Link from "next/link";

export default function NotFound() {
  return (
    <main id="main" className="prose">
      <h1>This page does not exist</h1>
      <p>
        <Link href="/">Check a job offer</Link>
      </p>
    </main>
  );
}
