-- Delivery time for each city and order hour. One row for each city and hour.
-- The model uses delivered orders only. Cancelled orders have no delivery time.
-- p50 and p90 use quantile_cont. pct_within_30_min is the share of orders
-- with a delivery time of 30 minutes or less.

with delivered as (
    select
        coalesce(r.city, 'Unknown') as city,
        o.order_hour,
        o.delivery_minutes
    from {{ ref('fct_orders') }} as o
    left join {{ ref('dim_restaurants') }} as r
        on o.restaurant_id = r.restaurant_id
    where o.order_status = 'delivered'
)

select
    city || '|' || cast(order_hour as varchar) as city_hour_key,
    city,
    order_hour,
    count(*) as delivered_orders,
    cast(quantile_cont(delivery_minutes, 0.5) as double) as p50_delivery_minutes,
    cast(quantile_cont(delivery_minutes, 0.9) as double) as p90_delivery_minutes,
    cast(count(*) filter (where delivery_minutes <= 30) as double)
        / nullif(count(*), 0) as pct_within_30_min
from delivered
group by city, order_hour
