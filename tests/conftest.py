from __future__ import annotations

import os
from datetime import date

import pytest

from bizpulse.config import load_settings
from bizpulse.pipeline import backfill
from bizpulse.warehouse import get_engine


def make_settings(tmp_path, db_url: str = ""):
    os.environ["BIZPULSE_DEMO"] = "1"
    s = load_settings()
    s.demo_mode = True
    s.data_dir = tmp_path
    s.database_url = db_url
    s.email.host = ""  # never send from tests
    s.whatsapp.token = ""
    return s


@pytest.fixture(scope="session")
def demo_warehouse(tmp_path_factory):
    """Full demo history (Jun to Dec 2026), built once per test session."""
    tmp = tmp_path_factory.mktemp("demo")
    s = make_settings(tmp)
    engine = get_engine(s)
    backfill(s, s.demo_start, s.demo_end, engine=engine)
    return s, engine


@pytest.fixture()
def small_warehouse(tmp_path):
    s = make_settings(tmp_path)
    engine = get_engine(s)
    backfill(s, date(2026, 7, 1), date(2026, 8, 10), engine=engine)
    return s, engine
