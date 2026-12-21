"""Shopify Admin GraphQL API connector (orders with line items).

Docs: https://shopify.dev/docs/api/admin-graphql/latest/queries/orders
Auth: a custom-app Admin API access token with `read_orders` scope.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import requests

from bizpulse.config import ShopifyConfig
from bizpulse.connectors.base import Connector, ExtractResult
from bizpulse.http import request_json

ORDERS_QUERY = """
query Orders($cursor: String, $query: String!) {
  orders(first: 100, after: $cursor, query: $query, sortKey: CREATED_AT) {
    pageInfo { hasNextPage endCursor }
    nodes {
      id
      name
      createdAt
      cancelledAt
      displayFinancialStatus
      displayFulfillmentStatus
      tags
      paymentGatewayNames
      customer { id }
      shippingAddress { provinceCode }
      subtotalPriceSet { shopMoney { amount currencyCode } }
      totalDiscountsSet { shopMoney { amount } }
      totalShippingPriceSet { shopMoney { amount } }
      totalTaxSet { shopMoney { amount } }
      totalRefundedSet { shopMoney { amount } }
      totalPriceSet { shopMoney { amount } }
      lineItems(first: 50) {
        nodes {
          sku
          quantity
          originalUnitPriceSet { shopMoney { amount } }
          totalDiscountSet { shopMoney { amount } }
        }
      }
    }
  }
}
"""


def created_at_filter(start: date, end: date, tz: str) -> str:
    zone = ZoneInfo(tz)
    lo = datetime.combine(start, time.min, zone).astimezone(ZoneInfo("UTC"))
    hi = datetime.combine(end + timedelta(days=1), time.min, zone).astimezone(ZoneInfo("UTC"))
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return f"created_at:>='{lo.strftime(fmt)}' AND created_at:<'{hi.strftime(fmt)}'"


class ShopifyConnector(Connector):
    source = "shopify"

    def __init__(self, cfg: ShopifyConfig, tz: str, session: requests.Session | None = None):
        self.cfg = cfg
        self.tz = tz
        self.session = session or requests.Session()

    @property
    def url(self) -> str:
        return f"https://{self.cfg.shop}/admin/api/{self.cfg.api_version}/graphql.json"

    def extract(self, start: date, end: date) -> ExtractResult:
        result = ExtractResult(self.source, start, end)
        variables = {"cursor": None, "query": created_at_filter(start, end, self.tz)}
        while True:
            payload = request_json(
                "POST",
                self.url,
                session=self.session,
                headers={"X-Shopify-Access-Token": self.cfg.access_token, "Content-Type": "application/json"},
                json={"query": ORDERS_QUERY, "variables": variables},
            )
            result.api_calls += 1
            if payload.get("errors"):
                raise RuntimeError(f"Shopify GraphQL errors: {payload['errors']}")
            result.pages.append(payload)
            page = payload["data"]["orders"]["pageInfo"]
            if not page["hasNextPage"]:
                return result
            variables["cursor"] = page["endCursor"]
