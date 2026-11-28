-- Staging view for users (customers).
-- The view does not select email and password. These PII columns stay in raw.

with source as (
    select * from {{ source('raw', 'users') }}
)

select
    try_cast(trim(user_id) as bigint) as customer_id,
    trim(name) as customer_name,
    try_cast(trim(age) as integer) as age,
    nullif(trim(gender), '') as gender,
    nullif(trim(marital_status), '') as marital_status,
    nullif(trim(occupation), '') as occupation,
    nullif(trim(monthly_income), '') as monthly_income,
    nullif(trim(educational_qualifications), '') as education,
    try_cast(trim(family_size) as integer) as family_size
from source
where try_cast(trim(user_id) as bigint) is not null
qualify row_number() over (
    partition by try_cast(trim(user_id) as bigint)
    order by _loaded_at desc, _source_file desc
) = 1
