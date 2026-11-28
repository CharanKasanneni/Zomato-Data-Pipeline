{#
  Return the schema name for a model, a seed or a snapshot.
  If the node has no custom schema, the macro returns the target schema.
  If the node has a custom schema, the macro returns the custom schema
  without the target schema prefix.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
