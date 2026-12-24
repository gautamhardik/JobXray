// The offer letter the 3D scene scans, drawn twice with the same layout: once as paper,
// once as the X-ray film that shows what the wording is really asking for.

type Row = { text: string; flag?: string; bold?: boolean; gap?: number };

const ROWS: Row[] = [
  { text: "Congratulations! You have been selected.", bold: true, gap: 26 },
  { text: "Role: Data Analyst Intern, work from home" },
  { text: "Stipend: ₹25,000 a month", gap: 30 },
  { text: "Pay ₹1,999 registration fee today", flag: "ASKS FOR MONEY" },
  { text: "Share the OTP to confirm your seat", flag: "ASKS FOR A CODE", gap: 30 },
  { text: "Offer closes at 6 PM. Do not delay.", flag: "PRESSURE" },
  { text: "Reply to hr.nexora@gmail.com", flag: "FREE MAIL ADDRESS" },
];

export const WIDTH = 1024;
export const HEIGHT = 1400;
export type Layer = "paper" | "film" | "lines" | "flags";

export function drawLetter(layer: Layer): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const c = canvas.getContext("2d")!;
  const paper = layer === "paper";
  const cyan = "rgba(234, 244, 238, 0.95)"; // on film, ink shows as light
  const red = "rgba(255, 86, 62, 1)";

  if (paper) {
    const shade = c.createLinearGradient(0, 0, WIDTH, HEIGHT);
    shade.addColorStop(0, "#ffffff");
    shade.addColorStop(1, "#ecebf5");
    c.fillStyle = shade;
    c.fillRect(0, 0, WIDTH, HEIGHT);
  } else if (layer === "film") {
    c.fillStyle = "#0c100e";
    c.fillRect(0, 0, WIDTH, HEIGHT);
    c.strokeStyle = "rgba(234, 244, 238, 0.1)";
    c.lineWidth = 1;
    for (let x = 0; x <= WIDTH; x += 64) line(c, x, 0, x, HEIGHT);
    for (let y = 0; y <= HEIGHT; y += 64) line(c, 0, y, WIDTH, y);
  }
  if (layer === "lines" || layer === "flags") {
    // A sheet of film of its own, clear enough to see the sheet under it.
    c.fillStyle = layer === "lines" ? "rgba(12, 16, 14, 0.5)" : "rgba(12, 16, 14, 0.3)";
    c.fillRect(0, 0, WIDTH, HEIGHT);
    c.strokeStyle = "rgba(234, 244, 238, 0.55)";
    c.lineWidth = 6;
    c.strokeRect(3, 3, WIDTH - 6, HEIGHT - 6);
  }
  const showLines = layer !== "flags";
  const showFlags = layer === "film" || layer === "flags";

  // Letterhead
  if (paper) {
    c.fillStyle = "#111614";
    c.fillRect(90, 96, 76, 76);
    c.font = "700 40px system-ui, sans-serif";
    c.fillText("NEXORA TECHNOLOGIES", 196, 132);
    c.font = "400 26px system-ui, sans-serif";
    c.fillStyle = "#5c6862";
    c.fillText("Human Resources · Offer of internship", 196, 170);
    c.fillStyle = "#111614";
    c.fillRect(90, 220, WIDTH - 180, 3);
  } else if (showLines) {
    c.strokeStyle = cyan;
    c.lineWidth = 3;
    c.strokeRect(90, 96, 76, 76);
    c.strokeRect(196, 100, 520, 36);
    c.strokeRect(196, 150, 440, 22);
    line(c, 90, 221, WIDTH - 90, 221);
  }

  let y = 310;
  for (const row of ROWS) {
    const flagged = Boolean(row.flag);
    c.font = `${row.bold ? 700 : 500} 38px system-ui, sans-serif`;
    const width = c.measureText(row.text).width;
    if (paper) {
      c.fillStyle = "#111614";
      c.fillText(row.text, 90, y);
    } else if (flagged ? showFlags : showLines) {
      c.fillStyle = flagged ? red : cyan;
      c.globalAlpha = flagged ? 1 : 0.8;
      c.fillText(row.text, 90, y);
      c.globalAlpha = 1;
    }
    if (flagged && showFlags) {
      c.strokeStyle = red;
      c.lineWidth = 4;
      c.strokeRect(70, y - 46, width + 40, 66);
      c.fillStyle = red;
      c.font = "700 24px ui-monospace, monospace";
      const tag = row.flag!;
      const tagWidth = c.measureText(tag).width + 24;
      c.fillRect(70, y + 20, tagWidth, 36);
      c.fillStyle = "#0c100e";
      c.fillText(tag, 82, y + 46);
    }
    y += 96 + (row.gap ?? 0) + (flagged ? 34 : 0);
  }

  // The rest of the letter: plain filler lines.
  for (let i = 0; i < 4; i++) {
    const w = [760, 820, 690, 420][i];
    if (paper) {
      c.fillStyle = "#c3c2d2";
      c.fillRect(90, y + i * 44, w, 14);
    } else if (showLines) {
      c.strokeStyle = "rgba(234, 244, 238, 0.5)";
      c.lineWidth = 2;
      c.strokeRect(90, y + i * 44, w, 14);
    }
  }
  return canvas;
}

function line(c: CanvasRenderingContext2D, x1: number, y1: number, x2: number, y2: number) {
  c.beginPath();
  c.moveTo(x1, y1);
  c.lineTo(x2, y2);
  c.stroke();
}
