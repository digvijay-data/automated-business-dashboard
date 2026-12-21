"""Seasonality-aware anomaly detection on the daily business metrics.

For every metric and day the detector builds an expected value from
  * the level: median of the previous 7 days (robust to one-off spikes), and
  * a weekday factor: how this weekday compares with the 4-week median,
and scores the day on the log ratio actual / expected, scaled by the robust
spread (MAD) of the same ratio over the previous 28 days. A day is flagged when
the score is large AND the move is big enough to matter to the business.

Days inside planned events (a marketplace sale, Diwali week) are still scored,
but alerts there are marked `explained` so the morning report doesn't cry wolf.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

# metric -> (label, higher_is_good, min relative change, unit, alert_on)
# alert_on "both": any big move matters (a sales spike is worth knowing about).
# alert_on "bad": only the harmful direction (a lower RTO rate needs no alert).
METRICS: dict[str, tuple[str, bool, float, str, str]] = {
    "net_revenue": ("Net revenue", True, 0.25, "inr", "both"),
    "shopify_orders": ("Shopify orders", True, 0.30, "count", "both"),
    "amazon_revenue": ("Amazon revenue", True, 0.30, "inr", "both"),
    "ad_spend": ("Google Ads spend", False, 0.30, "inr", "both"),
    "ads_roas": ("Google Ads ROAS", True, 0.30, "ratio", "both"),
    "rto_rate": ("COD RTO rate", False, 0.40, "pct", "bad"),
    "discount_rate": ("Discount rate", False, 0.40, "pct", "bad"),
    "aov": ("Average order value", True, 0.20, "inr", "both"),
}


@dataclass(frozen=True)
class PlannedEvent:
    name: str
    start: date
    end: date

    cooldown_days: int = 3  # demand takes a few days to settle after an event

    def covers(self, d: date) -> bool:
        return self.start <= d <= self.end + timedelta(days=self.cooldown_days)


DEFAULT_EVENTS = [
    PlannedEvent("Raksha Bandhan gifting", date(2026, 8, 20), date(2026, 8, 28)),
    PlannedEvent("Amazon festive sale", date(2026, 9, 25), date(2026, 10, 4)),
    PlannedEvent("Navratri and Diwali season", date(2026, 10, 11), date(2026, 11, 13)),
]


def detect(
    daily: pd.DataFrame,
    *,
    metrics: dict[str, tuple[str, bool, float, str, str]] = METRICS,
    z_threshold: float = 3.5,  # chosen on the dev window, see evaluate.py
    history: int = 28,
    min_history: int = 21,
    events: list[PlannedEvent] = DEFAULT_EVENTS,
    days: list[date] | None = None,
) -> pd.DataFrame:
    """Return one row per flagged (day, metric)."""
    df = daily.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df = df.sort_values("date").set_index("date")
    rows = []
    for metric, (label, higher_good, min_change, unit, alert_on) in metrics.items():
        if metric not in df.columns:
            continue
        s = df[metric].astype(float).clip(lower=0) + 1e-6
        logs = np.log(s)
        level = logs.rolling(7, min_periods=5).median().shift(1)
        resid = logs - level  # log ratio vs trailing level
        dates = list(s.index)
        weekdays = np.array([d.weekday() for d in dates])
        for i, d in enumerate(dates):
            if days is not None and d not in days:
                continue
            if np.isnan(level.iloc[i]):
                continue
            lo = max(0, i - history)
            window = resid.iloc[lo:i]
            valid = window.dropna()
            if len(valid) < min_history:
                continue
            mad = 1.4826 * float(np.median(np.abs(valid - np.median(valid))))
            same = window[weekdays[lo:i] == weekdays[i]]
            wf = float(np.nanmedian(same) - np.nanmedian(window)) if len(same) >= 3 else 0.0
            wf *= 0.5  # shrink: 4 samples are noisy
            expected_log = level.iloc[i] + wf
            scale = max(mad, 0.04)
            z = (logs.iloc[i] - expected_log) / scale
            expected = float(np.exp(expected_log))
            actual = float(s.iloc[i])
            change = actual / expected - 1
            if abs(z) >= z_threshold and abs(change) >= min_change:
                bad = (change < 0) == higher_good
                if alert_on == "bad" and not bad:
                    continue
                event = next((e.name for e in events if e.covers(d)), None)
                rows.append(
                    {
                        "date": d,
                        "metric": metric,
                        "label": label,
                        "unit": unit,
                        "actual": actual,
                        "expected": expected,
                        "change": change,
                        "z": float(z),
                        "direction": "up" if change > 0 else "down",
                        "impact": "bad" if bad else "good",
                        "severity": "high" if abs(z) >= 8 or abs(change) >= 0.5 else "medium",
                        "explained_by": event,
                    }
                )
    cols = ["date", "metric", "label", "unit", "actual", "expected", "change", "z", "direction", "impact", "severity", "explained_by"]
    return pd.DataFrame(rows, columns=cols).sort_values(["date", "metric"]).reset_index(drop=True)


def detect_naive(daily: pd.DataFrame, *, threshold: float = 0.30, metrics=METRICS, events=DEFAULT_EVENTS) -> pd.DataFrame:
    """Baseline most dashboards ship: alert when a metric moves >30% vs yesterday."""
    df = daily.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df = df.sort_values("date").set_index("date")
    rows = []
    for metric in metrics:
        if metric not in df.columns:
            continue
        s = df[metric].astype(float)
        change = s / s.shift(1) - 1
        for d, c in change.items():
            if pd.notna(c) and abs(c) >= threshold:
                rows.append({"date": d, "metric": metric, "change": float(c),
                             "explained_by": next((e.name for e in events if e.covers(d)), None)})
    return pd.DataFrame(rows, columns=["date", "metric", "change", "explained_by"])
