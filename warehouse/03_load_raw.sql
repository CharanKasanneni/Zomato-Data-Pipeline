-- Load the lake CSV files into the raw tables.
-- The loader splits this file at each "-- table: <name>" marker line.
-- The loader replaces {{LAKE_DIR}} with the lake folder path.
-- The option filename=true adds the file name after the CSV columns.
-- current_timestamp is the value of _loaded_at.

-- table: restaurants
INSERT INTO raw.restaurants
SELECT *, current_timestamp
FROM read_csv('{{LAKE_DIR}}/restaurants/*.csv', header=true, all_varchar=true, filename=true, quote='"', escape='"');

-- table: users
INSERT INTO raw.users
SELECT *, current_timestamp
FROM read_csv('{{LAKE_DIR}}/users/*.csv', header=true, all_varchar=true, filename=true, quote='"', escape='"');

-- table: food
INSERT INTO raw.food
SELECT *, current_timestamp
FROM read_csv('{{LAKE_DIR}}/food/*.csv', header=true, all_varchar=true, filename=true, quote='"', escape='"');

-- table: menu
INSERT INTO raw.menu
SELECT *, current_timestamp
FROM read_csv('{{LAKE_DIR}}/menu/*.csv', header=true, all_varchar=true, filename=true, quote='"', escape='"');

-- table: orders
INSERT INTO raw.orders
SELECT *, current_timestamp
FROM read_csv('{{LAKE_DIR}}/orders/*.csv', header=true, all_varchar=true, filename=true, quote='"', escape='"');

-- table: order_items
INSERT INTO raw.order_items
SELECT *, current_timestamp
FROM read_csv('{{LAKE_DIR}}/order_items/*.csv', header=true, all_varchar=true, filename=true, quote='"', escape='"');

-- table: reviews
INSERT INTO raw.reviews
SELECT *, current_timestamp
FROM read_csv('{{LAKE_DIR}}/reviews/*.csv', header=true, all_varchar=true, filename=true, quote='"', escape='"');
