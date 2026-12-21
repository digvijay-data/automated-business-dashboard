from datetime import date

from bizpulse.connectors.demo import (
    INCIDENTS,
    DemoAmazonConnector,
    DemoGoogleAdsConnector,
    DemoShopifyConnector,
    simulate_shopify_day,
)
from bizpulse.transform import transform_shopify


def test_same_day_is_identical_whatever_the_window():
    one = DemoShopifyConnector().extract(date(2026, 8, 1), date(2026, 8, 1))
    many = DemoShopifyConnector().extract(date(2026, 7, 30), date(2026, 8, 2))
    ids_one = {n["id"] for p in one.pages for n in p["data"]["orders"]["nodes"]}
    ids_many = {n["id"] for p in many.pages for n in p["data"]["orders"]["nodes"]}
    assert ids_one and ids_one <= ids_many


def test_pages_are_capped_at_100_like_the_api():
    res = DemoAmazonConnector().extract(date(2026, 10, 1), date(2026, 10, 2))
    assert all(len(p["orders"]) <= 100 for p in res.pages)
    assert "nextToken" in res.pages[0]["pagination"] and "nextToken" not in res.pages[-1]["pagination"]


def test_injected_outage_shows_in_the_data():
    outage = len(simulate_shopify_day(date(2026, 7, 14)))
    normal = len(simulate_shopify_day(date(2026, 7, 7)))
    assert outage < 0.6 * normal


def test_google_ads_one_row_per_campaign_per_day():
    res = DemoGoogleAdsConnector().extract(date(2026, 9, 1), date(2026, 9, 3))
    assert res.record_count == 18


def test_cod_rto_rate_is_realistic():
    orders, _ = transform_shopify(DemoShopifyConnector().extract(date(2026, 7, 1), date(2026, 7, 10)).pages, "Asia/Kolkata")
    cod = orders[(orders.payment_method == "COD") & (orders.is_cancelled == 0)]
    assert 0.12 < cod.is_rto.mean() < 0.32
    assert 0.25 < (orders.payment_method == "COD").mean() < 0.5


def test_incidents_have_known_metrics():
    from bizpulse.anomaly import METRICS

    assert {i.metric for i in INCIDENTS} <= set(METRICS)
