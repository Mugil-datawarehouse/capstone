-- Customer dimension: profile + lifetime metrics. One row per customer.
select
    c.customer_id,
    c.customer_name,
    c.email,
    c.city,
    c.registration_date,
    c.loyalty_score,
    l.loyalty_tier,
    l.total_spend                as lifetime_value,
    l.order_count                as completed_order_count,
    l.avg_order_value,
    l.first_purchase_date,
    l.last_purchase_date,
    l.days_since_last_purchase,
    l.total_orders_placed,
    l.cancelled_orders,
    l.returned_orders,
    (l.order_count >= 2)         as is_repeat_customer
from {{ ref('stg_customers') }}   as c
inner join {{ ref('int_customer_ltv') }} as l on l.customer_id = c.customer_id
