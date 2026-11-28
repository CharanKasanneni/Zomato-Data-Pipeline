-- Staging view for restaurants.
-- The view parses the raw VARCHAR values into typed columns.
-- The view keeps one row for each restaurant_id.

with source as (
    select * from {{ source('raw', 'restaurants') }}
),

parsed as (
    select
        try_cast(trim(id) as bigint) as restaurant_id,
        trim(name) as restaurant_name,
        upper(left(nullif(trim(city), ''), 1))
            || lower(substr(nullif(trim(city), ''), 2)) as city,
        case
            when trim(coalesce(rating, '')) in ('--', '', 'NEW') then null
            else try_cast(trim(rating) as double)
        end as rating,
        nullif(trim(rating_count), '') as rating_count_bucket,
        case
            when trim(rating_count) = 'Too Few Ratings' then 0
            else try_cast(regexp_extract(rating_count, '(\d+)', 1) as integer)
                * case when regexp_matches(rating_count, '\d+\s*[Kk]') then 1000 else 1 end
        end as rating_count_min,
        try_cast(nullif(regexp_replace(cost, '[^0-9]', '', 'g'), '') as integer) as cost_for_two,
        nullif(trim(cuisine), '') as cuisine,
        nullif(trim(split_part(cuisine, ',', 1)), '') as primary_cuisine,
        _source_file,
        _loaded_at
    from source
)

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
from parsed
where restaurant_id is not null
qualify row_number() over (
    partition by restaurant_id
    order by _loaded_at desc, _source_file desc
) = 1
