-- Customer lifetime value and loyalty tier (one row per customer, including customers who never bought).
-- LTV = spend on Completed orders only (cancelled and returned orders are not revenue).
with completed as (

    select
        customer_id,
        count(*)                as order_count,
        sum(order_total)        as total_spend,
        min(order_date)         as first_purchase_date,
        max(order_date)         as last_purchase_date
    from {{ ref('stg_orders') }}
    where status = 'Completed'
    group by customer_id

),

all_orders as (

    select
        customer_id,
        count(*)                                  as total_orders_placed,
        count_if(status = 'Cancelled')            as cancelled_orders,
        count_if(status = 'Returned')             as returned_orders
    from {{ ref('stg_orders') }}
    group by customer_id

)

select
    c.customer_id,
    coalesce(k.total_spend, 0)                                           as total_spend,
    coalesce(k.order_count, 0)                                           as order_count,
    round(coalesce(k.total_spend / nullif(k.order_count, 0), 0), 2)      as avg_order_value,
    k.first_purchase_date,
    k.last_purchase_date,
    datediff('day', k.last_purchase_date, {{ as_of_date() }})            as days_since_last_purchase,
    {{ loyalty_tier('coalesce(k.total_spend, 0)') }}                     as loyalty_tier,
    coalesce(a.total_orders_placed, 0)                                   as total_orders_placed,
    coalesce(a.cancelled_orders, 0)                                      as cancelled_orders,
    coalesce(a.returned_orders, 0)                                       as returned_orders
from {{ ref('stg_customers') }} as c
left join completed  as k on k.customer_id = c.customer_id
left join all_orders as a on a.customer_id = c.customer_id
