import { ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, Overview as OverviewData, Summary } from "../api";
import { StatusSplit, TrendChart } from "../components/Charts";
import { IconAlert } from "../components/icons";
import { EmptyState, ErrorState, Panel, RateBar, Skeleton } from "../components/ui";
import { addDays, daysBetween, fullDate, hours, isoLocal, num, parseIso, pct } from "../lib/format";

export type Range = { start: string; end: string };

function Delta({ cur, prev, unit, goodWhen }: { cur: number | null; prev: number | null | undefined; unit: string; goodWhen: "up" | "down" }) {
  if (cur == null || prev == null) return <span className="kpi-note">&nbsp;</span>;
  const d = cur - prev;
  if (Math.abs(d) < 0.05) return <span className="kpi-note">No change vs previous period</span>;
  const good = goodWhen === "up" ? d > 0 : d < 0;
  return <span className={`kpi-note ${good ? "good" : "bad"}`}>{d > 0 ? "+" : "−"}{Math.abs(d).toFixed(unit === "pts" ? 1 : 0)}{unit ? ` ${unit}` : ""} vs previous period</span>;
}

function Kpi({ label, value, note }: { label: string; value: string; note: ReactNode }) {
  return <div className="kpi"><span className="kpi-label">{label}</span><strong className="kpi-value num">{value}</strong>{note}</div>;
}

const ANOMALY: Record<string, string> = { consecutive_absence: "Absence streak", frequent_late: "Frequent lateness" };
const countLabel = (type: string, n: number) => (type === "consecutive_absence" ? `${n} days in a row` : `${n} late days`);

export default function Overview({ range }: { range: Range }) {
  const [data, setData] = useState<OverviewData | null>(null);
  const [prev, setPrev] = useState<Summary | null>(null);
  const [names, setNames] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const mine = ++seq.current;
    setLoading(true); setError(""); setPrev(null);
    try {
      const o = await api.overview(range.start, range.end);
      if (mine !== seq.current) return;
      setData(o);
      const n = daysBetween(range.start, range.end);
      const pe = isoLocal(addDays(parseIso(range.start), -1));
      const ps = isoLocal(addDays(parseIso(pe), -(n - 1)));
      api.overview(ps, pe).then((p) => mine === seq.current && setPrev(p.summary)).catch(() => undefined);
      if (o.anomalies.length) {
        api.employees(range.start, range.end, 0, 500).then((e) => {
          if (mine === seq.current) setNames(Object.fromEntries(e.items.map((i) => [i.key, i.name])));
        }).catch(() => undefined);
      }
    } catch (err) {
      if (mine !== seq.current) return;
      setData(null); setError(err instanceof ApiError ? err.message : "Request failed");
    } finally { if (mine === seq.current) setLoading(false); }
  }, [range.start, range.end]);
  useEffect(() => { void load(); }, [load]);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (loading && !data) return <OverviewSkeleton />;
  if (!data) return null;
  const s = data.summary;
  if (s.total_records === 0)
    return <Panel><EmptyState title="No attendance records in this period">
      There is nothing between {fullDate(range.start)} and {fullDate(range.end)}. Choose a wider range, such as the last 12 months.
    </EmptyState></Panel>;

  const dq = data.data_quality;
  const depts = [...data.by_department].sort((a, b) => (a.summary.attendance_rate ?? 101) - (b.summary.attendance_rate ?? 101));
  return (
    <div className={`stack ${loading ? "is-loading" : ""}`}>
      {(dq.errors > 0 || dq.warnings > 0) && (
        <div className="notice notice-warn" role="status"><IconAlert />
          <div><strong>{num(dq.errors + dq.warnings)} records failed data checks in this period</strong>
            <p>{dq.errors} errors and {dq.warnings} warnings. Figures below may be slightly off until the source data is corrected.</p></div>
        </div>
      )}

      <section className="kpis" aria-label="Key figures">
        <Kpi label="Attendance rate" value={pct(s.attendance_rate)} note={<Delta cur={s.attendance_rate} prev={prev?.attendance_rate} unit="pts" goodWhen="up" />} />
        <Kpi label="Late rate" value={pct(s.late_rate)} note={<Delta cur={s.late_rate} prev={prev?.late_rate} unit="pts" goodWhen="down" />} />
        <Kpi label="Absent days" value={num(s.absent)} note={<Delta cur={s.absent} prev={prev?.absent} unit="" goodWhen="down" />} />
        <Kpi label="Leave days" value={num(s.leave)} note={<span className="kpi-note">Approved leave</span>} />
        <Kpi label="Average hours" value={hours(s.avg_worked_hours)} note={<span className="kpi-note">Per day worked</span>} />
      </section>

      <div className="grid-main">
        <Panel title="Attendance rate by day" subtitle="Weekends and holidays are left out"><TrendChart data={data.daily_trend} /></Panel>
        <Panel title="Where the days went" subtitle={`${fullDate(range.start)} – ${fullDate(range.end)}`}><StatusSplit s={s} /></Panel>
      </div>

      <div className="grid-main">
        <Panel title="Departments" subtitle="Lowest attendance first" className="flush">
          <div className="scroll"><table className="table">
            <thead><tr><th>Department</th><th className="w-rate">Attendance</th><th className="r">Late</th><th className="r">Absent</th></tr></thead>
            <tbody>{depts.map((g) => (
              <tr key={g.key}><td className="strong">{g.name}</td><td><RateBar value={g.summary.attendance_rate} /></td>
                <td className="r num">{num(g.summary.late)}</td><td className="r num">{num(g.summary.absent)}</td></tr>))}</tbody>
          </table></div>
        </Panel>
        <Panel title="Needs attention" subtitle="Patterns worth a conversation">
          {data.anomalies.length === 0
            ? <EmptyState title="Nothing unusual">No long absences or repeated lateness in this period.</EmptyState>
            : <ul className="attn">{data.anomalies.slice(0, 8).map((a, i) => (
                <li key={i}>
                  <div><strong>{names[a.employee_id] ?? a.employee_id}</strong>
                    <span className="muted">{names[a.employee_id] ? ` · ${a.employee_id}` : ""}</span>
                    <p>{ANOMALY[a.type] ?? a.type}</p></div>
                  <span className={`chip ${a.type === "consecutive_absence" ? "chip-bad" : "chip-late"}`}>{countLabel(a.type, a.count)}</span>
                </li>))}</ul>}
        </Panel>
      </div>
    </div>
  );
}

function OverviewSkeleton() {
  return (
    <div className="stack" aria-busy="true" aria-label="Loading overview">
      <div className="kpis">{Array.from({ length: 5 }, (_, i) => <div className="kpi" key={i}><Skeleton h={12} w="60%" /><Skeleton h={28} w="45%" /><Skeleton h={12} w="70%" /></div>)}</div>
      <div className="grid-main"><Panel><Skeleton h={270} /></Panel><Panel><Skeleton h={200} /></Panel></div>
    </div>
  );
}
