"""Exports the star schema as CSV for Power BI / Looker Studio / Excel users
who don't connect to the database directly."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.engine import Engine

from bizpulse.warehouse import MARTS, read_table

EXPORT_TABLES = [*MARTS, "dim_product"]


def export_csv(engine: Engine, folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for name in EXPORT_TABLES:
        df = read_table(engine, name, date_cols=())
        path = folder / f"{name}.csv"
        df.to_csv(path, index=False)
        paths.append(path)
    return paths
