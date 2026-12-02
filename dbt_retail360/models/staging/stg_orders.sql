{{ config(materialized='table') }}

-- Orders: status values standardized to Completed / Cancelled / Returned, typed, deduplicated.
-- A later batch can re-send an order with a new status (e.g. Completed -> Returned); the latest row wins.
with source as (

    select * from {{ source('raw', 'orders') }}

),

cleaned as (

    select
        upper(trim(order_id))                       as order_id,
        upper(trim(customer_id))                    as customer_id,
        try_to_date(trim(order_date))               as order_date,
        {{ standardize_order_status('status') }}    as status,
        try_to_decimal(trim(order_total), 12, 2)    as order_total,
        _source_file,
        _source_row_number
    from source
    where nullif(trim(order_id), '') is not null

),

deduplicated as (

    select * from cleaned
    {{ latest_record('order_id') }}

)

select
    order_id,
    customer_id,
    order_date,
    status,
    order_total
from deduplicated
