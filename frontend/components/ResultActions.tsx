"use client";

// What to do with a result: copy it, share it, print it, report the scam, or delete it.

import { useState } from "react";

import type { InvestigationResult } from "@/lib/api";

const REPORT_WRONG = process.env.NEXT_PUBLIC_REPORT_URL ?? "https://github.com/gautamhardik/JobXray/issues/new?title=Wrong%20result";

function summary(result: InvestigationResult): string {
  const top = result.top_evidence.map((id) => result.evidence.find((r) => r.id === id)).filter((r) => r !== undefined);
  return [
    `JobXray result: ${result.decision} (${result.severity})`,
    [result.role, result.company].filter(Boolean).join(" at "),
    result.next_step,
    "",
    "Why:",
    ...top.map((r) => `- ${r.claim}. ${r.observation}${r.source_url ? ` (${r.source_url})` : ""}`),
    "",
    "This is an automated check, not proof. Confirm with the company yourself.",
  ]
    .filter((line, i) => line || i > 2)
    .join("\n");
}

type Props = { result: InvestigationResult; id: string | null; resultHours: number; onReset: () => void; onDelete: () => Promise<void> };

export default function ResultActions({ result, id, resultHours, onReset, onDelete }: Props) {
  const [said, setSaid] = useState("");

  async function copy(text: string, done: string) {
    try {
      await navigator.clipboard.writeText(text);
      setSaid(done);
    } catch {
      setSaid("Your browser blocked copying.");
    }
  }

  return (
    <>
      {result.decision === "STOP" && (
        <aside className="report" aria-labelledby="report-title">
          <h2 id="report-title" className="section-title">
            Already paid or shared something?
          </h2>
          <p>
            In India, call <a href="tel:1930">1930</a> at once and report at{" "}
            <a href="https://cybercrime.gov.in" target="_blank" rel="noreferrer noopener">
              cybercrime.gov.in
            </a>
            . In the US, use{" "}
            <a href="https://reportfraud.ftc.gov" target="_blank" rel="noreferrer noopener">
              reportfraud.ftc.gov
            </a>
            . Call your bank to stop the payment or block the card, and change any password you shared.
          </p>
        </aside>
      )}
      <div className="result-actions">
        <button type="button" className="primary" onClick={onReset} data-magnet>
          Check another
        </button>
        <button type="button" className="secondary" onClick={() => copy(summary(result), "Summary copied.")}>
          Copy summary
        </button>
        {id && (
          <button
            type="button"
            className="secondary"
            onClick={() =>
              copy(
                `${window.location.origin}/#check=${id}`,
                `Link copied. For up to ${resultHours} hours, anyone who has it can read this result, including the quotes and any text read from your screenshots, and can delete it.`,
              )
            }
          >
            Copy link
          </button>
        )}
        <button type="button" className="secondary" onClick={() => window.print()}>
          Print or save
        </button>
        {id && (
          <button
            type="button"
            className="secondary"
            onClick={() => onDelete().catch((err: unknown) => setSaid(err instanceof Error ? err.message : "It could not be deleted."))}
          >
            Delete result
          </button>
        )}
      </div>
      <p className="muted small" role="status">
        {said}
      </p>
      <p className="muted small">
        JobXray is an automated check and can be wrong, in both directions. It does not prove that a person or company is dishonest.{" "}
        <a href={REPORT_WRONG} target="_blank" rel="noreferrer noopener">
          Report a wrong result
        </a>{" "}
        (public page: leave out personal details).
      </p>
    </>
  );
}
