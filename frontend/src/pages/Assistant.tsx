import { FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { IconSend } from "../components/icons";

type Turn = { q: string; a?: string; error?: string };

export default function Assistant() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState("");
  const [examples, setExamples] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { api.examples().then(setExamples).catch(() => undefined); }, []);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [turns]);

  async function ask(question: string) {
    const text = question.trim();
    if (text.length < 3 || busy) return;
    setBusy(true); setQ("");
    setTurns((t) => [...t, { q: text }]);
    try {
      const r = await api.ask(text);
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, a: r.answer } : x)));
    } catch (err) {
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, error: err instanceof ApiError ? err.message : "Something went wrong. Try again." } : x)));
    } finally { setBusy(false); }
  }
  const onSubmit = (e: FormEvent) => { e.preventDefault(); void ask(q); };

  return (
    <section className="panel assistant">
      <div className="thread" aria-live="polite">
        {turns.length === 0 && (
          <div className="assistant-intro">
            <h2>Ask about your attendance data</h2>
            <p>Answers come from the same figures you see on the dashboard. Nothing leaves your system.</p>
            <div className="suggest">{examples.map((e) => <button key={e} className="chip-btn" onClick={() => void ask(e)}>{e}</button>)}</div>
          </div>)}
        {turns.map((t, i) => (
          <div key={i} className="turn">
            <div className="bubble me">{t.q}</div>
            <div className={`bubble bot ${t.error ? "err" : ""}`}>{t.error ?? t.a ?? <span className="typing">Looking at the data…</span>}</div>
          </div>))}
        <div ref={end} />
      </div>
      <form className="composer" onSubmit={onSubmit}>
        <input value={q} onChange={(e) => setQ(e.target.value)} maxLength={500} placeholder="Ask a question, for example: who is late most often?" aria-label="Your question" />
        <button className="btn btn-primary" disabled={busy || q.trim().length < 3}><IconSend /> Ask</button>
      </form>
    </section>
  );
}
