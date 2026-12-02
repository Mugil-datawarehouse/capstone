{{ config(materialized='table') }}

-- Customers: trim / case / null handling / typing, then keep the latest version of each customer_id.
with source as (

    select * from {{ source('raw', 'customers') }}

),

cleaned as (

    select
        upper(trim(customer_id))                                   as customer_id,
        initcap(trim(customer_name))                               as customer_name,
        lower(trim(email))                                         as email,
        coalesce(initcap(nullif(trim(city), '')), 'Unknown')       as city,
        try_to_date(trim(registration_date))                       as registration_date,
        try_to_number(trim(loyalty_score), 5, 0)                   as loyalty_score,
        _source_file,
        _source_row_number
    from source
    where nullif(trim(customer_id), '') is not null

),

deduplicated as (

    select * from cleaned
    {{ latest_record('customer_id') }}

)

select
    customer_id,
    customer_name,
    email,
    city,
    registration_date,
    loyalty_score
from deduplicated
