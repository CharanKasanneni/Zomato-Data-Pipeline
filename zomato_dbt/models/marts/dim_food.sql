-- Food dimension. One row for each food item.
-- veg_label is "Veg" or "Non-veg".

select
    food_id,
    item_name,
    is_veg,
    case when is_veg then 'Veg' else 'Non-veg' end as veg_label
from {{ ref('stg_food') }}
