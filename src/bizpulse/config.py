"""Runtime configuration.

Everything is read from environment variables (a `.env` file is loaded when
present) with an optional `config.yaml` for business settings such as monthly
targets. Secrets never live in YAML.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

# Project home: where config.yaml, .env and data/ live (the working directory by default).
ROOT = Path(os.environ.get("BIZPULSE_HOME", Path.cwd())).resolve()
PACKAGE_DIR = Path(__file__).resolve().parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_bool(name: str, default: bool = False) -> bool:
    raw = _env(name)
    if not raw:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


@dataclass
class ShopifyConfig:
    shop: str = ""  # mystore.myshopify.com
    access_token: str = ""
    api_version: str = "2026-10"

    @property
    def enabled(self) -> bool:
        return bool(self.shop and self.access_token)


@dataclass
class AmazonConfig:
    refresh_token: str = ""
    client_id: str = ""
    client_secret: str = ""
    marketplace_id: str = "A21TJRUUN4KGV"  # Amazon.in
    endpoint: str = "https://sellingpartnerapi-eu.amazon.com"  # India is served by the EU endpoint

    @property
    def enabled(self) -> bool:
        return bool(self.refresh_token and self.client_id and self.client_secret)


@dataclass
class GoogleAdsConfig:
    developer_token: str = ""
    client_id: str = ""
    client_secret: str = ""
    refresh_token: str = ""
    customer_id: str = ""
    login_customer_id: str = ""
    api_version: str = "v26"

    @property
    def enabled(self) -> bool:
        return bool(self.developer_token and self.refresh_token and self.customer_id)


@dataclass
class EmailConfig:
    host: str = ""
    port: int = 587
    username: str = ""
    password: str = ""
    sender: str = ""
    recipients: list[str] = field(default_factory=list)

    @property
    def enabled(self) -> bool:
        return bool(self.host and self.sender and self.recipients)


@dataclass
class WhatsAppConfig:
    token: str = ""
    phone_number_id: str = ""
    recipients: list[str] = field(default_factory=list)
    template_name: str = ""  # approved utility template; empty -> free-form text
    template_language: str = "en"
    api_version: str = "v23.0"

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.phone_number_id and self.recipients)


@dataclass
class Settings:
    brand_name: str = "Desi Pantry Co."
    timezone: str = "Asia/Kolkata"
    currency: str = "INR"
    database_url: str = ""
    data_dir: Path = ROOT / "data"
    demo_mode: bool = True
    demo_start: date = date(2026, 6, 1)
    demo_end: date = date(2026, 12, 20)
    lookback_days: int = 3
    report_hour: int = 8
    report_minute: int = 0
    monthly_revenue_target: dict[str, float] = field(default_factory=dict)
    amazon_fee_rate: float = 0.155  # referral + closing + fulfilment estimate
    shipping_cost_per_order: float = 62.0
    payment_fee_rate: float = 0.02
    rto_cost_per_order: float = 95.0
    anthropic_model: str = "claude-opus-5-5"
    shopify: ShopifyConfig = field(default_factory=ShopifyConfig)
    amazon: AmazonConfig = field(default_factory=AmazonConfig)
    google_ads: GoogleAdsConfig = field(default_factory=GoogleAdsConfig)
    email: EmailConfig = field(default_factory=EmailConfig)
    whatsapp: WhatsAppConfig = field(default_factory=WhatsAppConfig)

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'warehouse.db').as_posix()}"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def outbox_dir(self) -> Path:
        return self.data_dir / "outbox"

    def target_for(self, month_key: str) -> float | None:
        return self.monthly_revenue_target.get(month_key)


def _split(raw: str) -> list[str]:
    return [p.strip() for p in raw.split(",") if p.strip()]


def load_settings(config_path: Path | None = None, *, env_file: Path | None = None) -> Settings:
    _load_dotenv(env_file or ROOT / ".env")
    s = Settings()

    path = config_path or Path(_env("BIZPULSE_CONFIG", str(ROOT / "config.yaml")))
    if path.exists():
        data = yaml.safe_load(path.read_text()) or {}
        s.brand_name = data.get("brand_name", s.brand_name)
        s.timezone = data.get("timezone", s.timezone)
        s.lookback_days = int(data.get("lookback_days", s.lookback_days))
        sched = data.get("schedule", {})
        s.report_hour = int(sched.get("hour", s.report_hour))
        s.report_minute = int(sched.get("minute", s.report_minute))
        s.monthly_revenue_target = {
            str(k): float(v) for k, v in (data.get("monthly_revenue_target") or {}).items()
        }
        costs = data.get("unit_economics", {})
        s.amazon_fee_rate = float(costs.get("amazon_fee_rate", s.amazon_fee_rate))
        s.shipping_cost_per_order = float(costs.get("shipping_cost_per_order", s.shipping_cost_per_order))
        s.payment_fee_rate = float(costs.get("payment_fee_rate", s.payment_fee_rate))
        s.rto_cost_per_order = float(costs.get("rto_cost_per_order", s.rto_cost_per_order))
        demo = data.get("demo", {})
        if "start" in demo:
            s.demo_start = date.fromisoformat(str(demo["start"]))
        if "end" in demo:
            s.demo_end = date.fromisoformat(str(demo["end"]))

    s.database_url = _env("DATABASE_URL")
    if _env("BIZPULSE_DATA_DIR"):
        s.data_dir = Path(_env("BIZPULSE_DATA_DIR"))
    s.anthropic_model = _env("BIZPULSE_LLM_MODEL", s.anthropic_model)

    s.shopify = ShopifyConfig(
        shop=_env("SHOPIFY_SHOP"),
        access_token=_env("SHOPIFY_ACCESS_TOKEN"),
        api_version=_env("SHOPIFY_API_VERSION", "2026-10"),
    )
    s.amazon = AmazonConfig(
        refresh_token=_env("AMAZON_REFRESH_TOKEN"),
        client_id=_env("AMAZON_CLIENT_ID"),
        client_secret=_env("AMAZON_CLIENT_SECRET"),
        marketplace_id=_env("AMAZON_MARKETPLACE_ID", "A21TJRUUN4KGV"),
        endpoint=_env("AMAZON_SP_API_ENDPOINT", "https://sellingpartnerapi-eu.amazon.com"),
    )
    s.google_ads = GoogleAdsConfig(
        developer_token=_env("GOOGLE_ADS_DEVELOPER_TOKEN"),
        client_id=_env("GOOGLE_ADS_CLIENT_ID"),
        client_secret=_env("GOOGLE_ADS_CLIENT_SECRET"),
        refresh_token=_env("GOOGLE_ADS_REFRESH_TOKEN"),
        customer_id=_env("GOOGLE_ADS_CUSTOMER_ID").replace("-", ""),
        login_customer_id=_env("GOOGLE_ADS_LOGIN_CUSTOMER_ID").replace("-", ""),
        api_version=_env("GOOGLE_ADS_API_VERSION", "v26"),
    )
    s.email = EmailConfig(
        host=_env("SMTP_HOST"),
        port=int(_env("SMTP_PORT", "587")),
        username=_env("SMTP_USERNAME"),
        password=_env("SMTP_PASSWORD"),
        sender=_env("REPORT_EMAIL_FROM"),
        recipients=_split(_env("REPORT_EMAIL_TO")),
    )
    s.whatsapp = WhatsAppConfig(
        token=_env("WHATSAPP_TOKEN"),
        phone_number_id=_env("WHATSAPP_PHONE_NUMBER_ID"),
        recipients=_split(_env("WHATSAPP_TO")),
        template_name=_env("WHATSAPP_TEMPLATE_NAME"),
        template_language=_env("WHATSAPP_TEMPLATE_LANG", "en"),
        api_version=_env("WHATSAPP_API_VERSION", "v23.0"),
    )
    live_sources = s.shopify.enabled or s.amazon.enabled or s.google_ads.enabled
    s.demo_mode = _env_bool("BIZPULSE_DEMO", default=not live_sources)
    return s
