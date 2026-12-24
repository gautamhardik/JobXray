// What the person typed: a link, a message, or a message with a job link in it.
// No imports, so the tests can run it directly.

// Sites where people find job posts. A message with one link to one of them is
// investigated together with that page. The message itself is never dropped.
const JOB_SITES =
  /(^|\.)(linkedin\.com|lnkd\.in|naukri\.com|internshala\.com|indeed\.com|glassdoor\.(com|co\.in)|foundit\.in|unstop\.com|wellfound\.com)$/i;
const URL_IN_TEXT = /(https?:\/\/|www\.)[^\s<>"')\]]+/gi;
const BARE_DOMAIN = /^(www\.)?[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,24}(\/\S*)?$/i;
// "offer.pdf" is a file name, not a website.
const FILE_NAME = /^[^/]*\.(pdf|docx?|xlsx?|pptx?|txt|csv|rtf|odt|png|jpe?g|gif|webp|bmp|heic|zip|rar|mp[34]|apk|exe)$/i;

export type TextInput = { url: string; text?: string } | { text: string };

function withScheme(url: string): string {
  return /^https?:\/\//i.test(url) ? url : `https://${url}`;
}

function valid(url: string): string | null {
  try {
    return new URL(url).hostname.includes(".") ? url : null;
  } catch {
    return null;
  }
}

export function readInput(value: string): TextInput {
  const trimmed = value.trim();
  if (/^https?:\/\/\S+$/i.test(trimmed) && valid(trimmed)) return { url: trimmed };
  if (BARE_DOMAIN.test(trimmed) && !FILE_NAME.test(trimmed) && !trimmed.includes("@")) {
    const url = valid(withScheme(trimmed));
    if (url) return { url };
  }
  const jobLinks = new Set<string>();
  for (const found of trimmed.match(URL_IN_TEXT) ?? []) {
    const url = valid(withScheme(found.replace(/[.,;:!?*_]+$/, "")));
    if (url && JOB_SITES.test(new URL(url).hostname)) jobLinks.add(url);
  }
  if (jobLinks.size === 1) return { url: [...jobLinks][0], text: trimmed };
  return { text: value };
}
