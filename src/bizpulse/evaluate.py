"""Measure the anomaly detector against the simulator's injected incidents.

Precision: share of unexplained alerts that land on a real incident day.
Recall: share of incidents whose own metric was flagged on that day.
"""

from __future__ import annotations

import json
from datetime import date

import pandas as pd

from bizpulse.anomaly import detect, detect_naive
from bizpulse.connectors.demo import INCIDENTS


def score(alerts: pd.DataFrame, start: date, end: date) -> dict:
    a = alerts[(alerts["date"] >= start) & (alerts["date"] <= end)]
    a = a[a["explained_by"].isna()]
    incidents = [i for i in INCIDENTS if start <= i.day <= end]
    incident_days = {i.day for i in incidents}
    flagged = {(r.date, r.metric) for r in a.itertuples()}
    alert_days = sorted({r.date for r in a.itertuples()})
    tp_days = [d for d in alert_days if d in incident_days]
    caught = [i for i in incidents if (i.day, i.metric) in flagged]
    precision = len(tp_days) / len(alert_days) if alert_days else 0.0
    recall = len(caught) / len(incidents) if incidents else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "alert_days": len(alert_days),
        "false_alarm_days": len(alert_days) - len(tp_days),
        "incidents": len(incidents),
        "caught": len(caught),
        "missed": [f"{i.day} {i.metric}" for i in incidents if (i.day, i.metric) not in flagged],
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
    }


DEV = (date(2026, 6, 29), date(2026, 9, 30))   # threshold chosen here
TEST = (date(2026, 10, 1), date(2026, 12, 20))  # reported, never tuned on
Z_GRID = [3.0, 3.5, 4.0, 4.5, 5.0]


def tune_threshold(daily: pd.DataFrame) -> tuple[float, list[dict]]:
    """Pick the z threshold with the best F1 on the dev window (ties -> stricter)."""
    grid = []
    for z in Z_GRID:
        res = score(detect(daily, z_threshold=z), *DEV)
        grid.append({"z": z, **{k: res[k] for k in ("precision", "recall", "f1", "false_alarm_days")}})
    best = max(grid, key=lambda r: (r["f1"], r["z"]))
    return best["z"], grid


def evaluate(daily: pd.DataFrame) -> dict:
    z, grid = tune_threshold(daily)
    alerts = detect(daily, z_threshold=z)
    naive = detect_naive(daily)
    return {
        "chosen_z_threshold": z,
        "dev_grid": grid,
        "dev": {"window": f"{DEV[0]} to {DEV[1]}", "detector": score(alerts, *DEV), "naive": score(naive, *DEV)},
        "test": {"window": f"{TEST[0]} to {TEST[1]}", "detector": score(alerts, *TEST), "naive": score(naive, *TEST)},
        "full": {"detector": score(alerts, DEV[0], TEST[1]), "naive": score(naive, DEV[0], TEST[1])},
    }


if __name__ == "__main__":  # pragma: no cover
    from bizpulse.config import load_settings
    from bizpulse.warehouse import get_engine, read_table

    s = load_settings()
    daily = read_table(get_engine(s), "mart_daily_business")
    print(json.dumps(evaluate(daily), indent=2, default=str))
