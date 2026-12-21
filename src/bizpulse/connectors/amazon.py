"""Amazon Selling Partner API connector (Orders API v2026-01-01, searchOrders).

Docs: https://developer-docs.amazon.com/sp-api/docs/orders-api
Auth: Login with Amazon (LWA) refresh token -> short-lived access token.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import requests

from bizpulse.config import AmazonConfig
from bizpulse.connectors.base import Connector, ExtractResult
from bizpulse.http import request_json

LWA_TOKEN_URL = "https://api.amazon.com/auth/o2/token"
INCLUDED_DATA = "PROCEEDS,FULFILLMENT,PAYMENT,RECIPIENT"


class AmazonSPConnector(Connector):
    source = "amazon"

    def __init__(self, cfg: AmazonConfig, tz: str, session: requests.Session | None = None):
        self.cfg = cfg
        self.tz = tz
        self.session = session or requests.Session()
        self._token: str | None = None

    def access_token(self) -> str:
        if self._token is None:
            data = request_json(
                "POST",
                LWA_TOKEN_URL,
                session=self.session,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": self.cfg.refresh_token,
                    "client_id": self.cfg.client_id,
                    "client_secret": self.cfg.client_secret,
                },
            )
            self._token = data["access_token"]
        return self._token

    def extract(self, start: date, end: date) -> ExtractResult:
        zone = ZoneInfo(self.tz)
        utc = ZoneInfo("UTC")
        lo = datetime.combine(start, time.min, zone).astimezone(utc)
        hi = datetime.combine(end + timedelta(days=1), time.min, zone).astimezone(utc)
        params: dict[str, str] = {
            "marketplaceIds": self.cfg.marketplace_id,
            "createdAfter": lo.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "createdBefore": hi.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "includedData": INCLUDED_DATA,
            "maxResultsPerPage": "100",
        }
        result = ExtractResult(self.source, start, end)
        url = f"{self.cfg.endpoint}/orders/2026-01-01/orders"
        while True:
            payload = request_json(
                "GET",
                url,
                session=self.session,
                params=params,
                headers={"x-amz-access-token": self.access_token()},
                backoff=3.0,  # searchOrders has a low sustained rate limit
            )
            result.api_calls += 1
            result.pages.append(payload)
            token = (payload.get("pagination") or {}).get("nextToken")
            if not token:
                return result
            params = {"paginationToken": token, "marketplaceIds": self.cfg.marketplace_id}
