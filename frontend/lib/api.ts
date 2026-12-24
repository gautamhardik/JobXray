// The only file that calls the backend.

import type { TextInput } from "@/lib/input";
import { solve } from "@/lib/puzzle";

const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");

// A free host puts the API to sleep when nobody is using it. Knocking as the page opens gives it
// the time the visitor spends pasting to wake up.
if (typeof window !== "undefined") fetch(`${API_URL}/healthz`, { signal: AbortSignal.timeout(90_000) }).catch(() => {});

export type FunnelStage = {
  stage: string;
  label: string;
  excerpt: string;
};

export type EvidenceStatus = "fact" | "verified" | "unverified" | "unknown" | "contradiction";

export type EvidenceRecord = {
  id: string;
  claim_id: string;
  claim: string;
  source_type: string;
  source_url: string | null;
  excerpt: string | null;
  reliability: string;
  observation: string;
  supports_or_contradicts: string;
  status: EvidenceStatus;
  live_or_cached: "live" | "cached";
  checked_at: string;
};

export type Decision = "STOP" | "VERIFY FIRST" | "PROCEED";

export type Origin = {
  source_type: "pasted_text" | "linked_page" | "screenshot";
  source_url: string | null;
  reliability: string;
  transcription: string | null;
  added_text?: string | null;
};

export type CheckedHypothesis = {
  question: string;
  kind: string;
  checked_urls: string[];
  finding: string;
};

export type Challenge = {
  hypotheses: CheckedHypothesis[];
  changed: boolean;
  first_decision: string;
  note: string;
};

export type InvestigationInput = TextInput | { images: string[]; text?: string };

export type InvestigationResult = {
  decision: Decision;
  severity: string;
  next_step: string;
  rule: string;
  summary: string;
  company: string | null;
  role: string | null;
  funnel: { detected: number; total: number; stages: FunnelStage[] };
  evidence: EvidenceRecord[];
  top_evidence: string[];
  dropped_quotes: number;
  model_calls: number;
  fetches: number;
  searches?: number;
  source: Origin;
  challenge: Challenge;
  cached_at: string | null;
  notes?: string[]; // limits of this run, e.g. a post that lists several offers
};

export type Step = {
  key: string;
  label: string;
  state: "pending" | "active" | "done" | "skipped";
  note: string | null;
};

export type InvestigationStatus = {
  id: string;
  status: "running" | "done" | "failed";
  steps: Step[];
  result: InvestigationResult | null;
  error: string | null;
  expires_at: number;
};

export type Limits = {
  max_input_chars: number;
  max_image_bytes: number;
  max_screenshots: number;
  result_hours: number;
  keeps_prompts: boolean;
  search: boolean;
  screenshots_stay: boolean;
};

// Used until the server answers; backend/tests/test_frontend_limits.py keeps them equal to app/config.py.
export const DEFAULT_LIMITS: Limits = {
  max_input_chars: 10_000,
  max_image_bytes: 2 * 1024 * 1024,
  max_screenshots: 3,
  result_hours: 24,
  keeps_prompts: true,
  search: false,
  screenshots_stay: true,
};

const UNREACHABLE = "JobXray could not reach its server. Check your connection and try again.";

/** passing: the same request may work in a moment (no connection, busy server). */
export class ApiError extends Error {
  readonly status: number;
  readonly passing: boolean;

  constructor(message: string, status = 0) {
    super(message);
    this.status = status;
    this.passing = status === 0 || status === 429 || status >= 500;
  }
}

async function call(path: string, options: RequestInit = {}): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...options, signal: options.signal ?? AbortSignal.timeout(30_000) });
  } catch {
    throw new ApiError(UNREACHABLE);
  }
  if (!response.ok) throw new ApiError(await readError(response), response.status);
  return response;
}

/** The body as JSON. A reply cut off on the way is a passing problem, like no connection. */
async function read<T>(response: Response): Promise<T> {
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError(UNREACHABLE);
  }
}

export async function startInvestigation(input: InvestigationInput): Promise<string> {
  const proof = await solve(await read(await call("/api/puzzle", { signal: AbortSignal.timeout(90_000) }))); // the first call may have to wake the server
  // The limit covers sending and the first reply only: on some hosts the reply then stays open until the check is done.
  const sending = new AbortController();
  const limit = setTimeout(() => sending.abort(), 90_000); // screenshots on a slow phone connection
  try {
    const response = await call("/api/investigations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...input, proof }),
      signal: sending.signal,
    });
    return await firstId(response);
  } finally {
    clearTimeout(limit);
  }
}

/** The id from the first line of the reply. What follows is only there to keep the server working, and is read and dropped. */
async function firstId(response: Response): Promise<string> {
  const reader = response.body?.getReader();
  if (!reader) return (await read<{ id: string }>(response)).id;
  const decoder = new TextDecoder();
  let text = "";
  let ended = false;
  try {
    while (!text.includes("\n")) {
      const { done, value } = await reader.read();
      if (done) {
        ended = true;
        break;
      }
      text += decoder.decode(value, { stream: true });
    }
    const id = (JSON.parse(text.split("\n")[0]) as { id?: unknown }).id;
    if (typeof id !== "string") throw new Error("no id");
    if (!ended) {
      void (async () => {
        try {
          while (!(await reader.read()).done);
        } catch {
          // the connection closing early only means progress is read by asking, as always
        }
      })();
    }
    return id;
  } catch {
    throw new ApiError(UNREACHABLE);
  }
}

export async function getInvestigation(id: string): Promise<InvestigationStatus> {
  return read(await call(`/api/investigations/${encodeURIComponent(id)}`));
}

/** Cancel a running investigation, or delete a finished one. */
export async function deleteInvestigation(id: string): Promise<void> {
  await call(`/api/investigations/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export async function getExample(): Promise<InvestigationResult> {
  return read(await call("/api/example"));
}

export async function getLimits(): Promise<Limits> {
  return { ...DEFAULT_LIMITS, ...(await read<Partial<Limits>>(await call("/api/config"))) };
}

async function readError(response: Response): Promise<string> {
  try {
    const detail = (await response.json())?.detail;
    if (typeof detail === "string") return detail;
  } catch {
    // fall through to the generic message
  }
  return "The server could not handle that. Try again.";
}
