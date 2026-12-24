"use client";

export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return (
    <main id="main" className="prose">
      <h1>Something went wrong on this page</h1>
      <p role="alert">Your investigation, if one was running, is still going on the server. Reload the page to return to it.</p>
      <button type="button" className="primary" onClick={reset}>
        Try again
      </button>
    </main>
  );
}
