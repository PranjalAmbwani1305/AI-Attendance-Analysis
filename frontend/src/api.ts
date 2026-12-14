// Typed API client. The access token lives in memory only (not localStorage), so it is
// not readable by injected scripts and disappears on refresh (user logs in again).
export type Summary = {
  total_records: number; present: number; late: number; half_day: number; absent: number; leave: number;
  holiday: number; weekly_off: number; unknown: number;
  attendance_rate: number | null; late_rate: number | null; avg_worked_hours: number | null;
};
export type Group = { key: string; name: string; department: string | null; summary: Summary };
export type Day = { date: string; present: number; late: number; absent: number; attendance_rate: number | null };
export type Anomaly = { type: string; employee_id: string; detail: string; count: number };
export type Overview = {
  range: { start: string; end: string }; summary: Summary; by_department: Group[]; daily_trend: Day[];
  anomalies: Anomaly[]; data_quality: { errors: number; warnings: number };
};
export type EmployeesPage = { total: number; limit: number; offset: number; items: Group[] };
export type Forecast = {
  method: string; history_points: number;
  forecast: { date: string; expected: number; low: number; high: number }[];
  unusual_days: { date: string; actual: number; expected: number }[];
  backtest: { n: number; mae: number | null; baseline_mae: number | null; beats_baseline: boolean | null };
  warnings: string[];
};
export type AssistantAnswer = { intent: string; answer: string };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

let token: string | null = null;
let onUnauthorized: () => void = () => {};
export const setToken = (t: string | null) => { token = t; };
export const setUnauthorizedHandler = (fn: () => void) => { onUnauthorized = fn; };

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body) headers.set("Content-Type", "application/json");
  const res = await fetch(`/api/v1${path}`, { ...init, headers });
  if (res.status === 401 && token) onUnauthorized();
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try { msg = (await res.json()).error?.message ?? msg; } catch { /* non-JSON error body */ }
    throw new ApiError(res.status, msg);
  }
  return res;
}

const qs = (p: Record<string, string | number | undefined>) =>
  "?" + Object.entries(p).filter(([, v]) => v !== undefined && v !== "")
    .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");

export const api = {
  async login(username: string, password: string) {
    const r = await request("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) });
    return (await r.json()) as { access_token: string; role: string };
  },
  overview: async (start: string, end: string) =>
    (await (await request(`/attendance/overview${qs({ start, end })}`)).json()) as Overview,
  employees: async (start: string, end: string, offset: number, limit = 25) =>
    (await (await request(`/attendance/employees${qs({ start, end, limit, offset })}`)).json()) as EmployeesPage,
  examples: async () => ((await (await request("/assistant/examples")).json()) as { examples: string[] }).examples,
  forecast: async () => (await (await request("/analytics/forecast?horizon=7&history_days=90")).json()) as Forecast,
  ask: async (question: string) =>
    (await (await request("/assistant/query", { method: "POST", body: JSON.stringify({ question }) })).json()) as AssistantAnswer,
  async downloadCsv(start: string, end: string) {
    const blob = await (await request(`/reports/employees.csv${qs({ start, end })}`)).blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `attendance_${start}_${end}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  },
};
