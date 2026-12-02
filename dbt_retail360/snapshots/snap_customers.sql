{% snapshot snap_customers %}

{{
    config(
        target_schema='MARTS',
        unique_key='customer_id',
        strategy='check',
        check_cols=['city', 'email', 'loyalty_score'],
        invalidate_hard_deletes=False
    )
}}

-- Tracks changes to a customer's city, email and loyalty score (SCD Type 2).
-- Source = the cleaned staging table, so formatting noise (case/whitespace) never creates a false change.
select
    customer_id,
    customer_name,
    email,
    city,
    registration_date,
    loyalty_score
from {{ ref('stg_customers') }}

{% endsnapshot %}
