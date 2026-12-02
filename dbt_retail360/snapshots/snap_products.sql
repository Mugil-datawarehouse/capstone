{% snapshot snap_products %}

{{
    config(
        target_schema='MARTS',
        unique_key='product_id',
        strategy='check',
        check_cols=['price', 'category'],
        invalidate_hard_deletes=False
    )
}}

-- Tracks changes to a product's price and category (SCD Type 2).
-- Stock quantity is deliberately NOT tracked: it changes every batch and would create noise rows.
select
    product_id,
    product_name,
    category,
    price
from {{ ref('stg_products') }}

{% endsnapshot %}
