"use client";

// A web address that keeps changing into its imitations, with the changed part marked.

import { useEffect, useState } from "react";

const REAL = "careers.nexora.com";
const FAKES: [before: string, changed: string, after: string][] = [
  ["careers.nexor", "a-jobs", ".com"],
  ["careers.ne", "х", "ora.com"], // a Cyrillic letter that looks like x
  ["nexora.com.", "apply-hr", ".co"],
  ["careers.nexora.", "co.in.net", ""],
];

export default function Lookalike() {
  const [at, setAt] = useState(-1);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setAt(1);
      return;
    }
    const timer = setInterval(() => setAt((now) => (now + 2) % (FAKES.length + 1) - 1), 1900);
    return () => clearInterval(timer);
  }, []);
  const fake = at >= 0 ? FAKES[at] : null;
  return (
    <p className={fake ? "address address-fake" : "address"} aria-label={`Example: the real address ${REAL} and imitations of it`}>
      <span aria-hidden="true">
        {fake ? (
          <>
            {fake[0]}
            <mark>{fake[1]}</mark>
            {fake[2]}
          </>
        ) : (
          REAL
        )}
      </span>
      <span className="address-tag" aria-hidden="true">
        {fake ? "imitation" : "the real one"}
      </span>
    </p>
  );
}
