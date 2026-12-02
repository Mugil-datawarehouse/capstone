-- Business rule: a promotion may only be applied to a line when the order date is inside the promotion window.
-- (Category is not checked here: sales are attributed to the product's CURRENT category, and products can be
--  re-classified later - the category history lives in snap_products.)
select
    i.order_item_id,
    i.order_date,
    p.promotion_id,
    p.start_date,
    p.end_date
from {{ ref('fct_order_items') }} as i
inner join {{ ref('dim_promotions') }} as p on p.promotion_id = i.promotion_id
where i.order_date not between p.start_date and p.end_date
