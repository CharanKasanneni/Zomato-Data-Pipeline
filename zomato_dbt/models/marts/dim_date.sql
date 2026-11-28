-- Date dimension. One row for each day.
-- The first day is the first order date. The last day is the last order date.
-- day_of_week uses ISO numbers: 1 is Monday and 7 is Sunday.

with bounds as (
    select
        min(order_date) as first_day,
        max(order_date) as last_day
    from {{ ref('stg_orders') }}
),

days as (
    select
        cast(unnest(range(
            cast(first_day as timestamp),
            cast(last_day as timestamp) + interval 1 day,
            interval 1 day
        )) as date) as date_day
    from bounds
    where first_day is not null
)

select
    date_day,
    cast(year(date_day) as integer) as year,
    cast(month(date_day) as integer) as month,
    cast(day(date_day) as integer) as day,
    cast(isodow(date_day) as integer) as day_of_week,
    dayname(date_day) as day_name,
    isodow(date_day) in (6, 7) as is_weekend
from days
