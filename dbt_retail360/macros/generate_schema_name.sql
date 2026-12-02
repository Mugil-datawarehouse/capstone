{#
  Use the custom schema exactly as configured (STAGING / INTERMEDIATE / MARTS) instead of dbt's default
  "<target_schema>_<custom_schema>" concatenation, so objects land in the schemas the warehouse was designed with.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema | trim | upper }}
    {%- else -%}
        {{ custom_schema_name | trim | upper }}
    {%- endif -%}
{%- endmacro %}
