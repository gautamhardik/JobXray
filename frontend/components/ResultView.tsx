"use client";

// The decision and its strongest evidence come first; the detail sits underneath.

import { useEffect, useRef } from "react";

import EvidenceRecord from "@/components/EvidenceRecord";
import ResultActions from "@/components/ResultActions";
import type { EvidenceStatus, InvestigationResult } from "@/lib/api";

type Props = {
  result: InvestigationResult;
  id: string | null;
  resultHours: number;
  onReset: () => void;
  onDelete: () => Promise<void>;
};

const GROUPS: { status: EvidenceStatus; title: string }[] = [
  { status: "contradiction", title: "Contradictions" },
  { status: "verified", title: "Verified" },
  { status: "unverified", title: "Unverified" },
  { status: "unknown", title: "Unknown" },
  { status: "fact", title: "Facts from what you provided" },
];

export default function ResultView({ result, id, resultHours, onReset, onDelete }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
    // A printed or saved report holds everything, also the sections that are folded on screen.
    let folded: HTMLDetailsElement[] = [];
    const unfold = () => {
      folded = Array.from(document.querySelectorAll<HTMLDetailsElement>("details:not([open])"));
      folded.forEach((detail) => (detail.open = true));
    };
    const fold = () => {
      folded.forEach((detail) => (detail.open = false));
      folded = [];
    };
    window.addEventListener("beforeprint", unfold);
    window.addEventListener("afterprint", fold);
    return () => {
      window.removeEventListener("beforeprint", unfold);
      window.removeEventListener("afterprint", fold);
    };
  }, []);
  const top = result.top_evidence
    .map((id) => result.evidence.find((r) => r.id === id))
    .filter((r) => r !== undefined);

  return (
    <section aria-labelledby="decision">
      {result.cached_at && (
        <p className="cached-banner">
          Example investigation: a real run saved on {new Date(result.cached_at).toLocaleDateString()}. Every record
          below is cached, not checked live today.
        </p>
      )}
      <div className={`result decision-${result.decision.replace(" ", "-").toLowerCase()}`} data-glow>
        <h1 id="decision" className="decision" tabIndex={-1} ref={heading}>
          <span className="sr-only">Result: </span>
          {result.decision}
        </h1>
        <div className="severity">{result.severity}</div>
        {(result.role || result.company) && <p className="subject">{[result.role, result.company].filter(Boolean).join(" · ")}</p>}
        <p className="next-step">{result.next_step}</p>
        <p className="rule">{result.rule}</p>
        {result.challenge.changed && (
          <p className="revision-note">
            {result.challenge.note} First assessment: {result.challenge.first_decision}.
          </p>
        )}
        {(result.notes ?? []).map((note) => (
          <p className="revision-note" key={note}>
            {note}
          </p>
        ))}
        {result.source.source_type === "linked_page" && result.source.source_url && (
          <p className="muted small">
            Read from:{" "}
            <a href={result.source.source_url} target="_blank" rel="noreferrer noopener">
              {result.source.source_url}
            </a>
          </p>
        )}
      </div>

      <h2 className="section-title">Why</h2>
      <div className="evidence-list">
        {top.map((record) => (
          <EvidenceRecord key={record.id} record={record} />
        ))}
      </div>

      {result.source.transcription && (
        <details className="detail">
          <summary>What JobXray read from your screenshot</summary>
          <pre className="transcription">{result.source.transcription}</pre>
          <p className="muted small">Every quote was checked against this text. Compare it with your screenshot: a wrongly read word can change the result.</p>
        </details>
      )}

      {result.source.added_text && (
        <details className="detail">
          <summary>The text you added</summary>
          <pre className="transcription">{result.source.added_text}</pre>
        </details>
      )}

      <details className="detail">
        <summary>
          {result.funnel.detected} of {result.funnel.total} recruitment-funnel stages detected
        </summary>
        {result.funnel.stages.length === 0 ? (
          <p className="muted">No recruitment-funnel stages appear in the text.</p>
        ) : (
          <ol className="funnel">
            {result.funnel.stages.map((stage) => (
              <li key={stage.stage}>
                <div className="stage-label">{stage.label}</div>
                <blockquote className="excerpt">“{stage.excerpt}”</blockquote>
              </li>
            ))}
          </ol>
        )}
        <p className="muted small">The sequence is an investigative signal, not proof of fraud.</p>
      </details>

      {GROUPS.map(({ status, title }) => {
        const records = result.evidence.filter((r) => r.status === status);
        if (records.length === 0) return null;
        return (
          <details className="detail" key={status}>
            <summary>
              {title} ({records.length})
            </summary>
            <div className="evidence-list">
              {records.map((record) => (
                <EvidenceRecord key={record.id} record={record} />
              ))}
            </div>
          </details>
        );
      })}

      <details className="detail">
        <summary>Self-challenge: {result.challenge.note}</summary>
        {result.challenge.hypotheses.length === 0 ? (
          <p className="muted">No counter-hypotheses were checked.</p>
        ) : (
          <ol className="hypotheses">
            {result.challenge.hypotheses.map((h, i) => (
              <li key={i}>
                <div className="stage-label">{h.question}</div>
                <p>{h.finding}</p>
                {h.checked_urls.length > 0 && (
                  <p className="evidence-meta">
                    Checked: {h.checked_urls.join(" · ")}
                  </p>
                )}
              </li>
            ))}
          </ol>
        )}
        <p className="muted small">
          JobXray looks for evidence that could prove its first assessment wrong, on the company&apos;s official
          site only. First assessment: {result.challenge.first_decision}.
        </p>
      </details>

      <details className="detail">
        <summary>How this was decided</summary>
        <p className="muted small">
          The decision comes from fixed rules applied to the evidence above, not from the model&apos;s opinion.
          {` ${result.model_calls} model call${result.model_calls === 1 ? "" : "s"}, ${result.fetches} page${result.fetches === 1 ? "" : "s"} read${result.searches ? `, ${result.searches} web search${result.searches === 1 ? "" : "es"}` : ""}.`}
          {result.dropped_quotes > 0 &&
            ` ${result.dropped_quotes} quoted passage${result.dropped_quotes === 1 ? " was" : "s were"} discarded because ${result.dropped_quotes === 1 ? "it was" : "they were"} not in their source.`}
        </p>
      </details>

      <ResultActions result={result} id={id} resultHours={resultHours} onReset={onReset} onDelete={onDelete} />
    </section>
  );
}
