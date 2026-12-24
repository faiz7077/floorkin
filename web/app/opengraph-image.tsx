import { ImageResponse } from "next/og";

export const alt = "Floorkin: group calls where the AI knows when to talk";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function Image() {
  const dot = { width: 120, height: 120, marginRight: 28 };
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "space-between", padding: 80, color: "#f3f7f6", background: "linear-gradient(120deg, #10333b 0%, #132128 45%, #4a3326 100%)" }}>
        <div style={{ display: "flex" }}>
          <div style={{ ...dot, borderRadius: 60, background: "#8ed8ff" }} />
          <div style={{ ...dot, borderRadius: 34, background: "#ffc266" }} />
          <div style={{ ...dot, borderRadius: 14, background: "#ff93a6" }} />
        </div>
        <div style={{ display: "flex", flexDirection: "column" }}>
          <div style={{ fontSize: 40, opacity: 0.8 }}>Floorkin</div>
          <div style={{ fontSize: 76, lineHeight: 1.1, marginTop: 12 }}>Group calls where the AI knows when to talk.</div>
        </div>
      </div>
    ),
    size,
  );
}
