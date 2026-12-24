// What the 3D scene and the page's light should show right now. One small store, so the scene
// stays alive in the layout while pages come and go.

import { useEffect, useSyncExternalStore } from "react";

export type Phase = "input" | "running" | "result";
export type Tone = "scan" | "stop" | "verify" | "proceed";
export type Stage = { phase: Phase; tone: Tone };

const REST: Stage = { phase: "result", tone: "scan" }; // pages of text: the letter waits at the side
let stage: Stage = REST;
const listeners = new Set<() => void>();

function set(next: Stage) {
  if (next.phase === stage.phase && next.tone === stage.tone) return;
  stage = next;
  listeners.forEach((listener) => listener());
}

export function useStageValue(): Stage {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => stage,
    () => REST,
  );
}

/** A page says what it is showing; when it goes away the scene comes to rest. */
export function useStage(phase: Phase, tone: Tone) {
  useEffect(() => {
    set({ phase, tone });
  }, [phase, tone]);
  useEffect(() => () => set(REST), []);
}

export const toneOf = (decision: string | undefined): Tone => (decision === "STOP" ? "stop" : decision === "VERIFY FIRST" ? "verify" : decision === "PROCEED" ? "proceed" : "scan");
