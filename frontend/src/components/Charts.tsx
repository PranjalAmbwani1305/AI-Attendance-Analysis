import { useEffect, useMemo, useRef, useState } from "react";
import type { Day, Forecast, Summary } from "../api";
import { longDate, num, pct, shortDate } from "../lib/format";

function useWidth<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    setW(el.clientWidth);
    const ro = new ResizeObserver(() => setW(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

const H = 270;
const M = { t: 14, r: 14, b: 30, l: 44 };

function domain(values: number[]): [number, number] {
  const lo = Math.max(0, Math.floor((Math.min(...values) - 4) / 10) * 10);
  return [Math.min(lo, 90), 100];
}
const ticksFor = (lo: number) => { const step = (100 - lo) / 4; return [0, 1, 2, 3, 4].map((i) => Math.round(lo + i * step)); };

/** Daily attendance rate: line + soft area, y-axis, date labels, hover read-out. */
export function TrendChart({ data }: { data: Day[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const pts = useMemo(() => data.filter((d) => d.attendance_rate !== null) as (Day & { attendance_rate: number })[], [data]);
  const avg = pts.length ? pts.reduce((a, d) => a + d.attendance_rate, 0) / pts.length : 0;

  const W = Math.max(width - M.l - M.r, 10);
  const [lo, hi] = pts.length ? domain(pts.map((d) => d.attendance_rate)) : [0, 100];
  const x = (i: number) => M.l + (pts.length < 2 ? W / 2 : (i * W) / (pts.length - 1));
  const y = (v: number) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
  const line = pts.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d.attendance_rate).toFixed(1)}`).join(" ");
  const area = pts.length ? `${line} L${x(pts.length - 1).toFixed(1)},${y(lo)} L${x(0).toFixed(1)},${y(lo)} Z` : "";
  const labelCount = Math.max(2, Math.min(7, Math.floor(width / 120)));
  const labelIdx = pts.length < 2 ? [0] : Array.from({ length: labelCount }, (_, k) => Math.round((k * (pts.length - 1)) / (labelCount - 1)));

  function onMove(e: React.PointerEvent<SVGSVGElement>) {
    if (!pts.length) return;
    const r = e.currentTarget.getBoundingClientRect();
    const rel = (e.clientX - r.left - M.l) / W;
    setHover(Math.max(0, Math.min(pts.length - 1, Math.round(rel * (pts.length - 1)))));
  }
  const h = hover != null ? pts[hover] : null;

  return (
    <div className="chart" ref={ref}>
      {width > 0 && pts.length > 0 && (
        <svg width={width} height={H} role="img" aria-label={`Daily attendance rate, averaging ${avg.toFixed(1)} percent over ${pts.length} working days`}
             onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
          {ticksFor(lo).map((t) => (
            <g key={t}>
              <line className="grid" x1={M.l} x2={width - M.r} y1={y(t)} y2={y(t)} />
              <text className="axis" x={M.l - 8} y={y(t)} textAnchor="end" dominantBaseline="middle">{t}%</text>
            </g>
          ))}
          <path className="trend-area" d={area} />
          <path className="trend-line" d={line} />
          {labelIdx.map((i, k) => (
            <text key={i} className="axis" x={x(i)} y={H - 8} textAnchor={k === 0 ? "start" : k === labelIdx.length - 1 ? "end" : "middle"}>
              {shortDate(pts[i]!.date)}
            </text>
          ))}
          {h && <>
            <line className="cross" x1={x(hover!)} x2={x(hover!)} y1={M.t} y2={H - M.b} />
            <circle className="dot" cx={x(hover!)} cy={y(h.attendance_rate)} r={4.5} />
          </>}
        </svg>
      )}
      {h && (
        <div className="tip" style={{ left: Math.min(Math.max(x(hover!), 90), width - 90), top: Math.max(0, y(h.attendance_rate) - 92) }} role="status">
          <strong>{longDate(h.date)}</strong>
          <span className="tip-main">{pct(h.attendance_rate)}</span>
          <span>{num(h.present)} on time · {num(h.late)} late · {num(h.absent)} absent</span>
        </div>
      )}
    </div>
  );
}

export const STATUS = [
  { key: "present", label: "On time", cls: "s-ok" },
  { key: "late", label: "Late", cls: "s-late" },
  { key: "half_day", label: "Half day", cls: "s-half" },
  { key: "absent", label: "Absent", cls: "s-bad" },
  { key: "leave", label: "On leave", cls: "s-leave" },
] as const;

/** One stacked bar showing where all expected days went, with a legend that carries the numbers. */
export function StatusSplit({ s }: { s: Summary }) {
  const total = STATUS.reduce((a, d) => a + s[d.key], 0);
  if (!total) return <p className="muted">No working days in this period.</p>;
  return (
    <div>
      <div className="split" role="img" aria-label={STATUS.map((d) => `${d.label} ${((s[d.key] / total) * 100).toFixed(0)} percent`).join(", ")}>
        {STATUS.map((d) => s[d.key] > 0 && <span key={d.key} className={d.cls} style={{ width: `${(s[d.key] / total) * 100}%` }} />)}
      </div>
      <ul className="legend">
        {STATUS.map((d) => (
          <li key={d.key}>
            <span className={`swatch ${d.cls}`} /><span className="lg-label">{d.label}</span>
            <span className="num lg-val">{num(s[d.key])}</span>
            <span className="num lg-pct">{((s[d.key] / total) * 100).toFixed(1)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Forecast with its 80% range drawn as a band behind the expected line. */
export function ForecastChart({ f }: { f: Forecast["forecast"] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  if (!f.length) return null;
  const W = Math.max(width - M.l - M.r, 10);
  const [lo, hi] = domain(f.map((d) => d.low));
  const x = (i: number) => M.l + (f.length < 2 ? W / 2 : (i * W) / (f.length - 1));
  const y = (v: number) => M.t + (1 - (Math.min(v, hi) - lo) / (hi - lo)) * (H - M.t - M.b);
  const band = `${f.map((d, i) => `${i ? "L" : "M"}${x(i)},${y(d.high)}`).join(" ")} ${[...f].reverse().map((d, k) => `L${x(f.length - 1 - k)},${y(d.low)}`).join(" ")} Z`;
  const line = f.map((d, i) => `${i ? "L" : "M"}${x(i)},${y(d.expected)}`).join(" ");
  return (
    <div className="chart" ref={ref}>
      {width > 0 && (
        <svg width={width} height={H} role="img" aria-label="Expected attendance rate for the next working days with an 80 percent range">
          {ticksFor(lo).map((t) => (
            <g key={t}>
              <line className="grid" x1={M.l} x2={width - M.r} y1={y(t)} y2={y(t)} />
              <text className="axis" x={M.l - 8} y={y(t)} textAnchor="end" dominantBaseline="middle">{t}%</text>
            </g>
          ))}
          <path className="band" d={band} />
          <path className="trend-line" d={line} />
          {f.map((d, i) => (
            <g key={d.date}>
              <circle className="dot small" cx={x(i)} cy={y(d.expected)} r={3.5}><title>{`${longDate(d.date)}: ${pct(d.expected)} (${pct(d.low)} to ${pct(d.high)})`}</title></circle>
              <text className="axis" x={x(i)} y={H - 8} textAnchor="middle">{longDate(d.date).replace(",", "").split(" ").slice(0, 2).join(" ")}</text>
            </g>
          ))}
        </svg>
      )}
    </div>
  );
}
