import { FormEvent, useState } from "react";
import { api, ApiError, setToken } from "../api";
import { Logo } from "../components/ui";

export default function Login({ onLogin }: { onLogin: (role: string, username: string) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const r = await api.login(username.trim(), password);
      setToken(r.access_token);
      onLogin(r.role, username.trim());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We can’t reach the server. Check your connection and try again.");
    } finally { setBusy(false); }
  }

  return (
    <div className="login-page">
      <aside className="login-brand">
        <div className="brand-row"><Logo size={32} /><span>Pulse</span></div>
        <div className="login-copy">
          <h1>Attendance insight your HR team can act on</h1>
          <ul>
            <li>Daily attendance and lateness, by department</li>
            <li>Unusual absence patterns flagged automatically</li>
            <li>Ask questions about your data in plain language</li>
          </ul>
        </div>
        <svg className="beat" viewBox="0 0 560 90" preserveAspectRatio="none" aria-hidden="true">
          <path pathLength={1} d="M0 52 H150 l14 -4 l14 4 H215 l12 -36 l22 70 l16 -44 l10 10 H340 l14 -5 l14 5 H560" />
        </svg>
      </aside>

      <main className="login-main">
        <form className="login-form" onSubmit={submit}>
          <h2>Sign in</h2>
          <p className="sub">Use the account your administrator created for you.</p>
          <label>Username
            <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus required maxLength={64} />
          </label>
          <label>Password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required maxLength={128} />
          </label>
          {error && <p className="field-error" role="alert">{error}</p>}
          <button className="btn btn-primary btn-block" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
          <p className="fine">Your session ends when you close this tab.</p>
        </form>
      </main>
    </div>
  );
}
