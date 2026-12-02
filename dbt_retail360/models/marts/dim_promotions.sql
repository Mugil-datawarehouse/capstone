-- Promotion dimension: definition + measured performance. One row per promotion.
select
    promotion_id,
    promotion_name,
    applicable_category,
    discount_pct,
    start_date,
    end_date,
    window_days,
    baseline_days,
    revenue_during,
    units_during,
    revenue_outside,
    units_outside,
    avg_daily_revenue_during,
    avg_daily_revenue_baseline,
    revenue_uplift_pct,
    avg_daily_units_during,
    avg_daily_units_baseline,
    units_uplift_pct
from {{ ref('int_promotion_performance') }}
