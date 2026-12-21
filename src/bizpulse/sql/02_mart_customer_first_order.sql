-- First purchase date per customer (D2C store only: marketplaces hide buyer identity).
CREATE TABLE mart_customer_first_order AS
SELECT customer_id, MIN(order_date) AS first_order_date, COUNT(*) AS lifetime_orders
FROM stg_orders
WHERE customer_id IS NOT NULL AND is_cancelled = 0
GROUP BY customer_id
