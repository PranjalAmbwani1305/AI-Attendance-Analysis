import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, EmployeesPage } from "../api";
import { Avatar, EmptyState, ErrorState, Panel, RateBar, Skeleton } from "../components/ui";
import { num } from "../lib/format";
import type { Range } from "./Overview";

export default function Employees({ range }: { range: Range }) {
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<EmployeesPage | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const seq = useRef(0);

  useEffect(() => { setOffset(0); }, [range.start, range.end]);
  const load = useCallback(async () => {
    const mine = ++seq.current;
    setLoading(true); setError("");
    try { const p = await api.employees(range.start, range.end, offset); if (mine === seq.current) setPage(p); }
    catch (e) { if (mine === seq.current) { setPage(null); setError(e instanceof ApiError ? e.message : "Request failed"); } }
    finally { if (mine === seq.current) setLoading(false); }
  }, [range.start, range.end, offset]);
  useEffect(() => { void load(); }, [load]);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (loading && !page) return <Panel><Skeleton h={320} /></Panel>;
  if (!page || page.total === 0) return <Panel><EmptyState title="No employees to show">There are no employees with records in this period.</EmptyState></Panel>;

  const from = offset + 1, to = Math.min(offset + page.limit, page.total);
  return (
    <Panel title="All employees" subtitle={`${num(page.total)} people · lowest attendance first`} className={`flush ${loading ? "is-loading" : ""}`}>
      <div className="scroll"><table className="table">
        <thead><tr><th>Employee</th><th>Department</th><th className="w-rate">Attendance</th><th className="r">Late</th><th className="r">Absent</th><th className="r">Leave</th></tr></thead>
        <tbody>{page.items.map((g) => (
          <tr key={g.key}>
            <td><div className="person"><Avatar name={g.name || g.key} /><div><span className="strong">{g.name || g.key}</span><span className="muted">{g.key}</span></div></div></td>
            <td>{g.department ?? <span className="muted">–</span>}</td>
            <td><RateBar value={g.summary.attendance_rate} /></td>
            <td className="r num">{num(g.summary.late)}</td><td className="r num">{num(g.summary.absent)}</td><td className="r num">{num(g.summary.leave)}</td>
          </tr>))}</tbody>
      </table></div>
      <footer className="pager">
        <span className="muted">Showing {from}–{to} of {num(page.total)}</span>
        <div>
          <button className="btn btn-quiet" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - page.limit))}>Previous</button>
          <button className="btn btn-quiet" disabled={offset + page.limit >= page.total} onClick={() => setOffset(offset + page.limit)}>Next</button>
        </div>
      </footer>
    </Panel>
  );
}
