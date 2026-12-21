from datetime import date, timedelta

import numpy as np
import pandas as pd

from bizpulse.anomaly import PlannedEvent, detect


def _series(n=60, spike_at=None, factor=1.0, metric="net_revenue", seed=1):
    rng = np.random.default_rng(seed)
    days = [date(2026, 7, 1) + timedelta(days=i) for i in range(n)]
    weekday = np.array([1.0, 0.97, 0.98, 1.0, 1.04, 1.15, 1.12])
    vals = np.array([250000 * weekday[d.weekday()] * rng.lognormal(0, 0.05) for d in days])
    if spike_at is not None:
        vals[spike_at] *= factor
    return pd.DataFrame({"date": days, metric: vals})


def test_flags_a_real_drop():
    df = _series(spike_at=45, factor=0.45)
    a = detect(df)
    assert list(a["date"]) == [df["date"][45]]
    assert a.iloc[0]["direction"] == "down" and a.iloc[0]["impact"] == "bad"


def test_quiet_series_has_no_alerts():
    assert detect(_series(seed=7)).empty


def test_weekend_bump_is_not_an_alert():
    df = _series(n=70, seed=3)
    df.loc[df["date"].map(lambda d: d.weekday() >= 5), "net_revenue"] *= 1.25
    assert detect(df).empty


def test_planned_event_is_marked_explained():
    df = _series(spike_at=40, factor=2.2)
    ev = PlannedEvent("Sale", df["date"][40], df["date"][40])
    a = detect(df, events=[ev])
    assert a.iloc[0]["explained_by"] == "Sale"


def test_bad_only_metrics_ignore_good_moves():
    df = _series(spike_at=45, factor=0.3, metric="rto_rate")
    df["rto_rate"] = df["rto_rate"] / 1e6  # make it a rate
    assert detect(df).empty  # RTO rate falling is good news, no alert
    df2 = _series(spike_at=45, factor=2.5, metric="rto_rate")
    df2["rto_rate"] = df2["rto_rate"] / 1e6
    assert len(detect(df2)) == 1


def test_needs_history_before_scoring():
    df = _series(n=15, spike_at=14, factor=0.2)
    assert detect(df).empty
