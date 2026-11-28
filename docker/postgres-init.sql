-- Runs once when the Postgres volume is empty.
-- The service creates the database "airflow" (POSTGRES_DB). This file adds "zomato".
CREATE DATABASE zomato;
