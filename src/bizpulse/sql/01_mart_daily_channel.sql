-- One row per day per sales channel.
CREATE TABLE mart_daily_channel AS
WITH line_cogs AS (
    SELECT l.channel, l.order_date, SUM(l.quantity * p.unit_cost) AS cogs
    FROM stg_order_lines l
    JOIN stg_orders o ON o.order_id = l.order_id AND o.channel = l.channel
    JOIN dim_product p ON p.sku = l.sku
    WHERE o.is_cancelled = 0 AND o.is_rto = 0
    GROUP BY l.channel, l.order_date
)
SELECT
    o.order_date AS date,
    o.channel,
    SUM(CASE WHEN o.is_cancelled = 0 THEN 1 ELSE 0 END) AS orders,
    SUM(o.is_cancelled) AS cancelled_orders,
    SUM(o.is_rto) AS rto_orders,
    SUM(CASE WHEN o.payment_method = 'COD' AND o.is_cancelled = 0 THEN 1 ELSE 0 END) AS cod_orders,
    SUM(CASE WHEN o.is_cancelled = 0 THEN o.units ELSE 0 END) AS units,
    SUM(CASE WHEN o.is_cancelled = 0 THEN o.gross_sales ELSE 0 END) AS gross_sales,
    SUM(CASE WHEN o.is_cancelled = 0 THEN o.discounts ELSE 0 END) AS discounts,
    SUM(o.gmv) AS gmv,
    SUM(o.refunds) AS refunds,
    SUM(o.net_revenue) AS net_revenue,
    COALESCE(MAX(c.cogs), 0) AS cogs
FROM stg_orders o
LEFT JOIN line_cogs c ON c.channel = o.channel AND c.order_date = o.order_date
GROUP BY o.order_date, o.channel
