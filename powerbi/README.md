# Power BI setup

The warehouse is a plain PostgreSQL star schema, so Power BI (or Looker Studio,
Metabase, Excel) connects to it directly. This folder has everything needed to
build the report in about 15 minutes:

| File | What it is |
|---|---|
| `measures.dax` | 30 DAX measures: revenue, AOV, MER, ROAS, CAC, RTO rate, MTD, week-over-week, month-end forecast, plus a `DimDate` table |
| `bizpulse-theme.json` | Report theme with the same colours as the web dashboard (View > Themes > Browse for themes) |

A `.pbix` file is not committed: it would embed a copy of the data and a
connection string. The steps below rebuild it from the live database.

## 1. Connect

**Live database (recommended):** Home > Get data > PostgreSQL database.
Server `your-host:5432`, database `bizpulse`, mode **Import**. Use a read-only
user, for example:

```sql
CREATE ROLE powerbi LOGIN PASSWORD '...';
GRANT CONNECT ON DATABASE bizpulse TO powerbi;
GRANT USAGE ON SCHEMA public TO powerbi;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO powerbi;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO powerbi;
```

Select `mart_daily_business`, `mart_daily_channel`, `mart_product_daily`,
`mart_campaign_daily` and `dim_product`.

**No database access (demo or client without Postgres):** run
`bizpulse export --out data/export` and use Get data > Text/CSV on the files.

## 2. Model

1. Modeling > New table, paste `DimDate` from `measures.dax`. Mark it as a date table on `Date`.
2. Relationships (single direction, one to many):
   - `DimDate[Date]` -> `mart_daily_business[date]`, `mart_daily_channel[date]`, `mart_product_daily[date]`, `mart_campaign_daily[date]`
   - `dim_product[sku]` -> `mart_product_daily[sku]`
3. Paste the measures into a `Measures` table.

## 3. Suggested pages

| Page | Visuals |
|---|---|
| Overview | Cards: Net Revenue, Orders, AOV, Contribution Margin, MER, Blended CAC. Stacked column: Shopify Revenue + Amazon Revenue by DimDate[Date], line: Ad Spend. Gauge: Net Revenue MTD vs target |
| Products | Matrix: dim_product category > name with Net Revenue, units, Gross Margin %. Treemap by category |
| Marketing | Table: campaign_name with spend, Campaign ROAS, Campaign CPA. Line: Campaign ROAS by date |
| Operations | Line: COD RTO Rate and Discount Rate. Column: Cancellation Rate by week |

## 4. Scheduled refresh

Publish to the Power BI Service and schedule a refresh 30 minutes after the
pipeline's morning run (default pipeline time is 08:00 IST, so refresh at
08:30). A cloud database needs no gateway; an on-premise one needs the
on-premises data gateway.
