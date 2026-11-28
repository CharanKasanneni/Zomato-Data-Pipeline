-- Order item fact. One row for each order item.
-- The model is incremental. A merge on order_item_id inserts new items and
-- updates the items of changed orders.
-- order_updated_at is the updated_at value of the order from stg_orders.
-- An incremental run reads only items with order_updated_at on or after the
-- latest order_updated_at in the table. The run also reads items of orders
-- with a null order_updated_at, because a null value never passes a comparison.
-- etl_loaded_at is the time of the run that wrote the row.

{{
    config(
        materialized='incremental',
        incremental_strategy='merge',
        unique_key='order_item_id',
        on_schema_change='fail'
    )
}}

with items as (
    select
        i.order_item_id,
        i.order_id,
        o.order_date,
        o.restaurant_id,
        i.food_id,
        i.menu_id,
        i.quantity,
        i.unit_price,
        i.line_amount,
        o.updated_at as order_updated_at
    from {{ ref('stg_order_items') }} as i
    inner join {{ ref('stg_orders') }} as o
        on i.order_id = o.order_id
)

select
    order_item_id,
    order_id,
    order_date,
    restaurant_id,
    food_id,
    menu_id,
    quantity,
    unit_price,
    line_amount,
    order_updated_at,
    current_timestamp as etl_loaded_at
from items
{% if is_incremental() %}
where order_updated_at is null
   or order_updated_at >= (select coalesce(max(order_updated_at), timestamp '1900-01-01') from {{ this }})
{% endif %}
