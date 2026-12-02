-- Order health per customer per month.
-- Grain: customer_id x order_month (only months in which the customer placed at least one order).
-- repeat purchase flag: the customer already had an earlier order that was not cancelled before the first
-- order they placed in this month.
with orders as (

    select
        customer_id,
        date_trunc('month', order_date)::date as order_month,
        order_date,
        status
    from {{ ref('stg_orders') }}

),

first_order as (

    select customer_id, min(order_date) as first_order_date
    from orders
    where status <> 'Cancelled'
    group by customer_id

),

monthly as (

    select
        customer_id,
        order_month,
        count(*)                                   as total_orders,
        count_if(status = 'Completed')             as completed_orders,
        count_if(status = 'Cancelled')             as cancelled_orders,
        count_if(status = 'Returned')              as returned_orders,
        min(order_date)                            as first_order_in_month
    from orders
    group by customer_id, order_month

)

select
    m.customer_id,
    m.order_month,
    m.total_orders,
    m.completed_orders,
    m.cancelled_orders,
    m.returned_orders,
    round(m.cancelled_orders / m.total_orders, 4)                    as cancellation_rate,
    round(m.returned_orders  / m.total_orders, 4)                    as return_rate,
    coalesce(f.first_order_date < m.order_month, false)              as is_repeat_purchase
from monthly as m
left join first_order as f on f.customer_id = m.customer_id
