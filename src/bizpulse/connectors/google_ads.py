"""Google Ads API connector (REST searchStream with GAQL).

Docs: https://developers.google.com/google-ads/api/rest/common/search
Auth: OAuth2 refresh token + developer token (+ manager login-customer-id).
"""

from __future__ import annotations

from datetime import date

import requests

from bizpulse.config import GoogleAdsConfig
from bizpulse.connectors.base import Connector, ExtractResult
from bizpulse.http import request_json

OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"

CAMPAIGN_QUERY = """
SELECT
  segments.date,
  campaign.id,
  campaign.name,
  campaign.advertising_channel_type,
  metrics.impressions,
  metrics.clicks,
  metrics.cost_micros,
  metrics.conversions,
  metrics.conversions_value
FROM campaign
WHERE segments.date BETWEEN '{start}' AND '{end}'
"""


class GoogleAdsConnector(Connector):
    source = "google_ads"

    def __init__(self, cfg: GoogleAdsConfig, session: requests.Session | None = None):
        self.cfg = cfg
        self.session = session or requests.Session()

    def access_token(self) -> str:
        data = request_json(
            "POST",
            OAUTH_TOKEN_URL,
            session=self.session,
            data={
                "grant_type": "refresh_token",
                "client_id": self.cfg.client_id,
                "client_secret": self.cfg.client_secret,
                "refresh_token": self.cfg.refresh_token,
            },
        )
        return data["access_token"]

    def extract(self, start: date, end: date) -> ExtractResult:
        headers = {
            "Authorization": f"Bearer {self.access_token()}",
            "developer-token": self.cfg.developer_token,
            "Content-Type": "application/json",
        }
        if self.cfg.login_customer_id:
            headers["login-customer-id"] = self.cfg.login_customer_id
        url = (
            f"https://googleads.googleapis.com/{self.cfg.api_version}/customers/"
            f"{self.cfg.customer_id}/googleAds:searchStream"
        )
        batches = request_json(
            "POST",
            url,
            session=self.session,
            headers=headers,
            json={"query": CAMPAIGN_QUERY.format(start=start.isoformat(), end=end.isoformat())},
        )
        # searchStream returns a JSON array of result batches
        return ExtractResult(self.source, start, end, pages=list(batches), api_calls=2)
