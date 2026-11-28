-- Daily revenue for each city. One row for each city and order date.
-- gmv is the sum of order_amount of the delivered orders. gmv is 0 when no order is delivered.
-- aov is gmv divided by the number of delivered orders. aov is null when no order is delivered.
-- cancel_rate is the number of cancelled orders divided by the number of orders.

with orders as (
    select
        o.order_date,
        coalesce(r.city, 'Unknown') as city,
        o.order_status,
        o.order_amount
    from {{ ref('fct_orders') }} as o
    left join {{ ref('dim_restaurants') }} as r
        on o.restaurant_id = r.restaurant_id
),

daily as (
    select
        order_date,
        city,
        count(*) as orders,
        count(*) filter (where order_status = 'delivered') as delivered_orders,
        count(*) filter (where order_status = 'cancelled') as cancelled_orders,
        coalesce(sum(order_amount) filter (where order_status = 'delivered'), 0) as gmv
    from orders
    group by order_date, city
)

select
    city || '|' || cast(order_date as varchar) as city_day_key,
    order_date,
    city,
    orders,
    delivered_orders,
    cancelled_orders,
    gmv,
    cast(gmv as double) / nullif(delivered_orders, 0) as aov,
    cast(cancelled_orders as double) / nullif(orders, 0) as cancel_rate
from daily
