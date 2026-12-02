# Retail360 – Data Dictionary

All amounts are in INR. "Revenue" always means **Completed** orders only; cancelled and returned orders earn nothing.

## RAW (schema `RETAIL360.RAW`)
Loaded as-is by `SP_LOAD_RAW`. Every source column is `VARCHAR`. Four lineage columns are added to each table:
`_SOURCE_FILE`, `_SOURCE_ROW_NUMBER`, `_LOADED_AT`. Tables are append-only.

| Table | Source columns |
|---|---|
| `CUSTOMERS` | customer_id, customer_name, email, city, registration_date, loyalty_score |
| `PRODUCTS` | product_id, product_name, category, price, stock_quantity, reorder_level |
| `PROMOTIONS` | promotion_id, promotion_name, discount_pct, applicable_category, start_date, end_date |
| `ORDERS` | order_id, customer_id, order_date, status, order_total |
| `ORDER_ITEMS` | order_item_id, order_id, product_id, quantity, unit_price, promotion_id |
| `AUDIT_LOG` | audit_id, run_id, table_name, file_name, rows_loaded, rows_rejected, status (`SUCCESS`/`PARTIAL`/`FAILED`/`NO_NEW_FILES`), error_message, load_time |

### Known data-quality issues injected on purpose (and how STAGING handles them)
| Issue in the raw files | Fix in staging |
|---|---|
| Exact duplicate rows (~1% customers, ~0.3% orders, ~0.2% items) and re-sent keys across batches | `latest_record()` macro keeps the newest file / row per key |
| Status spelled `completed`, `COMPLETED`, ` Completed `, `Canceled` | `standardize_order_status()` → `Completed` / `Cancelled` / `Returned` |
| Names/emails in upper case or padded with spaces | `trim`, `initcap` / `lower` |
| Blank city (~2%) | `'Unknown'` |
| Category `electronics`, `Fashion ` | `initcap(trim())` |
| Blank `promotion_id` | `NULL` |

## STAGING (`stg_*`)
Same columns as the source with proper types (`DATE`, `NUMBER`), one row per business key.

## INTERMEDIATE (`int_*`)
| Model | Grain | Key columns |
|---|---|---|
| `int_order_items_enriched` | order item | `line_net_amount` = quantity × unit_price × (1 − discount%); `revenue_completed`, `units_completed` (0 unless the order is Completed) |
| `int_customer_ltv` | customer | `total_spend`, `order_count`, `avg_order_value`, `last_purchase_date`, `days_since_last_purchase`, `loyalty_tier` |
| `int_order_metrics` | customer × month | `total_orders`, `cancelled_orders`, `returned_orders`, `cancellation_rate`, `return_rate`, `is_repeat_purchase` |
| `int_product_stock_status` | product | `units_sold_30d`, `est_days_of_stock_left`, `is_low_stock`, `is_high_demand`, `stock_alert` |
| `int_promotion_performance` | promotion | `revenue_during/outside`, `units_during/outside`, `*_uplift_pct` |

## MARTS (`dim_*`, `fct_*`, `snap_*`)

### `dim_customers` – PK `customer_id`
| Column | Description |
|---|---|
| customer_name, email, city, registration_date | Cleaned profile |
| loyalty_score | Source loyalty score, 0–100 |
| loyalty_tier | Derived from lifetime value: **Gold** ≥ 150,000 · **Silver** ≥ 40,000 · **Bronze** below (vars in `dbt_project.yml`) |
| lifetime_value | Sum of `order_total` on Completed orders |
| completed_order_count, avg_order_value | Completed orders; LTV ÷ count |
| first_purchase_date, last_purchase_date, days_since_last_purchase | Recency, measured against the latest order date in the data (`as_of_date`) |
| total_orders_placed, cancelled_orders, returned_orders | All statuses |
| is_repeat_customer | 2 or more Completed orders |

### `dim_products` – PK `product_id`
| Column | Description |
|---|---|
| product_name, category, price | Current catalogue values |
| stock_quantity, reorder_level | From the latest batch |
| units_sold_30d | Units on Completed orders in the 30 days up to `as_of_date` |
| est_days_of_stock_left | `stock_quantity ÷ (units_sold_30d ÷ 30)`; NULL when nothing sold |
| is_low_stock | stock < reorder level **or** fewer than 7 days of stock |
| is_high_demand | 30-day units ≥ 3 × the average product |
| stock_alert | `OK` / `LOW_STOCK` / `HIGH_DEMAND` / `LOW_STOCK, HIGH_DEMAND` |

### `dim_promotions` – PK `promotion_id`
| Column | Description |
|---|---|
| promotion_name, applicable_category, discount_pct, start_date, end_date | Definition |
| window_days, baseline_days | Days of the window / of the 28-day pre-window baseline that exist in the data |
| revenue_during / units_during | Applicable-category Completed sales inside the window |
| revenue_outside / units_outside | Applicable-category Completed sales on all other days |
| avg_daily_revenue_during / _baseline | Daily average inside the window vs the 28 days before it |
| revenue_uplift_pct / units_uplift_pct | `(during ÷ baseline − 1) × 100` |

### `fct_orders` – PK `order_id`, FK `customer_id → dim_customers`
| Column | Description |
|---|---|
| order_date, order_month | Date and first day of the month |
| status | Completed / Cancelled / Returned |
| order_total | Value after discounts |
| is_completed, is_cancelled, is_returned | Flags; `AVG(flag)` is the rate |
| revenue | `order_total` if Completed else 0 |
| item_count, units, has_promotion | From the order lines |
| is_repeat_purchase | The customer had an earlier non-cancelled order |

### `fct_order_items` – PK `order_item_id`, FKs `order_id`, `customer_id`, `product_id`, `promotion_id`
| Column | Description |
|---|---|
| product_category, order_date, order_month, order_status | Denormalized for filtering |
| quantity, unit_price, discount_pct | As sold |
| line_gross_amount / line_net_amount | Before / after the promotion discount |
| units_completed, revenue_completed | Zero unless the order is Completed |
| is_promoted | `promotion_id IS NOT NULL` |

### Snapshots (SCD Type 2) – in `MARTS`
| Snapshot | Business key | Tracked columns | Added columns |
|---|---|---|---|
| `snap_customers` | customer_id | city, email, loyalty_score | dbt_scd_id, dbt_updated_at, dbt_valid_from, dbt_valid_to |
| `snap_products` | product_id | price, category | same |

The current row has `dbt_valid_to IS NULL`.

## Business definitions
| KPI | Definition |
|---|---|
| Cancellation rate | cancelled orders ÷ all orders |
| Return rate | returned orders ÷ all orders |
| AOV | revenue ÷ completed orders |
| Repeat purchase rate | share of Completed orders placed by a customer who had an earlier non-cancelled order |
| Promotion uplift | average daily value in the window ÷ average daily value in the 28 days before it − 1 |
