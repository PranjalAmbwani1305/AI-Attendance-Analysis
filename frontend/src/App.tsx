import { ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { api, setToken, setUnauthorizedHandler } from "./api";
import { IconAssistant, IconDownload, IconForecast, IconOverview, IconPeople, IconSignOut } from "./components/icons";
import { Avatar, Logo } from "./components/ui";
import { addDays, fullDate, isoLocal, ROLE_LABEL } from "./lib/format";
import Assistant from "./pages/Assistant";
import Employees from "./pages/Employees";
import Forecast from "./pages/Forecast";
import Login from "./pages/Login";
import Overview, { Range } from "./pages/Overview";

type Page = "overview" | "employees" | "forecast" | "assistant";
const PAGES: { id: Page; label: string; title: string; icon: ReactNode; needs?: "analyst" | "any"; usesRange: boolean }[] = [
  { id: "overview", label: "Overview", title: "Attendance overview", icon: <IconOverview />, usesRange: true },
  { id: "employees", label: "Employees", title: "Employees", icon: <IconPeople />, needs: "analyst", usesRange: true },
  { id: "forecast", label: "Forecast", title: "Forecast", icon: <IconForecast />, needs: "analyst", usesRange: false },
  { id: "assistant", label: "Assistant", title: "Assistant", icon: <IconAssistant />, usesRange: false },
];
const PRESETS = [{ id: "7", label: "7 days" }, { id: "30", label: "30 days" }, { id: "90", label: "90 days" }, { id: "365", label: "12 months" }];

const fromHash = (): Page => (PAGES.find((p) => p.id === location.hash.slice(1))?.id ?? "overview");

function Shell({ role, username, onLogout }: { role: string; username: string; onLogout: () => void }) {
  const analyst = role === "admin" || role === "hr" || role === "manager";
  const pages = useMemo(() => PAGES.filter((p) => !p.needs || analyst), [analyst]);
  const [page, setPage] = useState<Page>(() => (pages.some((p) => p.id === fromHash()) ? fromHash() : "overview"));
  useEffect(() => {
    const on = () => setPage(pages.some((p) => p.id === fromHash()) ? fromHash() : "overview");
    window.addEventListener("hashchange", on); return () => window.removeEventListener("hashchange", on);
  }, [pages]);

  const [preset, setPreset] = useState("30");
  const [custom, setCustom] = useState<Range>(() => ({ start: isoLocal(addDays(new Date(), -29)), end: isoLocal(new Date()) }));
  const range = useMemo<Range>(() => {
    if (preset === "custom") return custom;
    const end = new Date();
    return { start: isoLocal(addDays(end, -(Number(preset) - 1))), end: isoLocal(end) };
  }, [preset, custom]);

  const [exportError, setExportError] = useState("");
  const meta = PAGES.find((p) => p.id === page)!;

  return (
    <div className="app">
      <nav className="sidebar" aria-label="Main">
        <div className="brand-row"><Logo /><span>Pulse</span></div>
        <ul>{pages.map((p) => (
          <li key={p.id}><a href={`#${p.id}`} className={p.id === page ? "active" : ""} aria-current={p.id === page ? "page" : undefined}>{p.icon}<span>{p.label}</span></a></li>))}
        </ul>
        <div className="user">
          <Avatar name={username} />
          <div><strong>{username}</strong><span>{ROLE_LABEL[role] ?? role}</span></div>
          <button className="icon-btn" onClick={onLogout} aria-label="Sign out" title="Sign out"><IconSignOut /></button>
        </div>
      </nav>

      <div className="content">
        <header className="topbar">
          <div className="titles">
            <h1>{meta.title}</h1>
            {meta.usesRange && <p className="sub">{fullDate(range.start)} – {fullDate(range.end)}</p>}
          </div>
          <div className="tools">
            {meta.usesRange && (
              <div className="range">
                <div className="seg" role="group" aria-label="Date range">
                  {PRESETS.map((p) => <button key={p.id} className={preset === p.id ? "on" : ""} aria-pressed={preset === p.id} onClick={() => setPreset(p.id)}>{p.label}</button>)}
                  <button className={preset === "custom" ? "on" : ""} aria-pressed={preset === "custom"} onClick={() => setPreset("custom")}>Custom</button>
                </div>
                {preset === "custom" && (
                  <div className="dates">
                    <input type="date" aria-label="From" value={custom.start} max={custom.end} onChange={(e) => e.target.value && setCustom({ ...custom, start: e.target.value })} />
                    <span className="muted">to</span>
                    <input type="date" aria-label="To" value={custom.end} min={custom.start} onChange={(e) => e.target.value && setCustom({ ...custom, end: e.target.value })} />
                  </div>)}
              </div>)}
            {analyst && meta.usesRange && (
              <button className="btn btn-secondary" onClick={() => { setExportError(""); api.downloadCsv(range.start, range.end).catch((e) => setExportError(String(e.message))); }}>
                <IconDownload /> Export CSV</button>)}
            <button className="icon-btn only-mobile" onClick={onLogout} aria-label="Sign out"><IconSignOut /></button>
          </div>
        </header>
        <main id="main">
          {exportError && <div className="notice notice-bad" role="alert"><div><strong>Export failed</strong><p>{exportError}</p></div></div>}
          {page === "overview" && <Overview range={range} />}
          {page === "employees" && <Employees range={range} />}
          {page === "forecast" && <Forecast />}
          {page === "assistant" && <Assistant />}
        </main>
      </div>
    </div>
  );
}

export default function App() {
  const [session, setSession] = useState<{ role: string; username: string } | null>(null);
  const logout = useCallback(() => { setToken(null); setSession(null); history.replaceState(null, "", location.pathname); }, []);
  useEffect(() => { setUnauthorizedHandler(logout); }, [logout]);
  return session ? <Shell {...session} onLogout={logout} /> : <Login onLogin={(role, username) => setSession({ role, username })} />;
}
