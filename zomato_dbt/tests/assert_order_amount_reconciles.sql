-- Singular test. The test fails when it returns rows.
-- For each order, order_amount in fct_orders must equal the sum of
-- line_amount in fact_order_items. The allowed difference is 0.01.
-- An order without items has a sum of 0, so the test also finds
-- an order with an amount and no items.

select
    f.order_id,
    f.order_amount,
    coalesce(sum(i.line_amount), 0) as sum_line_amount
from {{ ref('fct_orders') }} as f
left join {{ ref('fact_order_items') }} as i
    on f.order_id = i.order_id
group by f.order_id, f.order_amount
having abs(f.order_amount - coalesce(sum(i.line_amount), 0)) > 0.01
