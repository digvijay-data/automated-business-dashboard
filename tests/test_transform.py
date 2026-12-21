import pytest

from bizpulse.transform import count_records, transform_amazon, transform_google_ads, transform_shopify
from tests.fixtures import AMAZON_PAGE, GOOGLE_ADS_STREAM, SHOPIFY_PAGE


def test_shopify_orders_money_and_status():
    orders, lines = transform_shopify([SHOPIFY_PAGE], "Asia/Kolkata")
    o = orders.set_index("order_id")
    paid = o.loc["gid://shopify/Order/1"]
    assert paid.order_date == "2026-07-14"  # 18:00 UTC is 23:30 IST, same business day
    assert paid.payment_method == "PREPAID"
    assert paid.gross_sales == pytest.approx(500.0)
    assert paid.gmv == pytest.approx(450.0)
    assert paid.net_revenue == pytest.approx(450.0 - 21.43)
    assert paid.units == 2

    rto = o.loc["gid://shopify/Order/2"]
    assert rto.status == "rto" and rto.is_rto == 1 and rto.payment_method == "COD"
    assert rto.net_revenue == 0 and rto.gmv == pytest.approx(1199.0)

    cancelled = o.loc["gid://shopify/Order/3"]
    assert cancelled.is_cancelled == 1 and cancelled.gmv == 0 and cancelled.net_revenue == 0

    assert len(lines) == 4
    assert lines[lines.order_id == "gid://shopify/Order/1"]["net_revenue"].sum() == pytest.approx(paid.net_revenue)


def test_shopify_order_date_uses_business_timezone():
    page = {"data": {"orders": {"pageInfo": {"hasNextPage": False}, "nodes": [dict(SHOPIFY_PAGE["data"]["orders"]["nodes"][0], createdAt="2026-07-14T19:00:00Z")]}}}
    orders, _ = transform_shopify([page], "Asia/Kolkata")
    assert orders.iloc[0].order_date == "2026-07-15"  # 00:30 IST next day


def test_amazon_orders():
    orders, lines = transform_amazon([AMAZON_PAGE], "Asia/Kolkata")
    o = orders.set_index("order_id")
    shipped = o.loc["408-1111111-2222222"]
    assert shipped.payment_method == "COD" and shipped.units == 2
    assert shipped.gmv == pytest.approx(588.0)
    assert shipped.net_revenue == pytest.approx(588.0 / 1.05)  # turmeric GST 5% included in price
    assert o.loc["408-3333333-4444444"].net_revenue == 0
    assert set(lines.sku) == {"DP-MS-004", "DP-TE-001"}


def test_google_ads_micros_and_missing_metrics():
    df = transform_google_ads(GOOGLE_ADS_STREAM)
    brand = df.set_index("campaign_id").loc["5"]
    assert brand.spend == pytest.approx(4160.5)
    assert brand.clicks == 640 and brand.conversions == pytest.approx(41.5)
    pmax = df.set_index("campaign_id").loc["6"]
    assert pmax.spend == 0 and pmax.conversions == 0


def test_count_records():
    assert count_records("shopify", [SHOPIFY_PAGE]) == 3
    assert count_records("amazon", [AMAZON_PAGE]) == 2
    assert count_records("google_ads", GOOGLE_ADS_STREAM) == 2
    with pytest.raises(ValueError):
        count_records("tiktok", [])
