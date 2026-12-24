"use client";

// Live investigation progress. A lost connection is retried; the work goes on at the server either way.

import { useEffect, useRef, useState } from "react";

import { ApiError, getInvestigation, type InvestigationResult, type Step } from "@/lib/api";

const POLL_MS = 1500;
const GIVE_UP_AFTER = 12; // failed polls in a row, about two minutes, after which the message changes

type Props = {
  id: string;
  onDone: (result: InvestigationResult) => void;
  onFailed: (message: string) => void;
  onCancel: () => void;
};

const MARK: { [key in Step["state"]]: string } = { pending: "○", active: "◌", done: "✓", skipped: "–" };
const SPOKEN: { [key in Step["state"]]: string } = { pending: "waiting", active: "in progress", done: "done", skipped: "skipped" };

export default function ProgressChecklist({ id, onDone, onFailed, onCancel }: Props) {
  const [steps, setSteps] = useState<Step[]>([]);
  const [offline, setOffline] = useState(false);
  const [long, setLong] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const callbacks = useRef({ onDone, onFailed });
  useEffect(() => {
    callbacks.current = { onDone, onFailed };
  });

  useEffect(() => {
    heading.current?.focus();
    const began = Date.now();
    const clock = setInterval(() => setSeconds(Math.round((Date.now() - began) / 1000)), 1000);
    return () => clearInterval(clock);
  }, []);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let failures = 0;

    async function poll() {
      try {
        const status = await getInvestigation(id);
        if (stopped) return;
        failures = 0;
        setOffline(false);
        setLong(false);
        setSteps(status.steps);
        if (status.status === "done" && status.result) return callbacks.current.onDone(status.result);
        if (status.status === "failed") return callbacks.current.onFailed(status.error ?? "Analysis could not finish.");
        timer = setTimeout(poll, POLL_MS);
      } catch (err) {
        if (stopped) return;
        failures += 1;
        // The work goes on at the server. Only "no such check" ends it here; anything else is tried again.
        if (err instanceof ApiError && !err.passing) {
          return callbacks.current.onFailed(err.message);
        }
        setOffline(true);
        setLong(failures >= GIVE_UP_AFTER);
        timer = setTimeout(poll, Math.min(15_000, POLL_MS * 2 ** (failures - 1)));
      }
    }

    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [id]);

  const active = steps.find((s) => s.state === "active");
  return (
    <section className="progress" aria-labelledby="progress-title" data-glow>
      <div className="scan" aria-hidden="true" />
      <h1 id="progress-title" className="progress-title" tabIndex={-1} ref={heading}>
        Investigating the opportunity
      </h1>
      <p className="sr-only" role="status">
        {offline ? "Connection lost. Trying again." : active ? active.label : ""}
      </p>
      <ol className="steps">
        {steps.map((step) => (
          <li key={step.key} className={`step step-${step.state}`}>
            <span className="step-mark" aria-hidden="true">
              {MARK[step.state]}
            </span>
            <span>
              {step.label}
              <span className="sr-only"> ({SPOKEN[step.state]})</span>
              {step.note && <span className="step-note"> · {step.note}</span>}
            </span>
          </li>
        ))}
      </ol>
      {offline && (
        <p className="message">
          {long
            ? "Still no connection. The investigation keeps running at the server and this page keeps trying. You can also reload it later."
            : "Connection lost. Trying again; the investigation is still running."}
        </p>
      )}
      <div className="paste-footer">
        <p className="muted small">
          {seconds} s so far. This usually takes one to two minutes. You can reload this page without losing it.
        </p>
        <button type="button" className="secondary" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </section>
  );
}
