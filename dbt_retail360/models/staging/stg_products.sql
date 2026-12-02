{{ config(materialized='table') }}

-- Products: standardized category casing, numeric typing, latest catalogue/stock row per product_id.
with source as (

    select * from {{ source('raw', 'products') }}

),

cleaned as (

    select
        upper(trim(product_id))                         as product_id,
        trim(product_name)                              as product_name,
        initcap(trim(category))                         as category,
        try_to_decimal(trim(price), 12, 2)              as price,
        coalesce(try_to_number(trim(stock_quantity), 10, 0), 0) as stock_quantity,
        coalesce(try_to_number(trim(reorder_level), 10, 0), 0)  as reorder_level,
        _source_file,
        _source_row_number
    from source
    where nullif(trim(product_id), '') is not null

),

deduplicated as (

    select * from cleaned
    {{ latest_record('product_id') }}

)

select
    product_id,
    product_name,
    category,
    price,
    stock_quantity,
    reorder_level
from deduplicated
