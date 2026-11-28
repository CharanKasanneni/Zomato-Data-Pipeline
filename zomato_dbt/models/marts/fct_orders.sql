-- Order fact. One row for each order.
-- The model is incremental. A merge on order_id inserts new orders and
-- updates changed orders.
-- An incremental run reads only orders with updated_at on or after the
-- latest updated_at in the table. The merge makes a second read of an equal
-- updated_at safe. The run also reads orders with a null updated_at,
-- because a null value never passes a comparison.
-- etl_loaded_at is the time of the run that wrote the row.

{{
    config(
        materialized='incremental',
        incremental_strategy='merge',
        unique_key='order_id',
        on_schema_change='fail'
    )
}}

select
    order_id,
    customer_id,
    restaurant_id,
    order_date,
    order_ts,
    order_hour,
    order_status,
    payment_method,
    delivery_minutes,
    order_amount,
    currency,
    updated_at,
    current_timestamp as etl_loaded_at
from {{ ref('stg_orders') }}
{% if is_incremental() %}
where updated_at is null
   or updated_at >= (select coalesce(max(updated_at), timestamp '1900-01-01') from {{ this }})
{% endif %}
