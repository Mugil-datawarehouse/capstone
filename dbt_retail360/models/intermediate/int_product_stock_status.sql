-- Stock health per product (one row per product).
--   units_sold_30d       : units on Completed orders in the last N days (N = var stock_window_days) up to the as-of date
--   est_days_of_stock    : stock_quantity / (units_sold_30d / N); NULL when nothing sold in the window
--   LOW_STOCK flag       : stock below reorder level, OR fewer than var low_stock_days_left days of stock left
--   HIGH_DEMAND flag     : units_sold_30d >= var high_demand_multiplier x the average units per product
with sales as (

    select
        product_id,
        sum(units_completed) as units_sold_window
    from {{ ref('int_order_items_enriched') }}
    where order_date >  dateadd('day', -{{ var('stock_window_days') }}, {{ as_of_date() }})
      and order_date <= {{ as_of_date() }}
    group by product_id

),

joined as (

    select
        p.product_id,
        p.product_name,
        p.category,
        p.price,
        p.stock_quantity,
        p.reorder_level,
        coalesce(s.units_sold_window, 0) as units_sold_30d
    from {{ ref('stg_products') }} as p
    left join sales as s on s.product_id = p.product_id

),

with_avg as (

    select *, avg(units_sold_30d) over () as avg_units_per_product
    from joined

)

select
    product_id,
    product_name,
    category,
    price,
    stock_quantity,
    reorder_level,
    units_sold_30d,
    round(avg_units_per_product, 2)                                                   as avg_units_per_product,
    round(stock_quantity / nullif(units_sold_30d / {{ var('stock_window_days') }}, 0), 1)
                                                                                      as est_days_of_stock_left,
    coalesce(stock_quantity < reorder_level
        or stock_quantity / nullif(units_sold_30d / {{ var('stock_window_days') }}, 0) < {{ var('low_stock_days_left') }},
        false)                                                                        as is_low_stock,
    (units_sold_30d >= {{ var('high_demand_multiplier') }} * avg_units_per_product)   as is_high_demand,
    case
        when stock_quantity < reorder_level
          or stock_quantity / nullif(units_sold_30d / {{ var('stock_window_days') }}, 0) < {{ var('low_stock_days_left') }}
            then iff(units_sold_30d >= {{ var('high_demand_multiplier') }} * avg_units_per_product,
                     'LOW_STOCK, HIGH_DEMAND', 'LOW_STOCK')
        when units_sold_30d >= {{ var('high_demand_multiplier') }} * avg_units_per_product then 'HIGH_DEMAND'
        else 'OK'
    end                                                                               as stock_alert
from with_avg
