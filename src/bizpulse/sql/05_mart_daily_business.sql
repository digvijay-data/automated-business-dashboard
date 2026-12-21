-- One row per day: the numbers the owner reads every morning.
-- Unit-economics rates come from config.yaml ({{name}} placeholders are filled in as numbers).
CREATE TABLE mart_daily_business AS
WITH days AS (
    SELECT date FROM mart_daily_channel
    UNION
    SELECT date FROM mart_campaign_daily
),
ch AS (
    SELECT
        date,
        SUM(orders) AS orders,
        SUM(CASE WHEN channel = 'shopify' THEN orders ELSE 0 END) AS shopify_orders,
        SUM(CASE WHEN channel = 'amazon' THEN orders ELSE 0 END) AS amazon_orders,
        SUM(units) AS units,
        SUM(gross_sales) AS gross_sales,
        SUM(discounts) AS discounts,
        SUM(gmv) AS gmv,
        SUM(refunds) AS refunds,
        SUM(net_revenue) AS net_revenue,
        SUM(CASE WHEN channel = 'shopify' THEN net_revenue ELSE 0 END) AS shopify_revenue,
        SUM(CASE WHEN channel = 'amazon' THEN net_revenue ELSE 0 END) AS amazon_revenue,
        SUM(cogs) AS cogs,
        SUM(CASE WHEN channel = 'shopify' THEN cod_orders ELSE 0 END) AS shopify_cod_orders,
        SUM(CASE WHEN channel = 'shopify' THEN rto_orders ELSE 0 END) AS shopify_rto_orders,
        SUM(CASE WHEN channel = 'shopify' THEN gross_sales ELSE 0 END) AS shopify_gross_sales,
        SUM(CASE WHEN channel = 'shopify' THEN discounts ELSE 0 END) AS shopify_discounts,
        SUM(cancelled_orders) AS cancelled_orders
    FROM mart_daily_channel
    GROUP BY date
),
ads AS (
    SELECT date, SUM(spend) AS ad_spend, SUM(clicks) AS ad_clicks,
           SUM(conversions) AS ad_conversions, SUM(conversion_value) AS ad_conversion_value
    FROM mart_campaign_daily
    GROUP BY date
),
prepaid AS (
    SELECT order_date AS date,
           SUM(CASE WHEN payment_method = 'PREPAID' AND is_cancelled = 0 THEN net_revenue ELSE 0 END) AS shopify_prepaid_revenue,
           SUM(CASE WHEN is_cancelled = 0 THEN 1 ELSE 0 END) AS shipped_orders
    FROM stg_orders
    WHERE channel = 'shopify'
    GROUP BY order_date
),
newc AS (
    SELECT first_order_date AS date, COUNT(*) AS new_customers
    FROM mart_customer_first_order
    GROUP BY first_order_date
)
SELECT
    d.date,
    COALESCE(ch.orders, 0) AS orders,
    COALESCE(ch.shopify_orders, 0) AS shopify_orders,
    COALESCE(ch.amazon_orders, 0) AS amazon_orders,
    COALESCE(ch.units, 0) AS units,
    COALESCE(ch.gross_sales, 0) AS gross_sales,
    COALESCE(ch.discounts, 0) AS discounts,
    COALESCE(ch.gmv, 0) AS gmv,
    COALESCE(ch.refunds, 0) AS refunds,
    COALESCE(ch.net_revenue, 0) AS net_revenue,
    COALESCE(ch.shopify_revenue, 0) AS shopify_revenue,
    COALESCE(ch.amazon_revenue, 0) AS amazon_revenue,
    COALESCE(ch.cogs, 0) AS cogs,
    COALESCE(ch.cancelled_orders, 0) AS cancelled_orders,
    COALESCE(ch.shopify_cod_orders, 0) AS shopify_cod_orders,
    COALESCE(ch.shopify_rto_orders, 0) AS shopify_rto_orders,
    COALESCE(ads.ad_spend, 0) AS ad_spend,
    COALESCE(ads.ad_clicks, 0) AS ad_clicks,
    COALESCE(ads.ad_conversions, 0) AS ad_conversions,
    COALESCE(ads.ad_conversion_value, 0) AS ad_conversion_value,
    COALESCE(newc.new_customers, 0) AS new_customers,
    CASE WHEN ch.orders > 0 THEN ch.gmv / ch.orders END AS aov,
    CASE WHEN ch.shopify_gross_sales > 0 THEN ch.shopify_discounts / ch.shopify_gross_sales END AS discount_rate,
    CASE WHEN ch.shopify_cod_orders > 0 THEN 1.0 * ch.shopify_rto_orders / ch.shopify_cod_orders END AS rto_rate,
    CASE WHEN ads.ad_spend > 0 THEN ads.ad_conversion_value / ads.ad_spend END AS ads_roas,
    CASE WHEN ads.ad_spend > 0 THEN ch.net_revenue / ads.ad_spend END AS mer,
    CASE WHEN newc.new_customers > 0 THEN ads.ad_spend / newc.new_customers END AS cac,
    COALESCE(ch.amazon_revenue, 0) * {{amazon_fee_rate}} AS marketplace_fees,
    COALESCE(prepaid.shipped_orders, 0) * {{shipping_cost_per_order}} AS shipping_costs,
    COALESCE(prepaid.shopify_prepaid_revenue, 0) * {{payment_fee_rate}} AS payment_fees,
    COALESCE(ch.shopify_rto_orders, 0) * {{rto_cost_per_order}} AS rto_costs,
    COALESCE(ch.net_revenue, 0)
      - COALESCE(ch.cogs, 0)
      - COALESCE(ch.amazon_revenue, 0) * {{amazon_fee_rate}}
      - COALESCE(prepaid.shipped_orders, 0) * {{shipping_cost_per_order}}
      - COALESCE(prepaid.shopify_prepaid_revenue, 0) * {{payment_fee_rate}}
      - COALESCE(ch.shopify_rto_orders, 0) * {{rto_cost_per_order}}
      - COALESCE(ads.ad_spend, 0) AS contribution_margin
FROM days d
LEFT JOIN ch ON ch.date = d.date
LEFT JOIN ads ON ads.date = d.date
LEFT JOIN prepaid ON prepaid.date = d.date
LEFT JOIN newc ON newc.date = d.date
