-- Staging view for menu items.
-- Each menu item links one restaurant to one food item with a price.

with source as (
    select * from {{ source('raw', 'menu') }}
)

select
    trim(menu_id) as menu_id,
    try_cast(trim(r_id) as bigint) as restaurant_id,
    trim(f_id) as food_id,
    nullif(trim(cuisine), '') as cuisine,
    try_cast(trim(price) as decimal(10, 2)) as price
from source
where nullif(trim(menu_id), '') is not null
qualify row_number() over (
    partition by trim(menu_id)
    order by _loaded_at desc, _source_file desc
) = 1
