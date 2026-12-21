"""Small HTTP helper with retries, exponential backoff and Retry-After support."""

from __future__ import annotations

import logging
import time
from typing import Any

import requests

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}


class HttpError(RuntimeError):
    def __init__(self, status: int, body: str, url: str):
        super().__init__(f"HTTP {status} from {url}: {body[:300]}")
        self.status = status
        self.body = body


def request_json(
    method: str,
    url: str,
    *,
    session: requests.Session | None = None,
    max_retries: int = 5,
    backoff: float = 1.5,
    timeout: float = 60.0,
    sleep=time.sleep,
    **kwargs: Any,
) -> Any:
    sess = session or requests.Session()
    attempt = 0
    while True:
        attempt += 1
        try:
            resp = sess.request(method, url, timeout=timeout, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as exc:
            if attempt > max_retries:
                raise
            wait = backoff ** attempt
            log.warning("network error on %s (%s); retry %d in %.1fs", url, exc, attempt, wait)
            sleep(wait)
            continue
        if resp.status_code in RETRY_STATUS and attempt <= max_retries:
            retry_after = resp.headers.get("Retry-After")
            wait = float(retry_after) if retry_after and retry_after.replace(".", "").isdigit() else backoff ** attempt
            log.warning("HTTP %s on %s; retry %d in %.1fs", resp.status_code, url, attempt, wait)
            sleep(wait)
            continue
        if resp.status_code >= 400:
            raise HttpError(resp.status_code, resp.text, url)
        return resp.json()
