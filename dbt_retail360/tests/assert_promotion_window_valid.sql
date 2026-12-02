-- Business rule: promotion windows are valid (end on/after start) and discounts are sensible (0 < pct <= 90).
select promotion_id, start_date, end_date, discount_pct
from {{ ref('dim_promotions') }}
where end_date < start_date
   or discount_pct <= 0
   or discount_pct > 90
