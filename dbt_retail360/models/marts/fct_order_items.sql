-- Order-line fact. One row per order item, denormalized with the keys dashboards filter on.
select
    order_item_id,
    order_id,
    customer_id,
    product_id,
    promotion_id,
    product_category,
    order_date,
    date_trunc('month', order_date)::date as order_month,
    order_status,
    quantity,
    unit_price,
    discount_pct,
    line_gross_amount,
    line_net_amount,
    units_completed,
    revenue_completed,
    (promotion_id is not null)            as is_promoted
from {{ ref('int_order_items_enriched') }}
