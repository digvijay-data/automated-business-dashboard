-- SKU sales per day and channel (valid orders only).
CREATE TABLE mart_product_daily AS
SELECT
    l.order_date AS date,
    l.channel,
    l.sku,
    p.name AS product_name,
    p.category,
    SUM(l.quantity) AS units,
    SUM(l.gross_sales) AS gross_sales,
    SUM(l.net_revenue) AS net_revenue,
    SUM(l.quantity * p.unit_cost) AS cogs
FROM stg_order_lines l
JOIN stg_orders o ON o.order_id = l.order_id AND o.channel = l.channel
JOIN dim_product p ON p.sku = l.sku
WHERE o.is_cancelled = 0 AND o.is_rto = 0
GROUP BY l.order_date, l.channel, l.sku, p.name, p.category
