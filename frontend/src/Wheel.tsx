import { useId } from "react";
import type { Sector } from "./api";

export function Wheel({
  sectors,
  angle,
}: {
  sectors: Sector[];
  angle: number;
}) {
  const id = useId().replace(/:/g, "");
  const slices = Array.from(
    { length: Math.max(1, Math.ceil(8 / sectors.length)) },
    () => sectors,
  ).flat();
  const gradients: Record<string, [string, string]> = {
    empty: ["#32314f", "#555574"],
    bonus: ["#68519c", "#a984cc"],
    gift: ["#277b82", "#79cfca"],
  };
  return (
    <div className="orbit">
      <div className="pointer" aria-hidden="true">
        ▼
      </div>
      <svg
        viewBox="-112 -112 224 224"
        role="img"
        aria-label="Колесо наград"
        style={{ transform: "rotate(" + angle + "deg)" }}
      >
        <defs>
          {Object.entries(gradients).map(([k, [a, b]]) => (
            <radialGradient
              key={k}
              id={id + k}
              gradientUnits="userSpaceOnUse"
              r="104"
            >
              <stop stopColor={a} />
              <stop offset="1" stopColor={b} />
            </radialGradient>
          ))}
          <linearGradient id={id + "rim"} x2=".7" y2="1">
            <stop stopColor="#f5edff" />
            <stop offset=".32" stopColor="#a294c0" />
            <stop offset=".55" stopColor="#554568" />
            <stop offset=".82" stopColor="#a89aba" />
            <stop offset="1" stopColor="#d6caed" />
          </linearGradient>
          <radialGradient id={id + "hub"} cx=".35" cy=".2" r=".9">
            <stop stopColor="#d9c9ff" />
            <stop offset=".4" stopColor="#9776b9" />
            <stop offset="1" stopColor="#503d77" />
          </radialGradient>
        </defs>
        <circle r="108" fill={"url(#" + id + "rim)"} />
        <circle r="104" fill="#24253a" />
        {slices.map((p, i) => {
          const step = (2 * Math.PI) / slices.length,
            a = i * step - Math.PI / 2,
            b = a + step,
            m = (a + b) / 2;
          return (
            <g key={i}>
              <path
                d={`M0 0 L${100 * Math.cos(a)} ${100 * Math.sin(a)} A100 100 0 0 1 ${100 * Math.cos(b)} ${100 * Math.sin(b)} Z`}
                fill={"url(#" + id + p.kind + ")"}
                stroke="#292734"
                strokeWidth=".65"
              />
              <g transform={`rotate(${(m * 180) / Math.PI + 90})`}>
                <text
                  y="-66"
                  textAnchor="middle"
                  fontSize="18"
                  fill={p.kind === "bonus" ? "#fff0cc" : "#dedbf3"}
                >
                  {p.kind === "gift" ? "🎁" : p.kind === "bonus" ? "✦" : "☾"}
                </text>
                <text
                  y="-55"
                  textAnchor="middle"
                  fontSize="5"
                  fontWeight="700"
                  fill="#f7f2ff"
                >
                  {p.title.length > 14 ? p.title.slice(0, 13) + "…" : p.title}
                </text>
              </g>
            </g>
          );
        })}
        {Array.from({ length: 72 }, (_, i) => (
          <line
            key={i}
            x1="0"
            y1="-102"
            x2="0"
            y2={i % 3 === 0 ? -105 : -103}
            stroke="#e6daf7"
            strokeWidth=".6"
            transform={`rotate(${5 * i})`}
          />
        ))}
        <circle r="23" fill="#29233680" />
        <circle r="18.5" fill={"url(#" + id + "hub)"} stroke="#eee3ff" />
        <circle r="15.3" fill="none" stroke="#ffffff55" strokeWidth=".5" />
        <text y="8" textAnchor="middle" fill="#fff" fontSize="24">
          ✧
        </text>
      </svg>
    </div>
  );
}
