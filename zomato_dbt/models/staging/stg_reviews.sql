-- Staging view for reviews.
-- The view keeps one row for each review_id.

with source as (
    select * from {{ source('raw', 'reviews') }}
)

select
    try_cast(trim(review_id) as bigint) as review_id,
    try_cast(trim(order_id) as bigint) as order_id,
    try_cast(trim(user_id) as bigint) as customer_id,
    try_cast(trim(r_id) as bigint) as restaurant_id,
    try_cast(trim(rating) as integer) as review_rating,
    review_text,
    try_cast(trim(review_ts) as timestamp) as review_ts
from source
where try_cast(trim(review_id) as bigint) is not null
qualify row_number() over (
    partition by try_cast(trim(review_id) as bigint)
    order by _loaded_at desc, _source_file desc
) = 1
