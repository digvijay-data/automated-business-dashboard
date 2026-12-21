from datetime import date

import pytest

from bizpulse.config import AmazonConfig, GoogleAdsConfig, ShopifyConfig
from bizpulse.connectors.amazon import AmazonSPConnector
from bizpulse.connectors.google_ads import GoogleAdsConnector
from bizpulse.connectors.shopify import ShopifyConnector, created_at_filter
from bizpulse.http import HttpError, request_json
from tests.fixtures import AMAZON_PAGE, GOOGLE_ADS_STREAM, SHOPIFY_PAGE


class FakeResponse:
    def __init__(self, status, payload, headers=None):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}
        self.text = str(payload)

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.responses.pop(0)


def test_created_at_filter_converts_ist_day_to_utc():
    q = created_at_filter(date(2026, 7, 14), date(2026, 7, 14), "Asia/Kolkata")
    assert q == "created_at:>='2026-07-13T18:30:00Z' AND created_at:<'2026-07-14T18:30:00Z'"


def test_shopify_follows_cursor_pagination():
    page1 = {"data": {"orders": {"pageInfo": {"hasNextPage": True, "endCursor": "c1"}, "nodes": []}}}
    sess = FakeSession([FakeResponse(200, page1), FakeResponse(200, SHOPIFY_PAGE)])
    conn = ShopifyConnector(ShopifyConfig("demo.myshopify.com", "shpat_x", "2026-10"), "Asia/Kolkata", session=sess)
    res = conn.extract(date(2026, 7, 14), date(2026, 7, 14))
    assert res.api_calls == 2 and res.record_count == 3
    method, url, kw = sess.calls[1]
    assert url == "https://demo.myshopify.com/admin/api/2026-10/graphql.json"
    assert kw["headers"]["X-Shopify-Access-Token"] == "shpat_x"
    assert kw["json"]["variables"]["cursor"] == "c1"


def test_shopify_graphql_errors_raise():
    sess = FakeSession([FakeResponse(200, {"errors": [{"message": "Throttled"}]})])
    conn = ShopifyConnector(ShopifyConfig("s.myshopify.com", "t"), "Asia/Kolkata", session=sess)
    with pytest.raises(RuntimeError, match="Throttled"):
        conn.extract(date(2026, 7, 14), date(2026, 7, 14))


def test_amazon_token_then_paginated_search_orders():
    first = dict(AMAZON_PAGE, pagination={"nextToken": "NEXT"})
    sess = FakeSession([
        FakeResponse(200, {"access_token": "Atza|x"}),
        FakeResponse(200, first),
        FakeResponse(200, {"orders": [], "pagination": {}}),
    ])
    conn = AmazonSPConnector(AmazonConfig("rt", "cid", "secret"), "Asia/Kolkata", session=sess)
    res = conn.extract(date(2026, 7, 14), date(2026, 7, 14))
    assert res.api_calls == 2 and res.record_count == 2
    _, url, kw = sess.calls[1]
    assert url.endswith("/orders/2026-01-01/orders")
    assert kw["params"]["createdAfter"] == "2026-07-13T18:30:00Z"
    assert kw["headers"]["x-amz-access-token"] == "Atza|x"
    assert sess.calls[2][2]["params"]["paginationToken"] == "NEXT"


def test_google_ads_search_stream_headers():
    sess = FakeSession([FakeResponse(200, {"access_token": "ya29"}), FakeResponse(200, GOOGLE_ADS_STREAM)])
    cfg = GoogleAdsConfig("dev", "cid", "sec", "rt", "1234567890", "9999999999", "v26")
    res = GoogleAdsConnector(cfg, session=sess).extract(date(2026, 7, 14), date(2026, 7, 14))
    _, url, kw = sess.calls[1]
    assert url == "https://googleads.googleapis.com/v26/customers/1234567890/googleAds:searchStream"
    assert kw["headers"]["developer-token"] == "dev" and kw["headers"]["login-customer-id"] == "9999999999"
    assert "BETWEEN '2026-07-14' AND '2026-07-14'" in kw["json"]["query"]
    assert res.record_count == 2


def test_retry_on_429_then_success():
    sleeps = []
    sess = FakeSession([FakeResponse(429, {}, {"Retry-After": "2"}), FakeResponse(503, {}), FakeResponse(200, {"ok": True})])
    assert request_json("GET", "https://x", session=sess, sleep=sleeps.append) == {"ok": True}
    assert sleeps[0] == 2.0 and len(sleeps) == 2


def test_client_error_is_not_retried():
    sess = FakeSession([FakeResponse(401, {"error": "bad token"})])
    with pytest.raises(HttpError) as exc:
        request_json("GET", "https://x", session=sess, sleep=lambda s: None)
    assert exc.value.status == 401 and len(sess.calls) == 1
