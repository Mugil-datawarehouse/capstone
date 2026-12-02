-- Order fact. One row per order.
--   is_cancelled / is_returned / is_completed : status flags for rate calculations (AVG(flag) = rate)
--   revenue                                   : order_total for Completed orders, else 0
--   is_repeat_purchase                        : the customer had an earlier non-cancelled order
select
    o.order_id,
    o.customer_id,
    o.order_date,
    date_trunc('month', o.order_date)::date                                   as order_month,
    o.status,
    o.order_total,
    (o.status = 'Completed')                                                  as is_completed,
    (o.status = 'Cancelled')                                                  as is_cancelled,
    (o.status = 'Returned')                                                   as is_returned,
    iff(o.status = 'Completed', o.order_total, 0)                             as revenue,
    coalesce(i.item_count, 0)                                                 as item_count,
    coalesce(i.units, 0)                                                      as units,
    coalesce(i.has_promotion, false)                                          as has_promotion,
    coalesce(sum(iff(o.status <> 'Cancelled', 1, 0)) over (
        partition by o.customer_id
        order by o.order_date, o.order_id
        rows between unbounded preceding and 1 preceding) > 0, false)         as is_repeat_purchase
from {{ ref('stg_orders') }} as o
left join (
    select order_id, count(*) as item_count, sum(quantity) as units, boolor_agg(promotion_id is not null) as has_promotion
    from {{ ref('stg_order_items') }}
    group by order_id
) as i on i.order_id = o.order_id
