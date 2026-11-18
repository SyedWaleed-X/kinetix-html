import React from "react";
import { AbsoluteFill, OffthreadVideo, Easing, interpolate, staticFile, useCurrentFrame,
  useVideoConfig, delayRender, continueRender } from "remotion";

const font = new FontFace("BenchFont", `url(${staticFile("Archivo.ttf")})`, { weight: "100 900", stretch: "62% 125%" });
const waiting = delayRender("font");
font.load().then((f) => { document.fonts.add(f); continueRender(waiting); });

export const Bench: React.FC = () => {
  const f = useCurrentFrame();
  const { durationInFrames: n } = useVideoConfig();
  const enter = interpolate(f, [0, 30], [0, 1], { easing: Easing.out(Easing.cubic), extrapolateRight: "clamp" });
  const leave = interpolate(f, [n - 30, n - 1], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <OffthreadVideo src={staticFile("clip60.mp4")} muted
        style={{ width: "100%", height: "100%", filter: "saturate(1.25) contrast(1.1)" }} />
      <div style={{ position: "absolute", left: 120, top: 760, font: '900 120px/1 "BenchFont"', color: "#fff",
        letterSpacing: "-0.02em", whiteSpace: "nowrap", opacity: Math.min(enter, leave),
        transform: `translateY(${80 * (1 - enter)}px)` }}>KINETIX BENCH</div>
      <div style={{ position: "absolute", left: 0, bottom: 0, height: 12, background: "#ffcc00",
        width: `${(f / (n - 1)) * 100}%` }} />
    </AbsoluteFill>
  );
};
