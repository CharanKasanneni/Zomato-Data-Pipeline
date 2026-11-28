-- Restaurant dimension. One row for each restaurant.
-- The model uses stg_restaurants. stg_restaurants already removes duplicate rows.

select
    restaurant_id,
    restaurant_name,
    city,
    rating,
    rating_count_bucket,
    rating_count_min,
    cost_for_two,
    cuisine,
    primary_cuisine
from {{ ref('stg_restaurants') }}
