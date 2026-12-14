const pad = (n: number) => String(n).padStart(2, "0");

/** Local calendar date as YYYY-MM-DD (toISOString would shift the day for users ahead of UTC). */
export const isoLocal = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const parseIso = (s: string) => new Date(`${s}T00:00:00`);
export const addDays = (d: Date, n: number) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
export const daysBetween = (a: string, b: string) => Math.round((parseIso(b).getTime() - parseIso(a).getTime()) / 86400000) + 1;

const short = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const long = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short" });
const full = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
export const shortDate = (s: string) => short.format(parseIso(s));
export const longDate = (s: string) => long.format(parseIso(s));
export const fullDate = (s: string) => full.format(parseIso(s));

export const pct = (v: number | null | undefined, digits = 1) => (v == null ? "–" : `${v.toFixed(digits)}%`);
export const num = (v: number | null | undefined) => (v == null ? "–" : v.toLocaleString("en-IN"));
export const hours = (v: number | null | undefined) => (v == null ? "–" : `${v.toFixed(1)} h`);

export const initials = (name: string) =>
  name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]!.toUpperCase()).join("") || "?";

export const ROLE_LABEL: Record<string, string> = { admin: "Administrator", hr: "HR", manager: "Manager", employee: "Employee" };
