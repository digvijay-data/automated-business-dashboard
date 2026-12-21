# BizPulse: Automated Business Dashboard + Daily Report

[![CI](https://github.com/digvijay-data/automated-business-dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/digvijay-data/automated-business-dashboard/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue)
![PostgreSQL](https://img.shields.io/badge/warehouse-PostgreSQL-336791)
![Power BI](https://img.shields.io/badge/BI-Power%20BI%20%7C%20Looker%20Studio-F2C811)
[![Live demo](https://img.shields.io/badge/demo-Streamlit-FF4B4B)](#live-demo)
![License](https://img.shields.io/badge/license-MIT-green)

**Shopify, Amazon.in and Google Ads data pulled automatically every morning into one PostgreSQL warehouse, a live dashboard on top, and a short "what happened yesterday and what needs attention" report on email and WhatsApp at 8 AM.**

Built for Indian D2C brands that sell on their own Shopify store and on Amazon and advertise on Google: COD and RTO tracking, GST-exclusive revenue, Indian number formats (₹3.70 L, ₹1.10 Cr), IST business days, festive-season aware alerts.

![Demo](docs/screenshots/demo.gif)

---

## The business problem

A typical ₹5-10 Cr/year D2C brand runs on three dashboards that don't agree:

- **Shopify** shows gross sales including GST, cancelled orders and COD parcels that will come back (RTO).
- **Amazon Seller Central** shows its own numbers in its own format, and fees come later.
- **Google Ads** reports ROAS on conversions it attributes to itself.

Every morning someone exports three CSVs into Excel to answer simple questions: *How much did we really make yesterday? Is ad spend paying back? Will we hit the monthly target? Did anything break?* That takes 30-60 minutes a day, mistakes creep in, and problems (a broken checkout, a runaway campaign, a leaked discount code) are noticed days late.

## The solution

| Step | What BizPulse does |
|---|---|
| **Extract** | Connectors for the Shopify Admin GraphQL API, Amazon SP-API Orders (2026-01-01) and Google Ads API (`searchStream`), with OAuth token refresh, pagination and retry/backoff on rate limits. Every run re-pulls the last 3 days to pick up late cancellations, refunds and RTOs. |
| **Land** | Raw API responses saved as gzip JSON per run, so any number can be traced back to the source. |
| **Transform** | One order schema for both channels: IST business dates, GST-exclusive net revenue, cancellations and RTO set to zero revenue, refunds netted, COGS from the SKU master. |
| **Load** | Idempotent: each run replaces exactly the date window it re-pulled, in one transaction. Re-running a day never double counts (tested). |
| **Model** | SQL marts (portable SQL, same on PostgreSQL and SQLite): daily business KPIs, channel, product, campaign and customer first-order tables, plus contribution margin after COGS, marketplace fees, shipping, payment fees, RTO cost and ads. |
| **Check** | 9 data quality checks per run (freshness per source, keys, revenue sanity, order-vs-line reconciliation, ad sanity, volume range). A failed check marks the run failed and the report carries a warning instead of wrong numbers. |
| **Detect** | Seasonality-aware anomaly detector on 8 KPIs, with planned events (sales, festivals) so Diwali doesn't trigger alerts. |
| **Report** | HTML email with KPI cards, 14-day chart, month-to-date vs target with forecast, channel/product/campaign tables and plain-English insights with a suggested action for each alert. A WhatsApp summary goes out through the Cloud API. Optional: Claude writes the opening paragraph from the same numbers. |
| **Serve** | Streamlit web dashboard (6 pages) for anyone, Power BI / Looker Studio on the same PostgreSQL tables (DAX measures and theme included). |
| **Schedule** | Built-in scheduler (`bizpulse schedule`), or cron, a systemd timer or GitHub Actions calling `bizpulse daily`. Docker Compose runs the whole stack. |

## Architecture

![Architecture](docs/architecture.png)

## Results

All numbers below come from the demo dataset (see [About the demo data](#about-the-demo-data)) and are reproduced by `bizpulse evaluate` and the test suite.

**Pipeline**

| Metric | Value |
|---|---|
| History loaded | 203 days (1 Jun to 20 Dec 2026) |
| Rows | 1,11,239 orders · 1,48,645 order lines · 1,218 campaign-days |
| Full backfill (generate + transform + load + marts + checks) | 24 s on a laptop-class CPU, SQLite |
| Daily incremental run (3-day window) | about 1.5 s |
| Data quality checks per run | 9, all passing on the demo |
| Morning report | 1 HTML email + 1 WhatsApp message, ready by 08:00 IST |

**Anomaly detection vs the usual "alert if it moves more than 30% day over day" rule**

8 real-world style incidents were injected into the demo data (payment gateway outage, budget typo, suppressed Amazon listings, courier strike pushing RTO up, a broken conversion tag, a viral influencer spike, a leaked discount code, a bid-strategy change that blew up spend). The z-threshold was chosen on the first window only and then frozen.

| Window | Method | Incidents caught | False-alarm days | Precision | Recall |
|---|---|---|---|---|---|
| Tuning (29 Jun to 30 Sep) | Seasonality-aware detector | 4 / 4 | 1 | 0.80 | 1.00 |
| Tuning (29 Jun to 30 Sep) | Naive ±30% day over day | 4 / 4 | 33 | 0.11 | 1.00 |
| **Held-out (1 Oct to 20 Dec)** | **Seasonality-aware detector** | **4 / 4** | **0** | **1.00** | **1.00** |
| Held-out (1 Oct to 20 Dec) | Naive ±30% day over day | 4 / 4 | 21 | 0.16 | 1.00 |

Both methods catch the incidents; the difference is noise. The naive rule would have sent 54 false alarms over the period (most during Navratri, Diwali and the Amazon sale), which is how alert emails end up ignored. The held-out window has only 4 incidents, so treat these as a sanity check, not a benchmark.

## Screenshots

| | |
|---|---|
| **Overview:** KPIs vs previous period, revenue by channel vs ad spend ![Overview](docs/screenshots/01_overview.png) | **Daily report:** the email and WhatsApp message the owner receives ![Daily report](docs/screenshots/06_daily_report.png) |
| **Channels & products:** channel economics, SKU margins, states and RTO ![Channels](docs/screenshots/03_channels_products.png) | **Marketing:** campaign spend, ROAS, CPA ![Marketing](docs/screenshots/04_marketing.png) |
| **Alerts:** flagged days with expected values, planned events marked ![Alerts](docs/screenshots/05_alerts.png) | **Pipeline health:** run history and data quality checks ![Pipeline](docs/screenshots/07_pipeline_health.png) |

<details>
<summary><b>The morning email (full)</b></summary>

![Email report](docs/screenshots/08_email_report.png)
</details>

WhatsApp message for the same day:

```
*Desi Pantry Co. | Sun 20 Dec*

Revenue: *₹3.70 L* (+16% vs last Sun)
Orders: 607 | AOV ₹696
Ad spend: ₹51,347 | MER 7.20x
Margin after ads: ₹53,756
Shopify (D2C): ₹1.82 L (49%)
Amazon.in: ₹1.87 L (51%)

*Needs attention*
⚠️ Google Ads spend ₹51,347 (+72% vs expected). Check budget and bid-strategy changes in Google Ads.

MTD ₹62.82 L = 57% of target, forecast -11%
```

## Tech stack

| Layer | Tools |
|---|---|
| Extract | Python, `requests` with retry/backoff, Shopify Admin GraphQL API, Amazon SP-API (LWA OAuth), Google Ads API REST (GAQL) |
| Warehouse | PostgreSQL 16 (production), SQLite (zero-setup demo), SQLAlchemy 2, plain SQL marts |
| Transform & analytics | pandas, NumPy, robust statistics (median/MAD) for anomaly detection |
| Reporting | Jinja2 email template (email-client safe tables, inline chart via CID), Matplotlib, SMTP, WhatsApp Cloud API, optional Claude API summary |
| Dashboards | Streamlit + Plotly; Power BI (DAX measures + theme), Looker Studio or Excel via PostgreSQL or CSV export |
| Orchestration | APScheduler, cron / systemd timer, GitHub Actions, Docker Compose |
| Quality | pytest (44 tests, SQLite and real PostgreSQL), ruff, GitHub Actions CI |

## Quick start (demo, 2 minutes)

```bash
git clone https://github.com/digvijay-data/automated-business-dashboard.git
cd automated-business-dashboard
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt && pip install -e . --no-deps

bizpulse backfill                    # builds the demo warehouse (Jun-Dec 2026)
bizpulse daily --dry-run             # runs the morning job; report lands in data/outbox/
streamlit run app/streamlit_app.py   # dashboard at http://localhost:8501
```

Other commands: `bizpulse evaluate` (detector metrics), `bizpulse report --date 2026-12-11` (report for any day), `bizpulse export` (CSV star schema for Power BI/Excel), `bizpulse schedule` (run forever, send every morning).

Open `data/outbox/2026-12-20.html` in a browser to see the email, or `2026-12-20.eml` in any mail client.

## Going live with a real store

1. `cp .env.example .env` and fill in the sources you use (any subset works). Credentials needed:
   - **Shopify:** a custom app with the `read_orders` scope (Settings > Apps > Develop apps). Orders older than 60 days also need the `read_all_orders` scope.
   - **Amazon:** a private SP-API app (Seller Central > Apps & Services > Develop apps) with LWA client id/secret and a refresh token. India uses the EU endpoint and marketplace `A21TJRUUN4KGV`.
   - **Google Ads:** a developer token, an OAuth client and a refresh token, the customer id, and the manager (MCC) id if you log in through one.
   - **Email:** any SMTP account. **WhatsApp:** a Cloud API phone number id, a permanent token and an approved utility template (business-initiated messages need one; template parameters can't contain new lines, so the template variant sends 5 one-line values).
2. Point `DATABASE_URL` at PostgreSQL (or `docker compose up -d` for Postgres + scheduler + dashboard).
3. Set targets and unit economics in `config.yaml` (monthly revenue target, Amazon fee rate, shipping and RTO cost per order).
4. `bizpulse backfill --start 2026-01-01 --end <yesterday>` once, then schedule `bizpulse daily`. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

When any live source is configured, demo mode switches off automatically (`BIZPULSE_DEMO=1` forces it back on).

## Power BI

The warehouse is a star schema in PostgreSQL, so Power BI connects to it directly. [`powerbi/`](powerbi/) has 30 DAX measures (MER, ROAS, CAC, RTO rate, MTD, week over week, month-end forecast) plus a `DimDate` table, a report theme matching the web dashboard, and a step-by-step setup and refresh guide. A `.pbix` is not committed because it would embed data and a connection string.

## Live demo

The Streamlit dashboard runs in demo mode with no secrets. To publish it: [share.streamlit.io](https://share.streamlit.io) > New app > this repo, main file `app/streamlit_app.py`, Python 3.12. The first start builds the demo warehouse (about 25 seconds). Planned URL: `automated-business-dashboard.streamlit.app`.

## Project structure

```
src/bizpulse/
  connectors/      shopify.py, amazon.py, google_ads.py (live APIs) and demo.py (simulator, same response shapes)
  transform.py     API payloads -> one order schema (IST dates, GST-exclusive revenue, RTO)
  warehouse.py     schema, idempotent loads, mart builds (PostgreSQL / SQLite)
  sql/             the marts, in plain SQL
  quality.py       data quality checks
  pipeline.py      extract -> land -> transform -> load -> marts -> checks
  anomaly.py       seasonality-aware detector + planned events
  evaluate.py      detector scoring with a tuning / held-out split
  metrics.py       numbers behind the report (KPIs, MTD pace, products, campaigns)
  narrative.py     rule-based insights + optional Claude summary
  report.py        HTML email, WhatsApp text and template params, chart
  delivery.py      SMTP + WhatsApp Cloud API, outbox for dry runs
  scheduler.py     APScheduler daily job
  cli.py           `bizpulse` command
app/streamlit_app.py   dashboard
powerbi/               DAX measures, theme, setup guide
deploy/                crontab, systemd service + timer
tests/                 44 tests incl. API-shaped fixtures and a PostgreSQL run
```

## Testing

```bash
pytest -q                                   # SQLite
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/db pytest -q   # also runs the PostgreSQL test
```

The suite covers the transforms on hand-written payloads in each vendor's response shape, connector pagination/auth/retry with a fake HTTP session, idempotent re-runs, mart reconciliation (staging = channel mart = business mart), the contribution margin formula, data quality failures, the anomaly detector on synthetic series, a quality gate on the held-out incidents, report rendering, Indian number formatting and the email/WhatsApp payloads. CI runs it on Python 3.12 and 3.13 against a PostgreSQL 16 service, then runs the demo end to end and builds the Docker image.

## About the demo data

The demo brand, **Desi Pantry Co.**, is fictional and its data is simulated, because real store data is private. The simulator is deterministic and returns responses in the same shape as the Shopify, Amazon and Google Ads APIs, so the demo exercises the same transform, load, check and report code as a live store. It includes weekday patterns, growth, Raksha Bandhan, Navratri and Diwali demand, an Amazon festive sale, about 37% COD with about 21% COD RTO, GST-inclusive prices and the 8 injected incidents above. The live connectors are tested against API-shaped fixtures, not against a real store.

Known limits: Amazon fees are estimated from a configurable rate (the Finances API is the next connector), Amazon Ads and Meta Ads spend are not ingested yet, and Amazon returns are not netted from revenue.

## Roadmap

- Amazon Finances API for exact fees and returns
- Meta Ads and Amazon Ads connectors for full blended ROAS
- BigQuery as an alternative warehouse
- Per-pincode RTO model to decide where to switch off COD

## License

MIT
