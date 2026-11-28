-- Staging view for order items.
-- The view keeps one row for each order_item_id.

with source as (
    select * from {{ source('raw', 'order_items') }}
)

select
    try_cast(trim(order_item_id) as bigint) as order_item_id,
    try_cast(trim(order_id) as bigint) as order_id,
    trim(menu_id) as menu_id,
    trim(f_id) as food_id,
    try_cast(trim(quantity) as integer) as quantity,
    try_cast(trim(unit_price) as decimal(10, 2)) as unit_price,
    try_cast(trim(line_amount) as decimal(12, 2)) as line_amount
from source
where try_cast(trim(order_item_id) as bigint) is not null
qualify row_number() over (
    partition by try_cast(trim(order_item_id) as bigint)
    order by _loaded_at desc, _source_file desc
) = 1
