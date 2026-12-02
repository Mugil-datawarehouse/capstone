{{ config(materialized='table') }}

-- Order items: typed, blank promotion_id -> NULL, deduplicated on order_item_id.
with source as (

    select * from {{ source('raw', 'order_items') }}

),

cleaned as (

    select
        upper(trim(order_item_id))                      as order_item_id,
        upper(trim(order_id))                           as order_id,
        upper(trim(product_id))                         as product_id,
        try_to_number(trim(quantity), 6, 0)             as quantity,
        try_to_decimal(trim(unit_price), 12, 2)         as unit_price,
        upper(nullif(trim(promotion_id), ''))           as promotion_id,
        _source_file,
        _source_row_number
    from source
    where nullif(trim(order_item_id), '') is not null

),

deduplicated as (

    select * from cleaned
    {{ latest_record('order_item_id') }}

)

select
    order_item_id,
    order_id,
    product_id,
    quantity,
    unit_price,
    promotion_id
from deduplicated
