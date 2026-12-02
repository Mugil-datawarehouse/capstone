-- Product dimension: catalogue + stock health. One row per product.
select
    product_id,
    product_name,
    category,
    price,
    stock_quantity,
    reorder_level,
    units_sold_30d,
    est_days_of_stock_left,
    is_low_stock,
    is_high_demand,
    stock_alert
from {{ ref('int_product_stock_status') }}
