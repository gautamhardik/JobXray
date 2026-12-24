import type { Metadata } from "next";

export const metadata: Metadata = { title: "Privacy" };

// Set when the site is built for a server that cannot read pictures itself (SCREENSHOT_READER=model on the API).
const SENT_OUT = process.env.NEXT_PUBLIC_SCREENSHOT_READER === "model";

export default function Privacy() {
  return (
    <main id="main" className="prose">
      <h1>Privacy</h1>
      <p>JobXray has no accounts, no advertising and no tracking. This page says what happens to what you submit.</p>

      <h2>What leaves JobXray</h2>
      <ul>
        <li>
          <strong>Your message</strong> goes to an AI model through OpenRouter. JobXray uses free models, and the companies that run them may keep what they
          receive or use it for training.
        </li>
        <li>
          <strong>Before that</strong>, JobXray removes Aadhaar, PAN, passport and card numbers, one-time codes, passwords and phone numbers from text. This
          is automatic and can miss something.
        </li>
        <li>
          {SENT_OUT ? (
            <>
              <strong>Screenshots</strong> are sent as they are to an AI model through OpenRouter, which reads the text in them. JobXray cannot remove private
              details from a picture, so cover anything you do not want to share before you add it. The picture is not stored by JobXray.
            </>
          ) : (
            <>
              <strong>Screenshots</strong> are read on JobXray&apos;s own server. The picture is not sent on or stored; the text found in it is treated like a
              pasted message. If the operator of a copy of this site has set it to send pictures to an AI service instead, the note under the box says so.
            </>
          )}
        </li>
        <li>
          <strong>Company names and web addresses</strong> are looked up at Wikidata, a domain register, the company&apos;s own website and, if turned on, a
          Google search service. Your message is not sent to them.
        </li>
      </ul>

      <h2>What JobXray keeps</h2>
      <ul>
        <li>The result, which contains short quotes from your message and, for screenshots or a link with a message, the text that was read.</li>
        <li>It is deleted after 24 hours unless the site&apos;s operator has set a different time, or at once when you press “Delete result”.</li>
        <li>The screenshots themselves are not stored, and a pasted message only as the quotes above.</li>
        <li>A scrambled form of your network address, for at most a day, to limit how many checks one visitor can start.</li>
      </ul>

      <h2>Links to results</h2>
      <p>
        Anyone who has the link to a result can read it until it is deleted, including the quotes and any text read from your screenshots, and can delete it. The
        link cannot be guessed.
      </p>
    </main>
  );
}
