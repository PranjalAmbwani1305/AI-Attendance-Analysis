import { useCallback, useEffect, useState } from "react";
import { api, ApiError, Forecast as F } from "../api";
import { ForecastChart } from "../components/Charts";
import { IconAlert, IconCheck } from "../components/icons";
import { ErrorState, Panel, Skeleton } from "../components/ui";
import { longDate, pct } from "../lib/format";

export default function Forecast() {
  const [f, setF] = useState<F | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    setError(""); setF(null);
    api.forecast().then(setF).catch((e) => setError(e instanceof ApiError ? e.message : "Forecast unavailable"));
  }, []);
  useEffect(load, [load]);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!f) return <Panel><Skeleton h={270} /></Panel>;
  const b = f.backtest;
  return (
    <div className="stack">
      {f.warnings.map((w) => <div className="notice notice-warn" key={w} role="status"><IconAlert /><div><p>{w}</p></div></div>)}
      <div className="grid-main">
        <Panel title="Expected attendance, next working days" subtitle="The shaded band is the range we expect 8 times out of 10"><ForecastChart f={f.forecast} /></Panel>
        <Panel title="How reliable is this?">
          <p className="body">Built from the last {f.history_points} working days, giving more weight to recent weeks and to the same weekday.</p>
          {b.n > 0 && b.mae != null && (
            <p className="body">We replayed it over the previous {b.n} days. On average it was off by <strong>{b.mae.toFixed(1)} points</strong>
              {b.baseline_mae != null && <>, compared with {b.baseline_mae.toFixed(1)} points for simply assuming “same as last week”</>}.</p>)}
          {b.beats_baseline != null && (
            <span className={`chip ${b.beats_baseline ? "chip-ok" : "chip-late"}`}>{b.beats_baseline && <IconCheck size={13} />}{b.beats_baseline ? "Better than the simple baseline" : "Not better than the simple baseline"}</span>)}
        </Panel>
      </div>
      <Panel title="Day by day" className="flush">
        <div className="scroll"><table className="table">
          <thead><tr><th>Date</th><th className="r">Expected</th><th className="r">Likely range</th></tr></thead>
          <tbody>{f.forecast.map((d) => <tr key={d.date}><td className="strong">{longDate(d.date)}</td><td className="r num">{pct(d.expected)}</td><td className="r num">{pct(d.low)} – {pct(d.high)}</td></tr>)}</tbody>
        </table></div>
      </Panel>
      {f.unusual_days.length > 0 && (
        <Panel title="Unusual recent days" subtitle="Days that were far from what we would have expected">
          <ul className="plain">{f.unusual_days.map((u) => <li key={u.date}><strong>{longDate(u.date)}</strong> <span className="muted">· {pct(u.actual)} actual, {pct(u.expected)} expected</span></li>)}</ul>
        </Panel>)}
    </div>
  );
}
