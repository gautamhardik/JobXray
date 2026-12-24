"use client";

import dynamic from "next/dynamic";
import { Component, useEffect, type ReactNode } from "react";

import { useStageValue } from "@/lib/stage";

const Scene = dynamic(() => import("./Scene"), { ssr: false });

/** If the 3D scene ever throws, the page goes on without it. */
class Quiet extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

export default function SceneHost() {
  const { phase, tone } = useStageValue();
  const shown = phase === "result" ? tone : "scan";
  useEffect(() => {
    document.documentElement.dataset.tone = shown; // the page's own light follows the answer
  }, [shown]);
  return (
    <>
      <div className="aurora" aria-hidden="true" />
      <Quiet>
        <Scene phase={phase} tone={tone} />
      </Quiet>
      <div className="grain" aria-hidden="true" />
    </>
  );
}
