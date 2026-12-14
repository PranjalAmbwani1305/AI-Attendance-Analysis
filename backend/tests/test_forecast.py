import random
from datetime import date, timedelta

import pytest

from app.analytics.forecast import MIN_POINTS, forecast_rates
from app.core.errors import ValidationFailed

BASE = {0: 90.0, 1: 95.0, 2: 96.0, 3: 95.0, 4: 86.0}  # Mon..Fri seasonal pattern (synthetic)


def series(days=84, noise=1.5, seed=7, anomaly_at=None):
    rnd, start, pts = random.Random(seed), date(2026, 6, 1), []  # a Monday
    for i in range(days):
        d = start + timedelta(days=i)
        if d.weekday() > 4:
            continue  # weekly off: no rows
        v = BASE[d.weekday()] + rnd.uniform(-noise, noise)
        if anomaly_at == i:
            v = 55.0
        pts.append((d, v))
    return pts


def test_refuses_insufficient_history():
    with pytest.raises(ValidationFailed, match="at least"):
        forecast_rates(series(days=20))


def test_forecast_tracks_weekday_pattern_and_skips_weekends():
    pts = series()
    r = forecast_rates(pts, horizon=7)
    assert len(r.forecast) == 7 and all(f.date.weekday() <= 4 for f in r.forecast)
    for f in r.forecast:
        assert abs(f.expected - BASE[f.date.weekday()]) < 2.5
        assert f.low <= f.expected <= f.high <= 100


def test_backtest_beats_same_day_last_week_baseline():
    r = forecast_rates(series(days=112))
    assert r.backtest.n >= 5 and r.backtest.beats_baseline is True
    assert r.backtest.mae < r.backtest.baseline_mae and r.warnings == []


def test_unusual_day_detected_and_normal_days_not_flagged():
    pts = series(anomaly_at=50)
    r = forecast_rates(pts)
    flagged = {u.date for u in r.unusual_days}
    assert pts[[i for i, (d, _) in enumerate(pts) if d == date(2026, 6, 1) + timedelta(days=50)][0]][0] in flagged
    assert len(flagged) <= 2
    assert forecast_rates(series()).unusual_days == []


def test_flat_data_does_not_crash_or_overflow():
    r = forecast_rates([(date(2026, 6, 1) + timedelta(days=i), 100.0) for i in range(60) if (date(2026, 6, 1) + timedelta(days=i)).weekday() < 5])
    assert all(f.expected == 100.0 and f.high == 100.0 for f in r.forecast)


def test_endpoint_roles_and_insufficient_data(client, auth):
    assert client.get("/api/v1/analytics/forecast", headers=auth("emp")).status_code == 403
    r = client.get("/api/v1/analytics/forecast", headers=auth("hr"))
    assert r.status_code == 422 and "at least" in r.json()["error"]["message"]  # 5 synthetic days only
    assert client.get("/api/v1/analytics/forecast", params={"horizon": 99}, headers=auth("hr")).status_code == 422
