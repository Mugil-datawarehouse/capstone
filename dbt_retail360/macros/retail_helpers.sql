{#
  Helper macros shared by the Retail360 models.
#}

{# Keep only the most recent version of each business key.
   RAW is append-only (every batch is loaded as-is), so a key can appear several times; the row from the
   latest file wins (file names carry the batch number), then the highest row number inside that file. #}
{% macro latest_record(partition_by) -%}
    qualify row_number() over (
        partition by {{ partition_by }}
        order by _source_file desc, _source_row_number desc
    ) = 1
{%- endmacro %}


{# Standardize free-text order status: 'completed', ' COMPLETED ', 'Canceled' ... -> Completed / Cancelled / Returned #}
{% macro standardize_order_status(column_name) -%}
    case lower(trim({{ column_name }}))
        when 'completed' then 'Completed'
        when 'cancelled' then 'Cancelled'
        when 'canceled'  then 'Cancelled'
        when 'returned'  then 'Returned'
        else 'Unknown'
    end
{%- endmacro %}


{# The "today" used for recency and last-30-day metrics.
   Defaults to the latest order date in the data so results are reproducible for simulated batches;
   pin it with  --vars '{as_of_date: "2025-10-31"}'  or use current_date() in a live deployment. #}
{% macro as_of_date() -%}
    {%- if var('as_of_date', none) is not none -%}
        to_date('{{ var("as_of_date") }}')
    {%- else -%}
        (select max(order_date) from {{ ref('stg_orders') }})
    {%- endif -%}
{%- endmacro %}


{# Loyalty tier from lifetime spend, thresholds come from dbt_project.yml vars #}
{% macro loyalty_tier(spend_column) -%}
    case
        when {{ spend_column }} >= {{ var('gold_ltv_threshold') }}   then 'Gold'
        when {{ spend_column }} >= {{ var('silver_ltv_threshold') }} then 'Silver'
        else 'Bronze'
    end
{%- endmacro %}
