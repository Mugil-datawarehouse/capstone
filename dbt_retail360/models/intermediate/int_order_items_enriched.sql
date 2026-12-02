-- Order lines enriched with order status/date, product category, promotion discount and net line revenue.
-- Single place where "line revenue" is defined; reused by stock status, promotion performance and fct_order_items.
--   line_gross_amount = quantity * unit_price
--   line_net_amount   = line_gross_amount after the promotion discount (what the customer paid)
--   *_completed       = only lines on Completed orders (cancelled and returned orders earn no revenue)
select
    oi.order_item_id,
    oi.order_id,
    o.customer_id,
    oi.product_id,
    p.category                                                      as product_category,
    oi.promotion_id,
    coalesce(pr.discount_pct, 0)                                    as discount_pct,
    o.order_date,
    o.status                                                        as order_status,
    oi.quantity,
    oi.unit_price,
    oi.quantity * oi.unit_price                                     as line_gross_amount,
    round(oi.quantity * oi.unit_price * (1 - coalesce(pr.discount_pct, 0) / 100), 2)
                                                                    as line_net_amount,
    iff(o.status = 'Completed', oi.quantity, 0)                     as units_completed,
    iff(o.status = 'Completed',
        round(oi.quantity * oi.unit_price * (1 - coalesce(pr.discount_pct, 0) / 100), 2), 0)
                                                                    as revenue_completed
from {{ ref('stg_order_items') }} as oi
inner join {{ ref('stg_orders') }}  as o  on o.order_id   = oi.order_id
left  join {{ ref('stg_products') }} as p on p.product_id = oi.product_id
left  join {{ ref('stg_promotions') }} as pr on pr.promotion_id = oi.promotion_id
