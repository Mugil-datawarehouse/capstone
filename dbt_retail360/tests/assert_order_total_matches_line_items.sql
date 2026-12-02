-- Business rule: an order's total must equal the sum of its line amounts (after promotion discounts).
-- Returns the orders that break the rule (test passes when 0 rows are returned). Tolerance: 1 rupee for rounding.
select
    o.order_id,
    o.order_total,
    sum(i.line_net_amount) as items_total
from {{ ref('fct_orders') }} as o
inner join {{ ref('fct_order_items') }} as i on i.order_id = o.order_id
group by o.order_id, o.order_total
having abs(o.order_total - sum(i.line_net_amount)) > 1
