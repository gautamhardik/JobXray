"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/how-it-works", label: "How it works" },
  { href: "/privacy", label: "Privacy" },
];

export default function Nav() {
  const path = usePathname();
  return (
    <header className="nav">
      <div className="nav-inner">
        <Link
          href="/"
          className="brand"
          aria-label="JobXray home"
          onClick={() => {
            if (path === "/") window.dispatchEvent(new Event("jobxray:home")); // already here: back to the empty box
          }}
        >
          Job<span className="brand-x">X</span>ray
        </Link>
        <nav aria-label="Main">
          {LINKS.map((link) => (
            <Link key={link.href} href={link.href} aria-current={path === link.href ? "page" : undefined}>
              {link.label}
            </Link>
          ))}
          <a className="nav-source" href="https://github.com/gautamhardik/JobXray" target="_blank" rel="noreferrer noopener">
            Source
          </a>
        </nav>
      </div>
      <div className="nav-progress" aria-hidden="true" />
    </header>
  );
}
