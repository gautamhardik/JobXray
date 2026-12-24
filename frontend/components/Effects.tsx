"use client";

// Pointer effects for the whole page from one listener: a light that follows the pointer inside
// [data-glow] panels, a slight 3D tilt on [data-tilt] cards, and a pull on [data-magnet] buttons.
// Off for touch and for reduced motion. Everything is set through CSS variables.

import { useEffect } from "react";

export default function Effects() {
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches || !window.matchMedia("(hover: hover)").matches) return;
    let frame = 0;
    let event: PointerEvent | null = null;
    let tilted: HTMLElement | null = null;
    let pulled: HTMLElement | null = null;
    const clear = (element: HTMLElement | null, names: string[]) => names.forEach((name) => element?.style.removeProperty(name));

    function apply() {
      frame = 0;
      if (!event || !(event.target instanceof Element)) return;
      const glow = event.target.closest<HTMLElement>("[data-glow]");
      if (glow) {
        const box = glow.getBoundingClientRect();
        glow.style.setProperty("--mx", `${event.clientX - box.left}px`);
        glow.style.setProperty("--my", `${event.clientY - box.top}px`);
      }
      const tilt = event.target.closest<HTMLElement>("[data-tilt]");
      if (tilted && tilted !== tilt) clear(tilted, ["--rx", "--ry"]);
      tilted = tilt;
      if (tilt) {
        const box = tilt.getBoundingClientRect();
        tilt.style.setProperty("--ry", `${(((event.clientX - box.left) / box.width - 0.5) * 9).toFixed(2)}deg`);
        tilt.style.setProperty("--rx", `${((0.5 - (event.clientY - box.top) / box.height) * 9).toFixed(2)}deg`);
      }
      const magnet = event.target.closest<HTMLElement>("[data-magnet]:not(:disabled)");
      if (pulled && pulled !== magnet) clear(pulled, ["--px", "--py"]);
      pulled = magnet;
      if (magnet) {
        const box = magnet.getBoundingClientRect();
        magnet.style.setProperty("--px", `${((event.clientX - box.left - box.width / 2) * 0.22).toFixed(1)}px`);
        magnet.style.setProperty("--py", `${((event.clientY - box.top - box.height / 2) * 0.3).toFixed(1)}px`);
      }
    }
    const move = (next: PointerEvent) => {
      event = next;
      frame ||= requestAnimationFrame(apply);
    };
    window.addEventListener("pointermove", move, { passive: true });
    return () => {
      window.removeEventListener("pointermove", move);
      cancelAnimationFrame(frame);
    };
  }, []);
  return null;
}
