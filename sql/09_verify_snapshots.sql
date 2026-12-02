-- =====================================================================================
-- 09_verify_snapshots.sql
-- Refresh simulation check: prove the snapshots captured the batch-2 changes.
-- Run as ROLE_RETAIL_ENGINEER AFTER:  load batch 2  ->  dbt build   (see README, section "Refresh simulation").
-- Expected (seed 42): ~17 customer city changes, 8 email changes, ~60 loyalty-score changes,
--                     ~11 product price changes, 2 product category changes.
-- =====================================================================================
USE ROLE ROLE_RETAIL_ENGINEER;
USE WAREHOUSE WH_RETAIL360;
USE SCHEMA RETAIL360.MARTS;

-- 1. Versions per table: closed (superseded) vs current
SELECT 'snap_customers' AS snapshot, COUNT(*) AS versions, COUNT_IF(dbt_valid_to IS NULL) AS current_rows,
       COUNT_IF(dbt_valid_to IS NOT NULL) AS superseded_rows FROM snap_customers
UNION ALL
SELECT 'snap_products', COUNT(*), COUNT_IF(dbt_valid_to IS NULL), COUNT_IF(dbt_valid_to IS NOT NULL) FROM snap_products;

-- 2. Customers whose attributes changed: old vs new version side by side
WITH v AS (
    SELECT customer_id, city, email, loyalty_score, dbt_valid_from, dbt_valid_to,
           ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY dbt_valid_from) AS version_no,
           COUNT(*)     OVER (PARTITION BY customer_id) AS versions
    FROM snap_customers
)
SELECT o.customer_id,
       o.city          AS old_city,          n.city          AS new_city,
       o.email         AS old_email,         n.email         AS new_email,
       o.loyalty_score AS old_loyalty_score, n.loyalty_score AS new_loyalty_score,
       n.dbt_valid_from AS changed_at
FROM v o JOIN v n ON n.customer_id = o.customer_id AND n.version_no = o.version_no + 1
WHERE o.versions > 1
ORDER BY n.dbt_valid_from DESC, o.customer_id
LIMIT 50;

-- 3. Products whose price or category changed
WITH v AS (
    SELECT product_id, product_name, category, price, dbt_valid_from,
           ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY dbt_valid_from) AS version_no
    FROM snap_products
)
SELECT o.product_id, o.product_name,
       o.price    AS old_price,    n.price    AS new_price,
       o.category AS old_category, n.category AS new_category,
       n.dbt_valid_from AS changed_at
FROM v o JOIN v n ON n.product_id = o.product_id AND n.version_no = o.version_no + 1
ORDER BY o.product_id;

-- 4. What did a customer look like on a given date? (point-in-time lookup with SCD2)
-- SELECT * FROM snap_customers
-- WHERE customer_id = 'CUST00064'
--   AND '2025-10-15'::TIMESTAMP_NTZ >= dbt_valid_from
--   AND '2025-10-15'::TIMESTAMP_NTZ <  COALESCE(dbt_valid_to, '9999-12-31'::TIMESTAMP_NTZ);

-- 5. Batch-2 effect on the marts
SELECT MAX(order_date) AS latest_order_date, COUNT(*) AS orders, SUM(revenue) AS revenue FROM fct_orders;
SELECT status, COUNT(*) FROM fct_orders WHERE order_date < '2025-10-01' GROUP BY status;     -- restated returns show up here

-- 6. Time Travel on a mart: yesterday's view of the same KPI
-- SELECT COUNT(*), SUM(revenue) FROM fct_orders AT (OFFSET => -3600);
