"""Normalise raw API pages into tidy staging tables.

All three sources land in the same order schema so the marts can treat a
Shopify order and an Amazon order the same way.

Money conventions (Indian retail prices include GST):
  gross_sales  list price x qty, incl. GST, before discounts
  discounts    discount amount, incl. GST
  gmv          gross_sales - discounts for orders that were not cancelled
  net_revenue  GMV without GST, minus refunds, zero for cancelled and RTO orders
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from bizpulse.catalog import load_products

ORDER_COLUMNS = [
    "channel", "order_id", "order_date", "created_at", "customer_id", "state", "payment_method",
    "fulfilled_by", "status", "is_cancelled", "is_rto", "units", "gross_sales", "discounts",
    "shipping", "tax", "refunds", "gmv", "net_revenue",
]
LINE_COLUMNS = ["channel", "order_id", "order_date", "sku", "quantity", "gross_sales", "discounts", "net_revenue"]
ADS_COLUMNS = [
    "date", "campaign_id", "campaign_name", "channel_type", "impressions", "clicks", "spend",
    "conversions", "conversion_value",
]


def _amt(obj: dict | None) -> float:
    if not obj:
        return 0.0
    if "shopMoney" in obj:
        obj = obj["shopMoney"]
    return float(obj.get("amount") or 0.0)


def _local_date(ts: pd.Series, tz: str) -> pd.Series:
    return pd.to_datetime(ts, utc=True).dt.tz_convert(tz).dt.date.astype(str)


def count_records(source: str, pages: list[Any]) -> int:
    if source == "shopify":
        return sum(len(p["data"]["orders"]["nodes"]) for p in pages)
    if source == "amazon":
        return sum(len(p.get("orders", [])) for p in pages)
    if source == "google_ads":
        return sum(len(b.get("results", [])) for b in pages)
    raise ValueError(f"unknown source {source}")


def transform_shopify(pages: list[dict], tz: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    orders, lines = [], []
    for page in pages:
        for o in page["data"]["orders"]["nodes"]:
            subtotal = _amt(o.get("subtotalPriceSet"))  # after discounts, incl. GST
            discounts = _amt(o.get("totalDiscountsSet"))
            shipping = _amt(o.get("totalShippingPriceSet"))
            tax = _amt(o.get("totalTaxSet"))
            refunded = _amt(o.get("totalRefundedSet"))
            tags = [t.upper() for t in (o.get("tags") or [])]
            gateways = " ".join(o.get("paymentGatewayNames") or []).lower()
            cancelled = o.get("cancelledAt") is not None
            rto = "RTO" in tags
            fin = (o.get("displayFinancialStatus") or "").upper()
            if cancelled:
                status = "cancelled"
            elif rto:
                status = "rto"
            elif fin in {"REFUNDED", "PARTIALLY_REFUNDED"}:
                status = "refunded" if fin == "REFUNDED" else "partially_refunded"
            else:
                status = "delivered" if o.get("displayFulfillmentStatus") == "FULFILLED" else "open"
            valid = not cancelled and not rto
            ex_gst = max(subtotal - tax, 0.0)
            refund_ratio = min(refunded / (subtotal + shipping), 1.0) if (subtotal + shipping) > 0 else 0.0
            net = ex_gst * (1 - refund_ratio) if valid else 0.0
            line_nodes = o.get("lineItems", {}).get("nodes", [])
            units = sum(int(li.get("quantity") or 0) for li in line_nodes)
            orders.append(
                {
                    "channel": "shopify",
                    "order_id": o["id"],
                    "created_at": o["createdAt"],
                    "customer_id": (o.get("customer") or {}).get("id"),
                    "state": (o.get("shippingAddress") or {}).get("provinceCode"),
                    "payment_method": "COD" if "cash on delivery" in gateways or "cod" in gateways.split() else "PREPAID",
                    "fulfilled_by": "MERCHANT",
                    "status": status,
                    "is_cancelled": int(cancelled),
                    "is_rto": int(rto),
                    "units": units,
                    "gross_sales": subtotal + discounts,
                    "discounts": discounts,
                    "shipping": shipping,
                    "tax": tax,
                    "refunds": refunded,
                    "gmv": subtotal if not cancelled else 0.0,
                    "net_revenue": net,
                }
            )
            share_base = subtotal if subtotal > 0 else 1.0
            for li in line_nodes:
                qty = int(li.get("quantity") or 0)
                gross = _amt(li.get("originalUnitPriceSet")) * qty
                disc = _amt(li.get("totalDiscountSet"))
                lines.append(
                    {
                        "channel": "shopify",
                        "order_id": o["id"],
                        "created_at": o["createdAt"],
                        "sku": li.get("sku"),
                        "quantity": qty,
                        "gross_sales": gross,
                        "discounts": disc,
                        "net_revenue": net * (gross - disc) / share_base,
                    }
                )
    return _finish_orders(orders, tz), _finish_lines(lines, tz)


def transform_amazon(pages: list[dict], tz: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    gst = load_products().set_index("sku")["gst_rate"].to_dict()
    orders, lines = [], []
    for page in pages:
        for o in page.get("orders", []):
            status_raw = (o.get("fulfillment") or {}).get("fulfillmentStatus", "")
            cancelled = status_raw == "CANCELLED"
            items = o.get("orderItems") or []
            gross = 0.0
            tax = 0.0
            units = 0
            item_rows = []
            for it in items:
                qty = int(it.get("quantityOrdered") or 0)
                prod = it.get("product") or {}
                price = _amt((prod.get("price") or {}).get("unitPrice"))
                sku = prod.get("sellerSku")
                rate = float(gst.get(sku, 0.05))
                line_gross = price * qty
                line_tax = line_gross * rate / (1 + rate)
                gross += line_gross
                tax += line_tax
                units += qty
                item_rows.append((sku, qty, line_gross, line_tax))
            execs = (o.get("payment") or {}).get("paymentExecutions") or []
            cod = any((e.get("paymentMethod") or "").upper() == "COD" for e in execs)
            net = 0.0 if cancelled else gross - tax
            orders.append(
                {
                    "channel": "amazon",
                    "order_id": o["orderId"],
                    "created_at": o["createdTime"],
                    "customer_id": None,
                    "state": ((o.get("recipient") or {}).get("deliveryAddress") or {}).get("stateOrRegion"),
                    "payment_method": "COD" if cod else "PREPAID",
                    "fulfilled_by": (o.get("fulfillment") or {}).get("fulfilledBy", "AMAZON"),
                    "status": "cancelled" if cancelled else status_raw.lower(),
                    "is_cancelled": int(cancelled),
                    "is_rto": 0,
                    "units": units,
                    "gross_sales": gross,
                    "discounts": 0.0,
                    "shipping": 0.0,
                    "tax": tax,
                    "refunds": 0.0,
                    "gmv": 0.0 if cancelled else gross,
                    "net_revenue": net,
                }
            )
            for sku, qty, line_gross, line_tax in item_rows:
                lines.append(
                    {
                        "channel": "amazon",
                        "order_id": o["orderId"],
                        "created_at": o["createdTime"],
                        "sku": sku,
                        "quantity": qty,
                        "gross_sales": line_gross,
                        "discounts": 0.0,
                        "net_revenue": 0.0 if cancelled else line_gross - line_tax,
                    }
                )
    return _finish_orders(orders, tz), _finish_lines(lines, tz)


def transform_google_ads(batches: list[dict]) -> pd.DataFrame:
    rows = []
    for batch in batches:
        for r in batch.get("results", []):
            c, m, s = r.get("campaign", {}), r.get("metrics", {}), r.get("segments", {})
            rows.append(
                {
                    "date": s["date"],
                    "campaign_id": str(c.get("id")),
                    "campaign_name": c.get("name"),
                    "channel_type": c.get("advertisingChannelType"),
                    "impressions": int(m.get("impressions") or 0),
                    "clicks": int(m.get("clicks") or 0),
                    "spend": int(m.get("costMicros") or 0) / 1_000_000,
                    "conversions": float(m.get("conversions") or 0.0),
                    "conversion_value": float(m.get("conversionsValue") or 0.0),
                }
            )
    df = pd.DataFrame(rows, columns=ADS_COLUMNS)
    return df.drop_duplicates(["date", "campaign_id"], keep="last").reset_index(drop=True)


def _finish_orders(rows: list[dict], tz: str) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=ORDER_COLUMNS)
    df = pd.DataFrame(rows)
    df["order_date"] = _local_date(df["created_at"], tz)
    df = df.drop_duplicates("order_id", keep="last")
    money = ["gross_sales", "discounts", "shipping", "tax", "refunds", "gmv", "net_revenue"]
    df[money] = df[money].astype(float).round(2)
    return df[ORDER_COLUMNS].reset_index(drop=True)


def _finish_lines(rows: list[dict], tz: str) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=LINE_COLUMNS)
    df = pd.DataFrame(rows)
    df["order_date"] = _local_date(df["created_at"], tz)
    money = ["gross_sales", "discounts", "net_revenue"]
    df[money] = df[money].astype(float).round(2)
    return df[LINE_COLUMNS].reset_index(drop=True)
