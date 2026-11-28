-- Performance of each restaurant. One row for each restaurant in dim_restaurants.
-- The model aggregates orders and reviews in separate steps before the join.
-- Thus the join does not multiply the rows.
-- A restaurant without orders has total_orders 0, gmv 0, a null aov and a null cancel_rate.

with order_stats as (
    select
        restaurant_id,
        count(*) as total_orders,
        count(*) filter (where order_status = 'delivered') as delivered_orders,
        count(*) filter (where order_status = 'cancelled') as cancelled_orders,
        sum(order_amount) filter (where order_status = 'delivered') as gmv,
        avg(delivery_minutes) filter (where order_status = 'delivered') as avg_delivery_minutes
    from {{ ref('fct_orders') }}
    group by restaurant_id
),

review_stats as (
    select
        restaurant_id,
        count(*) as review_count,
        avg(review_rating) as avg_review_rating
    from {{ ref('stg_reviews') }}
    group by restaurant_id
)

select
    r.restaurant_id,
    r.restaurant_name,
    r.city,
    coalesce(o.total_orders, 0) as total_orders,
    coalesce(o.delivered_orders, 0) as delivered_orders,
    coalesce(o.gmv, 0) as gmv,
    cast(coalesce(o.gmv, 0) as double) / nullif(coalesce(o.delivered_orders, 0), 0) as aov,
    cast(o.cancelled_orders as double) / nullif(o.total_orders, 0) as cancel_rate,
    o.avg_delivery_minutes,
    coalesce(v.review_count, 0) as review_count,
    v.avg_review_rating
from {{ ref('dim_restaurants') }} as r
left join order_stats as o
    on r.restaurant_id = o.restaurant_id
left join review_stats as v
    on r.restaurant_id = v.restaurant_id
