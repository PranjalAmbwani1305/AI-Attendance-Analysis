"""Attendance-rate forecasting and unusual-day detection.

Method (deliberately simple, explainable, dependency-free):
  * Weekday-seasonal weighted mean: each weekday's expected rate is a recency-weighted
    mean of past rates for that weekday (half-life 28 days).
  * Robust fit: outlier days are excluded from the baseline so they neither bias the
    forecast nor make normal days look unusual.
  * Uncertainty: 80% interval = expected +/- 1.28 x weighted residual std (floored).
  * Unusual days: robust z-score (median/MAD of residuals) above 3.5 and >= 2 points off.
  * HONESTY GUARDS: refuses with < MIN_POINTS days of history; every response carries a
    rolling-origin backtest (MAE vs a same-day-last-week baseline) so users can see whether
    the model is actually better than the trivial approach. It never claims more than that.
Works on aggregates only - no employee-level data, nothing is sent to an external model.
"""
import statistics
from datetime import date, timedelta
from typing import List, Optional, Tuple

from pydantic import BaseModel

from app.core.errors import ValidationFailed

MIN_POINTS = 28
HALF_LIFE_DAYS = 28.0
Z80 = 1.2816
Point = Tuple[date, float]


class ForecastDay(BaseModel):
    date: date
    expected: float
    low: float
    high: float


class UnusualDay(BaseModel):
    date: date
    actual: float
    expected: float


class Backtest(BaseModel):
    n: int
    mae: Optional[float]
    baseline_mae: Optional[float]
    beats_baseline: Optional[bool]


class ForecastResult(BaseModel):
    method: str = "weekday-seasonal weighted mean (robust)"
    history_points: int
    forecast: List[ForecastDay]
    unusual_days: List[UnusualDay]
    backtest: Backtest
    warnings: List[str] = []


def _weights(pts: List[Point]) -> dict:
    last = max(d for d, _ in pts)
    return {d: 0.5 ** ((last - d).days / HALF_LIFE_DAYS) for d, _ in pts}


def _fit(pts: List[Point]):
    w = _weights(pts)
    by_wd: dict = {}
    for d, v in pts:
        by_wd.setdefault(d.weekday(), []).append((v, w[d]))
    mean = {wd: sum(v * wt for v, wt in xs) / sum(wt for _, wt in xs) for wd, xs in by_wd.items()}
    count = {wd: len(xs) for wd, xs in by_wd.items()}
    resid = [(d, v - mean[d.weekday()], w[d]) for d, v in pts]
    tw = sum(wt for _, _, wt in resid)
    sigma = max((sum(wt * r * r for _, r, wt in resid) / tw) ** 0.5, 0.5)
    return mean, count, sigma, resid


def _outliers(resid) -> set:
    r = [x for _, x, _ in resid]
    med = statistics.median(r)
    mad = statistics.median(abs(x - med) for x in r) or 1e-9
    return {d for d, x, _ in resid if abs(0.6745 * (x - med) / mad) > 3.5 and abs(x) >= 2.0}


def _robust_fit(pts: List[Point]):
    """Two-pass fit: an outlier day must not drag its weekday's mean."""
    mean, count, sigma, resid = _fit(pts)
    bad = _outliers(resid)
    if bad and len(pts) - len(bad) >= MIN_POINTS // 2:
        clean = [p for p in pts if p[0] not in bad]
        c_mean, c_count, sigma, _ = _fit(clean)
        mean = {**mean, **c_mean}
        count = {**count, **c_count}
        w = _weights(pts)
        resid = [(d, v - mean[d.weekday()], w[d]) for d, v in pts]
    return mean, count, sigma, resid


def _clip(x: float) -> float:
    return round(min(100.0, max(0.0, x)), 2)


def forecast_rates(points: List[Point], horizon: int = 7) -> ForecastResult:
    pts = sorted((d, float(v)) for d, v in points if v is not None)
    if len(pts) < MIN_POINTS:
        raise ValidationFailed(f"at least {MIN_POINTS} days of attendance history are required to forecast "
                               f"(found {len(pts)})")
    mean, count, sigma, resid = _robust_fit(pts)
    last = pts[-1][0]
    out, d = [], last
    while len(out) < horizon and (d - last).days < horizon * 3:  # skip weekdays with no history (weekly offs)
        d += timedelta(days=1)
        wd = d.weekday()
        if count.get(wd, 0) >= 3:
            e = mean[wd]
            out.append(ForecastDay(date=d, expected=_clip(e), low=_clip(e - Z80 * sigma), high=_clip(e + Z80 * sigma)))

    flagged = _outliers(resid)
    unusual = [UnusualDay(date=dd, actual=round(v, 2), expected=round(v - rr, 2))
               for (dd, v), (_, rr, _) in zip(pts, resid) if dd in flagged]

    maes, bases = [], []
    lookup = dict(pts)
    for i in range(max(len(pts) - 14, 14), len(pts)):
        m, c, _, _ = _robust_fit(pts[:i])
        day, actual = pts[i]
        prev = lookup.get(day - timedelta(days=7))
        if c.get(day.weekday(), 0) >= 2 and prev is not None:
            maes.append(abs(m[day.weekday()] - actual))
            bases.append(abs(prev - actual))
    bt = Backtest(n=len(maes), mae=round(sum(maes) / len(maes), 2) if maes else None,
                  baseline_mae=round(sum(bases) / len(bases), 2) if bases else None, beats_baseline=None)
    if maes:
        bt.beats_baseline = bt.mae < bt.baseline_mae
    warns = []
    if bt.n < 5:
        warns.append("too little data to backtest reliably")
    elif bt.beats_baseline is False:
        warns.append("model does not beat the same-day-last-week baseline on recent data; treat the forecast with caution")
    return ForecastResult(history_points=len(pts), forecast=out, unusual_days=unusual, backtest=bt, warnings=warns)
