-- Create the raw tables.
-- All source columns are VARCHAR. The staging models parse the values.
-- The column order is the same as the CSV header order.
-- The loader adds _source_file and _loaded_at at the end of each row.

CREATE TABLE IF NOT EXISTS raw.restaurants (
    id VARCHAR,
    name VARCHAR,
    city VARCHAR,
    rating VARCHAR,
    rating_count VARCHAR,
    cost VARCHAR,
    cuisine VARCHAR,
    lic_no VARCHAR,
    link VARCHAR,
    address VARCHAR,
    menu VARCHAR,
    _source_file VARCHAR,
    _loaded_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS raw.users (
    user_id VARCHAR,
    name VARCHAR,
    email VARCHAR,
    password VARCHAR,
    age VARCHAR,
    gender VARCHAR,
    marital_status VARCHAR,
    occupation VARCHAR,
    monthly_income VARCHAR,
    educational_qualifications VARCHAR,
    family_size VARCHAR,
    _source_file VARCHAR,
    _loaded_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS raw.food (
    f_id VARCHAR,
    item VARCHAR,
    veg_or_non_veg VARCHAR,
    _source_file VARCHAR,
    _loaded_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS raw.menu (
    menu_id VARCHAR,
    r_id VARCHAR,
    f_id VARCHAR,
    cuisine VARCHAR,
    price VARCHAR,
    _source_file VARCHAR,
    _loaded_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS raw.orders (
    order_id VARCHAR,
    user_id VARCHAR,
    r_id VARCHAR,
    order_ts VARCHAR,
    status VARCHAR,
    payment_method VARCHAR,
    delivery_minutes VARCHAR,
    order_amount VARCHAR,
    currency VARCHAR,
    updated_at VARCHAR,
    _source_file VARCHAR,
    _loaded_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS raw.order_items (
    order_item_id VARCHAR,
    order_id VARCHAR,
    menu_id VARCHAR,
    f_id VARCHAR,
    quantity VARCHAR,
    unit_price VARCHAR,
    line_amount VARCHAR,
    _source_file VARCHAR,
    _loaded_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS raw.reviews (
    review_id VARCHAR,
    order_id VARCHAR,
    user_id VARCHAR,
    r_id VARCHAR,
    rating VARCHAR,
    review_text VARCHAR,
    review_ts VARCHAR,
    _source_file VARCHAR,
    _loaded_at TIMESTAMP
);
