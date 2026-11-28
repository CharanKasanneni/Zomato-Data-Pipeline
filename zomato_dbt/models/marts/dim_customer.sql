-- Customer dimension. One row for each customer.
-- age_segment puts each customer into one age group.
-- age_segment is "unknown" when age is null.

select
    customer_id,
    customer_name,
    age,
    case
        when age is null then 'unknown'
        when age < 25 then '18-24'
        when age < 35 then '25-34'
        when age < 45 then '35-44'
        else '45+'
    end as age_segment,
    gender,
    marital_status,
    occupation,
    monthly_income,
    education,
    family_size
from {{ ref('stg_users') }}
