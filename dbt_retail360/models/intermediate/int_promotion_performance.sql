-- Promotion performance (one row per promotion): sales of the applicable category during vs outside the window.
--   during window  : order_date between start_date and end_date
--   outside window : every other day in the data
--   baseline       : the var promo_baseline_days days immediately before the window - a like-for-like comparison
--                    that is not distorted by seasonality (e.g. festive peak vs. a quiet month)
--   uplift %       : (avg daily value in window / avg daily value in baseline) - 1, in percent
-- Revenue and units come from Completed orders only. Days with no sales count as zero.
-- Windows that run past the last loaded order date are measured only over the days that have data.
with bounds as (

    select min(order_date) as first_day, max(order_date) as last_day
    from {{ ref('stg_orders') }}

),

daily as (

    select
        product_category as category,
        order_date,
        sum(revenue_completed) as revenue,
        sum(units_completed)   as units
    from {{ ref('int_order_items_enriched') }}
    group by product_category, order_date

),

promo as (

    select
        p.promotion_id,
        p.promotion_name,
        p.applicable_category,
        p.discount_pct,
        p.start_date,
        p.end_date,
        -- days of the window and of the baseline that actually fall inside the loaded data
        greatest(datediff('day', p.start_date, least(p.end_date, b.last_day)) + 1, 0) as window_days,
        dateadd('day', -{{ var('promo_baseline_days') }}, p.start_date)               as baseline_start,
        greatest(datediff('day', greatest(dateadd('day', -{{ var('promo_baseline_days') }}, p.start_date), b.first_day),
                          p.start_date), 0)                                           as baseline_days
    from {{ ref('stg_promotions') }} as p
    cross join bounds as b

),

agg as (

    select
        p.promotion_id,
        coalesce(sum(iff(d.order_date between p.start_date and p.end_date, d.revenue, 0)), 0)      as revenue_during,
        coalesce(sum(iff(d.order_date between p.start_date and p.end_date, d.units, 0)), 0)        as units_during,
        coalesce(sum(iff(d.order_date not between p.start_date and p.end_date, d.revenue, 0)), 0)  as revenue_outside,
        coalesce(sum(iff(d.order_date not between p.start_date and p.end_date, d.units, 0)), 0)    as units_outside,
        coalesce(sum(iff(d.order_date >= p.baseline_start and d.order_date < p.start_date, d.revenue, 0)), 0) as revenue_baseline,
        coalesce(sum(iff(d.order_date >= p.baseline_start and d.order_date < p.start_date, d.units, 0)), 0)   as units_baseline
    from promo as p
    left join daily as d on d.category = p.applicable_category
    group by p.promotion_id

),

rates as (

    select
        p.*,
        a.revenue_during,
        a.units_during,
        a.revenue_outside,
        a.units_outside,
        a.revenue_during   / nullif(p.window_days, 0)   as avg_daily_revenue_during,
        a.revenue_baseline / nullif(p.baseline_days, 0) as avg_daily_revenue_baseline,
        a.units_during     / nullif(p.window_days, 0)   as avg_daily_units_during,
        a.units_baseline   / nullif(p.baseline_days, 0) as avg_daily_units_baseline
    from promo as p
    inner join agg as a on a.promotion_id = p.promotion_id

)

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
    round(avg_daily_revenue_during, 2)      as avg_daily_revenue_during,
    round(avg_daily_revenue_baseline, 2)    as avg_daily_revenue_baseline,
    round(avg_daily_units_during, 2)        as avg_daily_units_during,
    round(avg_daily_units_baseline, 2)      as avg_daily_units_baseline,
    round(100 * (avg_daily_revenue_during / nullif(avg_daily_revenue_baseline, 0) - 1), 1) as revenue_uplift_pct,
    round(100 * (avg_daily_units_during   / nullif(avg_daily_units_baseline, 0)   - 1), 1) as units_uplift_pct
from rates
