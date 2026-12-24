import Link from "next/link";

export default function Footer() {
  return (
    <footer className="site-footer">
      <nav aria-label="About JobXray">
        <Link href="/how-it-works">How it works and its limits</Link>
        <Link href="/privacy">Privacy</Link>
        <a href="https://github.com/gautamhardik/JobXray" target="_blank" rel="noreferrer noopener">
          Source code
        </a>
      </nav>
      <p>Free, non-commercial and independent. Not connected to any company it checks.</p>
    </footer>
  );
}
