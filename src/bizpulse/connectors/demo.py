"""Demo connectors: a simulated Indian D2C food brand.

The simulator returns payloads in the same shape as the real Shopify, Amazon
SP-API and Google Ads responses, so the demo exercises the exact transform,
load, quality and reporting code that production data goes through.

Data is deterministic per (seed, source, day): pulling 1 Aug on its own or as
part of a 90-day backfill gives the same orders, like a real API would.

Business patterns built in: weekday seasonality, steady growth, Raksha Bandhan,
Navratri and Diwali demand, an Amazon festive sale, high COD share with RTO
(return-to-origin) losses, GST-inclusive pricing, and a set of injected
incidents (see INCIDENTS) used to measure the anomaly detector.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import numpy as np

from bizpulse.catalog import load_products
from bizpulse.connectors.base import Connector, ExtractResult

IST = ZoneInfo("Asia/Kolkata")
UTC = ZoneInfo("UTC")
SEED = 2026
TREND_START = date(2026, 6, 1)
WEEKDAY = [0.96, 0.97, 0.98, 1.00, 1.03, 1.12, 1.10]  # Mon..Sun
HOUR_WEIGHTS = np.array(
    [1, 0.6, 0.4, 0.3, 0.3, 0.5, 1.2, 2.2, 3.0, 3.6, 4.0, 4.2,
     4.4, 4.6, 4.2, 4.0, 4.1, 4.4, 5.0, 5.8, 6.4, 6.6, 5.2, 2.8],
    dtype=float,
)
HOUR_WEIGHTS /= HOUR_WEIGHTS.sum()


@dataclass(frozen=True)
class Incident:
    day: date
    metric: str
    description: str


# Ground truth for the anomaly-detector evaluation.
INCIDENTS: list[Incident] = [
    Incident(date(2026, 7, 14), "shopify_orders", "Payment gateway outage cut Shopify checkouts for ~8 hours"),
    Incident(date(2026, 8, 9), "ad_spend", "Performance Max budget typo: daily budget 3x for one day"),
    Incident(date(2026, 9, 3), "amazon_revenue", "Top Amazon listings suppressed (compliance flag)"),
    Incident(date(2026, 9, 15), "rto_rate", "Courier partner strike: COD orders returned to origin"),
    Incident(date(2026, 11, 19), "ads_roas", "Conversion tag removed in a site release: Google Ads conversions stopped"),
    Incident(date(2026, 12, 2), "shopify_orders", "Influencer reel went viral: Shopify orders spiked"),
    Incident(date(2026, 12, 11), "discount_rate", "40% influencer code leaked to a coupon site"),
    Incident(date(2026, 12, 20), "ad_spend", "Shopping campaign switched to Maximise Clicks: spend jumped"),
]

PLANNED_EVENTS = {
    "amazon_festive_sale": (date(2026, 9, 25), date(2026, 10, 4)),
}

CAMPAIGNS = [
    # id, name, channel type, daily budget INR, CPC INR, CVR, share of attributed conversions
    (21000101, "Search | Brand", "SEARCH", 2600, 6.5, 0.085, 0.24),
    (21000102, "Search | Masala & Spices", "SEARCH", 5600, 11.0, 0.034, 0.18),
    (21000103, "Shopping | All Products", "SHOPPING", 7800, 7.8, 0.030, 0.27),
    (21000104, "PMax | Festive Gifting", "PERFORMANCE_MAX", 6400, 9.2, 0.028, 0.19),
    (21000105, "Demand Gen | Millet Snacks", "DEMAND_GEN", 3600, 5.1, 0.012, 0.08),
    (21000106, "YouTube | Brand Story", "VIDEO", 2400, 2.4, 0.004, 0.04),
]


def _rng(source: str, day: date) -> np.random.Generator:
    return np.random.default_rng([SEED, sum(map(ord, source)), day.toordinal()])


def festive_multiplier(day: date) -> float:
    m = 1.0
    if date(2026, 8, 24) <= day <= date(2026, 8, 28):  # Raksha Bandhan gifting
        m *= 1.22
    if date(2026, 10, 11) <= day <= date(2026, 10, 20):  # Navratri
        m *= 1.18
    diwali = date(2026, 11, 8)
    if date(2026, 10, 21) <= day <= diwali:
        days_to = (diwali - day).days
        m *= 1.9 - 0.035 * days_to  # ramps from ~1.3 to 1.9
    if date(2026, 11, 9) <= day <= date(2026, 11, 13):  # post-Diwali lull
        m *= 0.82
    if date(2026, 12, 20) <= day <= date(2026, 12, 31):
        m *= 1.08
    return m


def gifting_boost(day: date) -> float:
    if date(2026, 10, 15) <= day <= date(2026, 11, 8):
        return 5.0
    if date(2026, 8, 20) <= day <= date(2026, 8, 28):
        return 3.0
    if date(2026, 12, 18) <= day <= date(2026, 12, 31):
        return 2.0
    return 1.0


def trend(day: date) -> float:
    return 1.0 + 0.0021 * (day - TREND_START).days


def _incident(day: date, metric: str) -> bool:
    return any(i.day == day and i.metric == metric for i in INCIDENTS)


def _ts(day: date, rng: np.random.Generator) -> str:
    hour = int(rng.choice(24, p=HOUR_WEIGHTS))
    local = datetime.combine(day, time(hour, int(rng.integers(60)), int(rng.integers(60))), IST)
    return local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@lru_cache(maxsize=1)
def _catalog() -> dict[str, np.ndarray]:
    p = load_products()
    return {
        "sku": p["sku"].to_numpy(dtype=object),
        "name": p["name"].to_numpy(dtype=object),
        "asin": p["asin"].to_numpy(dtype=object),
        "category": p["category"].to_numpy(dtype=object),
        "price": p["price"].to_numpy(dtype=float),
        "gst": p["gst_rate"].to_numpy(dtype=float),
        "popularity": p["popularity"].to_numpy(dtype=float),
    }


def _sku_weights(day: date) -> np.ndarray:
    cat = _catalog()
    w = cat["popularity"].copy()
    w[cat["category"] == "Gift Boxes"] *= gifting_boost(day)
    return w / w.sum()


def _money(x: float) -> dict:
    return {"shopMoney": {"amount": f"{x:.2f}", "currencyCode": "INR"}}


def shopify_expected_orders(day: date) -> float:
    lam = 165 * trend(day) * WEEKDAY[day.weekday()] * festive_multiplier(day)
    if _incident(day, "shopify_orders"):
        lam *= 0.42 if day.month == 7 else 2.3
    return lam


def simulate_shopify_day(day: date) -> list[dict]:
    rng = _rng("shopify", day)
    cat = _catalog()
    weights = _sku_weights(day)
    n = int(rng.poisson(shopify_expected_orders(day) * rng.lognormal(0, 0.07)))
    pool = 4000 + 140 * max((day - TREND_START).days, 0)
    rto_cod = 0.55 if _incident(day, "rto_rate") else 0.21
    leak = _incident(day, "discount_rate")
    festive = festive_multiplier(day) > 1.15
    nodes = []
    for i in range(n):
        k = int(rng.choice([1, 2, 3], p=[0.58, 0.29, 0.13]))
        idx = rng.choice(len(weights), size=k, replace=False, p=weights)
        qty = rng.choice([1, 2, 3], size=k, p=[0.82, 0.15, 0.03])
        prices = cat["price"][idx]
        gst = cat["gst"][idx]
        line_gross = prices * qty
        subtotal = float(line_gross.sum())
        if leak and rng.random() < 0.62:
            disc_rate = 0.40
        elif rng.random() < 0.52:
            disc_rate = 0.15 if festive else 0.10
        else:
            disc_rate = 0.0
        line_disc = np.round(line_gross * disc_rate, 2)
        discount = float(line_disc.sum())
        net = subtotal - discount
        shipping = 0.0 if net >= 499 else 49.0
        tax = float(np.sum((line_gross - line_disc) * gst / (1 + gst)))
        cod = rng.random() < 0.37
        cancelled = rng.random() < 0.025
        rto = (not cancelled) and rng.random() < (rto_cod if cod else 0.03)
        refunded = 0.0
        if not cancelled and not rto and not cod and rng.random() < 0.02:
            refunded = net + shipping
        if cancelled or rto:
            fin = "VOIDED" if cod else "REFUNDED"
            refunded = 0.0 if cod else net + shipping
        elif refunded:
            fin = "REFUNDED"
        else:
            fin = "PENDING" if cod and (rng.random() < 0.15) else "PAID"
        if rng.random() < 0.68:
            cust = 10_000_000 + day.toordinal() * 1000 + i
        else:
            cust = 1_000_000 + int(rng.integers(pool))
        nodes.append(
            {
                "id": f"gid://shopify/Order/{day.toordinal()}{i:04d}",
                "name": f"#DP{day.strftime('%y%m%d')}{i:03d}",
                "createdAt": _ts(day, rng),
                "cancelledAt": _ts(day, rng) if cancelled else None,
                "displayFinancialStatus": fin,
                "displayFulfillmentStatus": "UNFULFILLED" if cancelled else "FULFILLED",
                "tags": ["RTO"] if rto else [],
                "paymentGatewayNames": ["Cash on Delivery (COD)"] if cod else ["Razorpay Secure"],
                "customer": {"id": f"gid://shopify/Customer/{cust}"},
                "shippingAddress": {"provinceCode": str(rng.choice(STATES, p=STATE_WEIGHTS))},
                "subtotalPriceSet": _money(net),
                "totalDiscountsSet": _money(discount),
                "totalShippingPriceSet": _money(shipping),
                "totalTaxSet": _money(tax),
                "totalRefundedSet": _money(refunded),
                "totalPriceSet": _money(net + shipping),
                "lineItems": {
                    "nodes": [
                        {
                            "sku": str(cat["sku"][j]),
                            "quantity": int(q),
                            "originalUnitPriceSet": _money(float(p)),
                            "totalDiscountSet": _money(float(d)),
                        }
                        for j, q, p, d in zip(idx, qty, prices, line_disc)
                    ]
                },
            }
        )
    return nodes


STATES = ["MH", "KA", "DL", "TG", "TN", "UP", "GJ", "WB", "HR", "RJ", "KL", "MP"]
STATE_WEIGHTS = np.array([0.19, 0.14, 0.13, 0.09, 0.08, 0.08, 0.07, 0.06, 0.05, 0.04, 0.04, 0.03])
STATE_WEIGHTS = STATE_WEIGHTS / STATE_WEIGHTS.sum()


def amazon_expected_orders(day: date) -> float:
    lam = 235 * trend(day) * WEEKDAY[day.weekday()] * festive_multiplier(day)
    lo, hi = PLANNED_EVENTS["amazon_festive_sale"]
    if lo <= day <= hi:
        lam *= 2.0
    if _incident(day, "amazon_revenue"):
        lam *= 0.48
    return lam


def simulate_amazon_day(day: date, as_of: date | None = None) -> list[dict]:
    rng = _rng("amazon", day)
    cat = _catalog()
    weights = _sku_weights(day)
    n = int(rng.poisson(amazon_expected_orders(day) * rng.lognormal(0, 0.07)))
    age = ((as_of or day + timedelta(days=30)) - day).days
    orders = []
    for i in range(n):
        k = int(rng.choice([1, 2], p=[0.81, 0.19]))
        idx = rng.choice(len(weights), size=k, replace=False, p=weights)
        qty = rng.choice([1, 2], size=k, p=[0.86, 0.14])
        prices = np.round(cat["price"][idx] * 0.95, 0)
        total = float(np.sum(prices * qty))
        cod = rng.random() < 0.28
        if rng.random() < 0.03:
            status = "CANCELLED"
        elif age <= 1:
            status = "UNSHIPPED" if rng.random() < 0.6 else "PENDING"
        else:
            status = "SHIPPED"
        created = _ts(day, rng)
        orders.append(
            {
                "orderId": f"408-{day.toordinal():07d}-{i:07d}",
                "createdTime": created,
                "lastUpdatedTime": created,
                "salesChannel": {"channelName": "AMAZON", "marketplaceId": "A21TJRUUN4KGV", "marketplaceName": "Amazon.in"},
                "fulfillment": {
                    "fulfillmentStatus": status,
                    "fulfilledBy": "AMAZON" if rng.random() < 0.7 else "MERCHANT",
                },
                "payment": {
                    "paymentExecutions": [
                        {"paymentMethod": "COD" if cod else "Other", "paymentAmount": {"amount": f"{total:.2f}", "currencyCode": "INR"}}
                    ]
                },
                "proceeds": {"grandTotal": {"amount": f"{total:.2f}", "currencyCode": "INR"}},
                "recipient": {"deliveryAddress": {"stateOrRegion": str(rng.choice(STATES, p=STATE_WEIGHTS))}},
                "orderItems": [
                    {
                        "orderItemId": f"{day.toordinal()}{i:05d}{n_}",
                        "quantityOrdered": int(q),
                        "product": {
                            "asin": str(cat["asin"][j]),
                            "sellerSku": str(cat["sku"][j]),
                            "title": str(cat["name"][j]),
                            "price": {"unitPrice": {"amount": f"{p:.2f}", "currencyCode": "INR"}},
                        },
                    }
                    for n_, (j, q, p) in enumerate(zip(idx, qty, prices))
                ],
            }
        )
    return orders


def simulate_google_ads_day(day: date) -> list[dict]:
    rng = _rng("google_ads", day)
    fest = festive_multiplier(day)
    # conversions Google attributes to itself track Shopify demand
    attributed = shopify_expected_orders(day) * 0.62 * rng.lognormal(0, 0.06)
    if _incident(day, "ads_roas"):
        attributed *= 0.08
    rows = []
    for cid, name, ctype, budget, cpc, _cvr, share in CAMPAIGNS:
        spend_mult = min(1.0, 0.82 + 0.1 * rng.random()) * (1.0 + 0.55 * (fest - 1.0))
        if "Festive" in name:
            spend_mult *= 1.0 + 1.2 * (gifting_boost(day) - 1) / 4
        spend = budget * spend_mult * trend(day) ** 0.5
        if _incident(day, "ad_spend") and ((day.month == 8 and "PMax" in name) or (day.month == 12 and "Shopping" in name)):
            spend *= 3.0
        clicks = max(int(spend / (cpc * rng.lognormal(0, 0.05))), 0)
        impressions = int(clicks / max(0.004, (0.06 if ctype == "SEARCH" else 0.012) * rng.lognormal(0, 0.1)))
        conversions = round(attributed * share * rng.lognormal(0, 0.12), 2)
        conversions = min(conversions, float(clicks))
        value = round(conversions * 640 * rng.lognormal(0, 0.05), 2)
        rows.append(
            {
                "campaign": {
                    "resourceName": f"customers/1234567890/campaigns/{cid}",
                    "id": str(cid),
                    "name": name,
                    "advertisingChannelType": ctype,
                },
                "metrics": {
                    "impressions": str(impressions),
                    "clicks": str(clicks),
                    "costMicros": str(int(round(spend, 2) * 1_000_000)),
                    "conversions": conversions,
                    "conversionsValue": value,
                },
                "segments": {"date": day.isoformat()},
            }
        )
    return rows


def _days(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


class DemoShopifyConnector(Connector):
    source = "shopify"

    def extract(self, start: date, end: date) -> ExtractResult:
        nodes = [n for d in _days(start, end) for n in simulate_shopify_day(d)]
        pages = []
        for p in range(0, max(len(nodes), 1), 100):
            chunk = nodes[p : p + 100]
            pages.append(
                {
                    "data": {
                        "orders": {
                            "pageInfo": {"hasNextPage": p + 100 < len(nodes), "endCursor": f"cursor-{p + 100}"},
                            "nodes": chunk,
                        }
                    }
                }
            )
        return ExtractResult(self.source, start, end, pages=pages, api_calls=len(pages))


class DemoAmazonConnector(Connector):
    source = "amazon"

    def __init__(self, as_of: date | None = None):
        self.as_of = as_of

    def extract(self, start: date, end: date) -> ExtractResult:
        orders = [o for d in _days(start, end) for o in simulate_amazon_day(d, self.as_of)]
        pages = []
        for p in range(0, max(len(orders), 1), 100):
            page = {"orders": orders[p : p + 100], "pagination": {}}
            if p + 100 < len(orders):
                page["pagination"]["nextToken"] = f"token-{p + 100}"
            pages.append(page)
        return ExtractResult(self.source, start, end, pages=pages, api_calls=len(pages))


class DemoGoogleAdsConnector(Connector):
    source = "google_ads"

    def extract(self, start: date, end: date) -> ExtractResult:
        batches = [
            {"results": simulate_google_ads_day(d), "fieldMask": "segments.date,campaign.id,metrics.cost_micros", "requestId": f"demo-{d.isoformat()}"}
            for d in _days(start, end)
        ]
        return ExtractResult(self.source, start, end, pages=batches, api_calls=1)
