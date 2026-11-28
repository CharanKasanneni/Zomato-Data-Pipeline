-- Staging view for food items.
-- is_veg is true when the raw value is "Veg".

with source as (
    select * from {{ source('raw', 'food') }}
)

select
    trim(f_id) as food_id,
    trim(item) as item_name,
    lower(trim(veg_or_non_veg)) = 'veg' as is_veg
from source
where nullif(trim(f_id), '') is not null
qualify row_number() over (
    partition by trim(f_id)
    order by _loaded_at desc, _source_file desc
) = 1
