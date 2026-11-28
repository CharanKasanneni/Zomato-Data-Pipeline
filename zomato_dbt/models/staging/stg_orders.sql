-- Staging view for orders.
-- An order can occur in more than one raw file.
-- The view keeps the version with the latest updated_at.
-- If two versions have the same updated_at, the view keeps the version
-- from the file with the greater name.

with source as (
    select * from {{ source('raw', 'orders') }}
),

parsed as (
    select
        try_cast(trim(order_id) as bigint) as order_id,
        try_cast(trim(user_id) as bigint) as customer_id,
        try_cast(trim(r_id) as bigint) as restaurant_id,
        try_cast(trim(order_ts) as timestamp) as order_ts,
        lower(trim(status)) as order_status,
        nullif(trim(payment_method), '') as payment_method,
        try_cast(nullif(trim(delivery_minutes), '') as integer) as delivery_minutes_raw,
        try_cast(trim(order_amount) as decimal(12, 2)) as order_amount,
        nullif(trim(currency), '') as currency,
        try_cast(trim(updated_at) as timestamp) as updated_at,
        _source_file
    from source
)

select
    order_id,
    customer_id,
    restaurant_id,
    order_ts,
    cast(order_ts as date) as order_date,
    cast(hour(order_ts) as integer) as order_hour,
    order_status,
    payment_method,
    case when order_status = 'cancelled' then null else delivery_minutes_raw end as delivery_minutes,
    order_amount,
    currency,
    updated_at
from parsed
where order_id is not null
qualify row_number() over (
    partition by order_id
    order by updated_at desc nulls last, _source_file desc
) = 1
