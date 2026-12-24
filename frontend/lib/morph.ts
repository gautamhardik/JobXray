import { flushSync } from "react-dom";

/** Change the screen with the browser's own cross-fade and morph, where it has one and motion is wanted.
 *  The change itself never waits on the animation: a tab in the background draws no frames, and a result
 *  that arrives there must still be on the page when the person comes back. */
export function morph(change: () => void) {
  const start = (document as Document & { startViewTransition?: (run: () => void) => unknown }).startViewTransition;
  if (!start || document.visibilityState !== "visible" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return change();
  let done = false;
  const once = () => {
    if (done) return;
    done = true;
    flushSync(change);
  };
  try {
    start.call(document, once);
  } catch {
    once();
  }
  window.setTimeout(once, 350);
}
