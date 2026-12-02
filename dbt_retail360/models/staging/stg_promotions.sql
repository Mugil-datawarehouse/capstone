{{ config(materialized='table') }}

-- Promotions: typed dates and discount, category casing aligned with products, deduplicated.
with source as (

    select * from {{ source('raw', 'promotions') }}

),

cleaned as (

    select
        upper(trim(promotion_id))                       as promotion_id,
        trim(promotion_name)                            as promotion_name,
        try_to_decimal(trim(discount_pct), 5, 2)        as discount_pct,
        initcap(trim(applicable_category))              as applicable_category,
        try_to_date(trim(start_date))                   as start_date,
        try_to_date(trim(end_date))                     as end_date,
        _source_file,
        _source_row_number
    from source
    where nullif(trim(promotion_id), '') is not null

),

deduplicated as (

    select * from cleaned
    {{ latest_record('promotion_id') }}

)

select
    promotion_id,
    promotion_name,
    discount_pct,
    applicable_category,
    start_date,
    end_date
from deduplicated
