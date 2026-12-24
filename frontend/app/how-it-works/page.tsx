import type { Metadata } from "next";

export const metadata: Metadata = { title: "How it works and its limits" };

export default function HowItWorks() {
  return (
    <main id="main" className="prose">
      <h1>How it works and its limits</h1>
      <h2>What the answers mean</h2>
      <ul>
        <li>
          <strong>Stop:</strong> you are asked for money, a code, a PIN or a password; or a link imitates the company; or the company&apos;s own site
          contradicts the message; or you are offered pay for liking, rating or reviewing things online.
        </li>
        <li>
          <strong>Verify first:</strong> nothing above was found, but the offer could not be fully confirmed. This is the most common answer, also for genuine
          jobs.
        </li>
        <li>
          <strong>Proceed:</strong> the company&apos;s own site lists this role, something outside that site supports the company, and nothing in the message
          needs checking. Apply through the official page, not through the message.
        </li>
      </ul>

      <h2>How it decides</h2>
      <p>
        An AI model reads the message and quotes what it claims. JobXray checks that every quote is really there, scans the wording itself for requests for money
        or codes, and looks for the role on the company&apos;s official site. Fixed rules, not the model, turn that into an answer.
      </p>

      <h2>Where it can be wrong</h2>
      <ul>
        <li>A new kind of scam, or unusual wording, can be missed. “Verify first” does not mean an offer is safe.</li>
        <li>Many companies list jobs in ways an automated reader cannot open, so genuine jobs often end at “Verify first”.</li>
        <li>Small and new companies often cannot be confirmed from outside. That is not a sign of fraud.</li>
        <li>A real company&apos;s second website can look like an imitation.</li>
      </ul>
      <p>JobXray gives information, not legal or financial advice, and its result is not proof against anyone.</p>
    </main>
  );
}
