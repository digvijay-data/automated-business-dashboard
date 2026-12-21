"""Product catalogue (SKU master with unit cost), used for COGS and margins."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

from bizpulse.config import PACKAGE_DIR

SEED_PATH = PACKAGE_DIR / "seeds" / "products.csv"


@lru_cache(maxsize=4)
def load_products(path: Path = SEED_PATH) -> pd.DataFrame:
    df = pd.read_csv(path)
    required = {"sku", "name", "category", "price", "unit_cost", "gst_rate", "asin"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"products file is missing columns: {sorted(missing)}")
    if df["sku"].duplicated().any():
        raise ValueError("duplicate SKUs in products file")
    return df
