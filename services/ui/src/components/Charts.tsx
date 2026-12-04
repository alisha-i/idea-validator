import { useState } from "react";

/** Small SVG charts. Thin marks, rounded data ends, recessive axes, a hover tooltip on every mark (dataviz skill). */

export function Sparkline({ values, label, className = "h-7 w-24" }: { values: number[]; label: string; className?: string }) {
  if (values.length < 2) return <span className="font-mono text-xs text-muted">—</span>;
  const max = Math.max(...values, 1);
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * 100},${28 - (v / max) * 24}`).join(" ");
  return (
    <svg viewBox="0 0 100 30" preserveAspectRatio="none" className={className} role="img" aria-label={label}>
      <polyline points={pts} fill="none" stroke="rgb(var(--signal))" strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      <circle cx="100" cy={28 - (values[values.length - 1] / max) * 24} r="2.4" fill="rgb(var(--signal))" />
    </svg>
  );
}

type Bar = { label: string; value: number; tip?: string };

/** One series of vertical bars (e.g. runs per day). One series → no legend, the title names it. */
export function BarChart({ data, height = 140, format = (v: number) => String(v), title }:
  { data: Bar[]; height?: number; format?: (v: number) => string; title: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(...data.map((d) => d.value), 1);
  const w = 100 / data.length;
  return (
    <figure className="relative" aria-label={title}>
      <svg viewBox={`0 0 100 ${height}`} preserveAspectRatio="none" className="w-full" style={{ height }} role="img" aria-label={title}>
        {[0.25, 0.5, 0.75].map((g) => (
          <line key={g} x1="0" x2="100" y1={height - g * (height - 6)} y2={height - g * (height - 6)} stroke="rgb(var(--line))" strokeWidth="1"
                vectorEffect="non-scaling-stroke" strokeDasharray="2 4" />
        ))}
        {data.map((d, i) => {
          const h = (d.value / max) * (height - 6);
          return (
            <g key={d.label} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={i * w} y="0" width={w} height={height} fill="transparent" />
              <rect x={i * w + w * 0.18} y={height - h} width={w * 0.64} height={Math.max(h, d.value > 0 ? 2 : 0)} rx="1.2"
                    fill={hover === i ? "rgb(var(--signal))" : "rgb(var(--signal) / 0.7)"} className="origin-bottom animate-rise" style={{ transformBox: "fill-box" }} />
            </g>
          );
        })}
        <line x1="0" x2="100" y1={height - 0.5} y2={height - 0.5} stroke="rgb(var(--line))" vectorEffect="non-scaling-stroke" />
      </svg>
      <div className="mt-1 flex justify-between font-mono text-[0.65rem] text-muted">
        <span>{data[0]?.label}</span><span>{data[data.length - 1]?.label}</span>
      </div>
      {hover != null && (
        <div className="pointer-events-none absolute -top-2 z-10 -translate-x-1/2 -translate-y-full whitespace-nowrap rounded-tight border border-line bg-surface px-2 py-1 font-mono text-xs shadow-lg"
             style={{ left: `${(hover + 0.5) * w}%` }}>
          <span className="text-muted">{data[hover].label}</span> <span className="text-ink">{data[hover].tip ?? format(data[hover].value)}</span>
        </div>
      )}
    </figure>
  );
}

type Seg = { key: string; label: string; value: number; color: string };

/** A 100 % bar split into parts, with a legend and direct labels (≤ 4 parts), 2px surface gaps between parts. */
export function StackBar({ parts, title, empty = "No data yet" }: { parts: Seg[]; title: string; empty?: string }) {
  const [hover, setHover] = useState<string | null>(null);
  const total = parts.reduce((s, p) => s + p.value, 0);
  if (!total) return <p className="font-mono text-sm text-muted">{empty}</p>;
  return (
    <figure aria-label={title}>
      <div className="flex h-3 w-full gap-[2px] overflow-hidden rounded-[3px]" role="img" aria-label={parts.map((p) => `${p.label} ${p.value}`).join(", ")}>
        {parts.filter((p) => p.value > 0).map((p) => (
          <span key={p.key} className={`h-full origin-left animate-fill transition-opacity ${hover && hover !== p.key ? "opacity-40" : ""} ${p.color}`}
                style={{ width: `${(p.value / total) * 100}%` }} onMouseEnter={() => setHover(p.key)} onMouseLeave={() => setHover(null)}
                title={`${p.label}: ${p.value} (${Math.round((p.value / total) * 100)}%)`} />
        ))}
      </div>
      <figcaption className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5">
        {parts.map((p) => (
          <span key={p.key} className="flex items-center gap-2 font-mono text-xs text-muted" onMouseEnter={() => setHover(p.key)} onMouseLeave={() => setHover(null)}>
            <span className={`h-2.5 w-2.5 rounded-[2px] ${p.color}`} aria-hidden />
            {p.label} <span className="text-ink">{p.value}</span>
            <span>{Math.round((p.value / total) * 100)}%</span>
          </span>
        ))}
      </figcaption>
    </figure>
  );
}
