import { ReactNode } from "react";
import { IconAlert, IconInbox } from "./icons";

export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="var(--brand)" />
      <path d="M4.5 17h6l2.5-7 4.5 14 3-9.5 1.5 2.5h5" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Panel({ title, subtitle, actions, children, className = "" }:
  { title?: string; subtitle?: string; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`panel ${className}`}>
      {(title || actions) && (
        <header className="panel-head">
          <div><h2>{title}</h2>{subtitle && <p className="sub">{subtitle}</p>}</div>
          {actions}
        </header>
      )}
      {children}
    </section>
  );
}

export const Skeleton = ({ h = 16, w = "100%" }: { h?: number; w?: number | string }) =>
  <span className="skeleton" style={{ height: h, width: w }} aria-hidden="true" />;

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <span className="empty-icon"><IconInbox /></span>
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="notice notice-bad" role="alert">
      <IconAlert />
      <div><strong>We couldn’t load this.</strong><p>{message}</p></div>
      {onRetry && <button className="btn btn-quiet" onClick={onRetry}>Try again</button>}
    </div>
  );
}

export function RateBar({ value }: { value: number | null }) {
  const v = value == null ? 0 : Math.max(0, Math.min(100, value));
  const tone = value == null ? "" : value >= 95 ? "ok" : value >= 88 ? "mid" : "low";
  return (
    <div className="ratebar">
      <span className="num">{value == null ? "–" : `${value.toFixed(1)}%`}</span>
      <span className="ratebar-track"><span className={`ratebar-fill ${tone}`} style={{ width: `${v}%` }} /></span>
    </div>
  );
}

export const Avatar = ({ name }: { name: string }) => {
  const i = name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]!.toUpperCase()).join("") || "?";
  return <span className="avatar" aria-hidden="true">{i}</span>;
};
