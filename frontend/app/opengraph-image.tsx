import { ImageResponse } from "next/og";

export const alt = "JobXray: X-ray the job before you apply";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", padding: 90, background: "#e3d6fe", color: "#111614", borderBottom: "28px solid #e9e23c" }}>
        <div style={{ display: "flex", fontSize: 34, letterSpacing: 8, background: "#111614", color: "#e3d6fe", padding: "6px 18px", alignSelf: "flex-start" }}>JOBXRAY</div>
        <div style={{ display: "flex", fontSize: 104, fontWeight: 900, lineHeight: 0.98, textTransform: "uppercase", marginTop: 28, maxWidth: 900 }}>X-ray the job before you apply.</div>
        <div style={{ display: "flex", fontSize: 32, color: "#3d3833", marginTop: 34 }}>Paste an offer. See the evidence. Stop, verify, or proceed.</div>
      </div>
    ),
    size,
  );
}
