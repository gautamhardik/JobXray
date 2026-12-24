"use client";

// One box for everything: pasted text, a link, or screenshots that are pasted, dropped or chosen.

import Link from "next/link";
import { useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";

import type { Limits } from "@/lib/api";
import { readInput } from "@/lib/input";

const SENT_AS_IS = ["image/png", "image/jpeg", "image/webp"];
const MAX_SIDE = 2400;

function readFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("read"));
    reader.readAsDataURL(file);
  });
}

// Re-encode screenshots the server can't take (GIF, BMP, AVIF, or too large) as JPEG.
async function normalise(file: File, maxBytes: number): Promise<string> {
  const original = await readFile(file);
  if (SENT_AS_IS.includes(file.type) && file.size <= maxBytes) return original;

  const img = await new Promise<HTMLImageElement>((resolve, reject) => {
    const el = new Image();
    el.onload = () => resolve(el);
    el.onerror = () => reject(new Error("decode"));
    el.src = original;
  });
  let scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
  for (let attempt = 0; attempt < 6; attempt++) {
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
    const context = canvas.getContext("2d");
    if (!context) throw new Error("canvas");
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(img, 0, 0, canvas.width, canvas.height);
    const jpeg = canvas.toDataURL("image/jpeg", 0.88);
    if ((jpeg.length * 3) / 4 <= maxBytes) return jpeg;
    scale *= 0.75;
  }
  throw new Error("size");
}

type Props = {
  value: string;
  onChange: (value: string) => void;
  images: string[];
  onImages: Dispatch<SetStateAction<string[]>>;
  onSubmit: () => void;
  busy: boolean;
  limits: Limits;
};

export default function PasteBox({ value, onChange, images, onImages, onSubmit, busy, limits }: Props) {
  const [imageError, setImageError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  // Places promised to pictures that are still being read, so two quick drops never collide.
  const reserved = useRef(0);
  const attached = images.length > 0;
  const max = limits.max_screenshots;
  const over = value.length > limits.max_input_chars;
  const canSubmit = (attached || value.trim().length > 0) && !over && !busy;

  async function takeFiles(files: File[]) {
    const pictures = files.filter((f) => f.type.startsWith("image/"));
    if (files.length > 0 && pictures.length === 0) {
      setImageError("Only screenshots can be added. For a PDF or document (like an offer letter), take a screenshot of it or paste its text.");
      return;
    }
    const room = max - images.length - reserved.current;
    const taken = pictures.slice(0, Math.max(0, room));
    setImageError(pictures.length > taken.length ? `At most ${max} screenshots can be checked at a time.` : null);
    reserved.current += taken.length;
    for (const file of taken) {
      try {
        const picture = await normalise(file, limits.max_image_bytes);
        onImages((now) => (now.length < max ? [...now, picture] : now));
      } catch {
        setImageError("That image couldn't be opened. Take a PNG or JPEG screenshot instead.");
      } finally {
        reserved.current -= 1;
      }
    }
  }

  // Pasting a screenshot works anywhere on the page.
  const take = useRef(takeFiles);
  useEffect(() => {
    take.current = takeFiles;
  });
  useEffect(() => {
    const onPaste = (event: ClipboardEvent) => {
      const files = Array.from(event.clipboardData?.files ?? []);
      // Word and Excel put a picture of the text on the clipboard next to the text itself: in the box, the text wins.
      const typed = event.target instanceof HTMLTextAreaElement && Boolean(event.clipboardData?.getData("text/plain").trim());
      if (files.length > 0 && !typed) {
        event.preventDefault();
        void take.current(files);
      }
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, []);

  const input = readInput(value);
  const characters = `${value.length.toLocaleString()} / ${limits.max_input_chars.toLocaleString()}`;
  const status = over
    ? `${characters}: remove ${(value.length - limits.max_input_chars).toLocaleString()} characters`
    : attached
      ? `${images.length} screenshot${images.length > 1 ? "s" : ""} attached`
      : "url" in input
        ? input.text
          ? "JobXray will read your message and the job link in it"
          : "Link detected: JobXray will read this page"
        : characters;

  return (
    <form
      className="console"
      data-glow
      onSubmit={(event) => {
        event.preventDefault();
        if (canSubmit) onSubmit();
      }}
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        const files = Array.from(event.dataTransfer.files);
        if (files.length > 0) {
          event.preventDefault();
          void takeFiles(files);
        }
      }}
    >
      <label htmlFor="messages" className="tagline">
        {attached
          ? "Add any other messages you received with it (optional)."
          : "Paste the recruiter or job messages you received, a link to the job posting, or add a screenshot."}
      </label>

      {attached && (
        <ul className="image-strip">
          {images.map((src, index) => (
            <li key={`${index}-${src.length}`}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={src} alt={`Screenshot ${index + 1} to investigate`} />
              <button type="button" className="link" onClick={() => onImages((now) => now.filter((_, i) => i !== index))}>
                Remove<span className="sr-only"> screenshot {index + 1}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className={value.trim() ? "input-frame has-text" : "input-frame"}>
        <span className="input-scan" aria-hidden="true" />
        <textarea
          id="messages"
          className={attached ? "added-text" : undefined}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          aria-describedby="input-status privacy-note"
          aria-invalid={over}
          placeholder={attached ? "Optional: paste the rest of the chat" : "Paste the messages or a job posting link here…"}
        />
      </div>

      <div className="paste-footer">
        <div className="paste-tools">
          <input
            ref={picker}
            type="file"
            accept="image/*"
            multiple
            hidden
            aria-hidden="true"
            tabIndex={-1}
            onChange={(event) => {
              void takeFiles(Array.from(event.target.files ?? []));
              event.target.value = ""; // the same file can be chosen again
            }}
          />
          <button type="button" className="secondary" onClick={() => picker.current?.click()} disabled={images.length >= max}>
            Add screenshot
          </button>
          <span id="input-status" className={over ? "counter over" : "counter"}>
            {status}
          </span>
          {/* Read out only when the state changes, not on every key. */}
          <span className="sr-only" role="status">
            {over ? "The text is too long." : attached ? `${images.length} screenshot${images.length > 1 ? "s" : ""} attached.` : "url" in input ? "Link detected." : ""}
          </span>
        </div>
        <button type="submit" className="primary" disabled={!canSubmit} data-magnet>
          {busy ? "Starting…" : "Investigate"}
        </button>
      </div>
      {imageError && (
        <p className="message" role="alert">
          {imageError}
        </p>
      )}
      <p id="privacy-note" className="muted small">
        Your text goes to an outside AI service{limits.keeps_prompts ? ", which may keep it" : ""}, after ID numbers, codes and phone numbers are removed.{" "}
        {limits.screenshots_stay ? (
          "Screenshots are read on JobXray's own server and the pictures are not sent on."
        ) : (
          <>
            Screenshots are sent <strong>as they are</strong>, so cover anything private.
          </>
        )}{" "}
        Results are deleted after {limits.result_hours} hours.{" "}
        <Link href="/privacy" target="_blank">
          Privacy<span className="sr-only"> (opens in a new tab)</span>
        </Link>
      </p>
    </form>
  );
}
