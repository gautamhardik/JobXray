import assert from "node:assert/strict";
import { test } from "node:test";

import { readInput } from "../lib/input.ts";

test("a link alone is a link", () => {
  assert.deepEqual(readInput(" https://example.org/jobs/1 "), { url: "https://example.org/jobs/1" });
  assert.deepEqual(readInput("www.linkedin.com/jobs/view/1"), { url: "https://www.linkedin.com/jobs/view/1" });
});

test("a message around a job link is never dropped", () => {
  const message = "You are selected https://www.linkedin.com/jobs/view/4012345678 . Pay Rs 2,000 registration fee by UPI to hr@okaxis today";
  assert.deepEqual(readInput(message), { url: "https://www.linkedin.com/jobs/view/4012345678", text: message });
});

test("file names and amounts are not websites", () => {
  for (const value of ["offer-letter.pdf", "Rs.5000", "report.docx", "hr@gmail.com", "3.5"]) assert.deepEqual(readInput(value), { text: value });
});

test("other links stay part of the message", () => {
  const message = "Apply at https://forms.gle/x now";
  assert.deepEqual(readInput(message), { text: message });
  const two = "https://linkedin.com/jobs/view/1 and https://naukri.com/job/2";
  assert.deepEqual(readInput(two), { text: two });
});
