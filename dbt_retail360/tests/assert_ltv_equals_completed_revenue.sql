-- Business rule: only Completed orders earn revenue - cancelled and returned orders must have zero revenue,
-- and customer lifetime value must equal the revenue of that customer's orders.
select
    c.customer_id,
    c.lifetime_value,
    coalesce(sum(o.revenue), 0) as revenue_from_orders
from {{ ref('dim_customers') }} as c
left join {{ ref('fct_orders') }} as o on o.customer_id = c.customer_id
group by c.customer_id, c.lifetime_value
having abs(c.lifetime_value - coalesce(sum(o.revenue), 0)) > 0.01
