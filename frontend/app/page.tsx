"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import Landing from "@/components/Landing";
import PasteBox from "@/components/PasteBox";
import ProgressChecklist from "@/components/ProgressChecklist";
import ResultView from "@/components/ResultView";
import ScrambleText from "@/components/ScrambleText";
import {
  ApiError,
  DEFAULT_LIMITS,
  deleteInvestigation,
  getExample,
  getInvestigation,
  getLimits,
  startInvestigation,
  type InvestigationResult,
  type Limits,
} from "@/lib/api";
import { readInput } from "@/lib/input";
import { morph } from "@/lib/morph";
import { toneOf, useStage } from "@/lib/stage";

// The id sits after the #, so a reload or a shared link finds the result and the id is never part of a page request.
// (It is part of the requests to the API, whose access log is switched off in the Docker image.)
const idInAddress = () => /^#check=([\w-]{10,64})$/.exec(window.location.hash)?.[1] ?? null;
const setAddress = (id: string | null) => window.history.replaceState(null, "", id ? `#check=${id}` : window.location.pathname);
const messageOf = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback);

export default function Home() {
  const [text, setText] = useState("");
  const [images, setImages] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState(""); // what just happened, for screen readers: "Result deleted."
  const [result, setResult] = useState<InvestigationResult | null>(null);
  const [id, setId] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [limits, setLimits] = useState<Limits>(DEFAULT_LIMITS);
  const current = useRef<string | null>(null); // the check on screen, for listeners that outlive a render
  const asked = useRef(0); // only the newest request to open a check may change the screen
  const refocus = useRef(false);

  const phase = running ? "running" : result ? "result" : "input";
  useStage(phase, toneOf(result?.decision));
  useEffect(() => {
    current.current = id;
  }, [id]);

  const open = useCallback(async (saved: string) => {
    const turn = ++asked.current;
    setOpening(true);
    setError(null);
    try {
      const status = await getInvestigation(saved);
      if (turn !== asked.current) return;
      morph(() => {
        setId(saved);
        setResult(status.status === "done" ? status.result : null);
        setRunning(status.status === "running");
        if (status.status === "failed") setError(status.error);
      });
    } catch (err) {
      if (turn !== asked.current) return;
      if (!(err instanceof ApiError && err.passing)) setAddress(null);
      setResult(null);
      setRunning(false);
      setError(messageOf(err, "That investigation could not be opened."));
    } finally {
      if (turn === asked.current) setOpening(false);
    }
  }, []);

  const leave = useCallback((keepInput: boolean, note = "") => {
    asked.current += 1;
    refocus.current = true;
    setAddress(null);
    morph(() => {
      setId(null);
      setRunning(false);
      setResult(null);
      setOpening(false);
      setSaid(note);
      if (!keepInput) {
        setText("");
        setImages([]);
      }
    });
  }, []);

  useEffect(() => {
    getLimits().then(setLimits, () => undefined); // the defaults are the same numbers
    const load = () => {
      const saved = idInAddress();
      if (saved && saved !== current.current) void open(saved);
      // "Skip to content" and other in-page links replace the #: put the check's id back, so a reload still finds it.
      else if (!saved && current.current) setAddress(current.current);
    };
    load();
    const home = () => leave(true); // the logo, while a check is on screen
    window.addEventListener("hashchange", load);
    window.addEventListener("jobxray:home", home);
    return () => {
      window.removeEventListener("hashchange", load);
      window.removeEventListener("jobxray:home", home);
    };
  }, [open, leave]);

  // After Cancel, Delete or "Check another" the button that was pressed is gone: put the keyboard in the box.
  useEffect(() => {
    if (phase === "input" && refocus.current) {
      refocus.current = false;
      document.getElementById("messages")?.focus({ preventScroll: true });
      window.scrollTo({ top: 0 });
    }
  }, [phase]);

  async function showExample() {
    setError(null);
    setBusy(true);
    try {
      const example = await getExample();
      morph(() => setResult(example));
    } catch (err) {
      setError(messageOf(err, "The example could not be loaded."));
    } finally {
      setBusy(false);
    }
  }

  async function investigate() {
    setBusy(true);
    setError(null);
    setSaid("");
    const turn = ++asked.current;
    try {
      const started = await startInvestigation(images.length > 0 ? { images, ...(text.trim() ? { text } : {}) } : readInput(text));
      if (turn !== asked.current) return;
      setAddress(started);
      morph(() => {
        setId(started);
        setRunning(true);
      });
    } catch (err) {
      setError(messageOf(err, "Something went wrong."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main id="main" className={`phase-${phase}`}>
      <div className="stage">
        <p className="sr-only" role="status">
          {said}
        </p>
        {error && (
          <p className="message" role="alert">
            {error}
          </p>
        )}
        {running && id ? (
          <div className="panel">
            <ProgressChecklist
              id={id}
              onDone={(done) =>
                morph(() => {
                  setRunning(false);
                  setResult(done);
                })
              }
              onFailed={(message) => {
                leave(true);
                setError(message);
              }}
              onCancel={() => {
                deleteInvestigation(id).catch(() => undefined);
                leave(true, "Cancelled.");
              }}
            />
          </div>
        ) : result ? (
          <div className="panel">
            <ResultView
              result={result}
              id={result.cached_at ? null : id}
              resultHours={limits.result_hours}
              onReset={() => leave(false)}
              onDelete={async () => {
                if (id) await deleteInvestigation(id);
                leave(false, "Result deleted.");
              }}
            />
          </div>
        ) : opening ? (
          <div className="panel progress" role="status">
            <div className="scan" aria-hidden="true" />
            <p className="progress-title">Opening your check…</p>
          </div>
        ) : (
          <>
            <h1 className="hero reveal">
              <ScrambleText text="X-ray" className="hero-x" /> the job before you apply.
            </h1>
            <p className="lede reveal reveal-2">
              Paste the message, the link or a screenshot. JobXray reads it, checks the company&apos;s own site, and tells you whether to stop, verify or proceed, with the
              evidence.
            </p>
            <div className="panel reveal reveal-3">
              <PasteBox value={text} onChange={setText} images={images} onImages={setImages} onSubmit={investigate} busy={busy} limits={limits} />
            </div>
            <p className="example-line reveal reveal-4">
              Not sure what to paste?{" "}
              <button type="button" className="link" onClick={showExample} disabled={busy}>
                Try an example
              </button>
            </p>
            <p className="lens-hint reveal reveal-4" aria-hidden="true">
              Move your pointer over the letter
            </p>
          </>
        )}
      </div>
      {phase === "input" && !opening && <Landing limits={limits} />}
    </main>
  );
}
