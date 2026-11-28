"""Tests for the guarded text-to-SQL in ai/sql_agent.py.

Layer 1 is the SQL text check is_safe_select.
Layer 2 is the read-only connection with external access turned off.
The tests prove each layer alone.
"""
from __future__ import annotations

import importlib

import duckdb
import pytest

from ai.llm_client import LLMError
from ai.sql_agent import (
    NoSqlError,
    UnsafeSQLError,
    _execute_read_only,
    ask,
    is_safe_select,
    llm_sql,
    run_query,
    template_sql,
)

SAFE = [
    "SELECT 1",
    "with x as (select 1) select * from x",
    "SELECT 'drop' AS w",
    "-- c\nSELECT 1",
    "SELECT 1;",
    "SELECT ';' AS x",
    "SELECT 1 -- trailing comment",
    "SELECT /* note */ 1",
    "SELECT city, count(*) FROM marts.dim_restaurants GROUP BY city",
    "SELECT 'it''s' AS q",
    "SELECT \"select\" FROM (SELECT 1 AS \"select\") AS t",
]

UNSAFE = [
    "",
    "   ",
    ";",
    "DROP TABLE marts.x",
    "SELECT 1; DROP TABLE x",
    "SELECT 1;;",
    "SELECT 1 /* ; */; DROP TABLE x",
    "SELECT $$'$$; DROP TABLE x; SELECT '$$'",
    "select * from read_csv('C:/x.csv')",
    "select * from read_csv_auto('x.csv')",
    "select * from READ_PARQUET ('x.parquet')",
    "select * from read_json('x.json')",
    "select * from read_text('C:/secret.txt')",
    "select * from read_blob('x')",
    "select * from glob('C:/*')",
    "select * from sniff_csv('x.csv')",
    "select * from query('DROP TABLE x')",
    "select * from read_csv/**/('x.csv')",
    "SELECT * FROM 'C:/x.csv'",
    "SELECT * FROM t JOIN 'C:/y.parquet' USING (id)",
    "ATTACH 'x.db'",
    "DETACH x",
    "PRAGMA database_list",
    "COPY marts.x TO 'y.csv'",
    "INSTALL httpfs",
    "LOAD httpfs",
    "SET enable_external_access = true",
    "CALL pragma_version()",
    "EXPORT DATABASE 'out'",
    "/* x */ DELETE FROM t",
    "-- SELECT 1\nDELETE FROM t",
    "INSERT INTO t VALUES (1)",
    "UPDATE t SET x = 1",
    "CREATE TABLE t AS SELECT 1",
    "ALTER TABLE t ADD COLUMN y INT",
    "WITH x AS (SELECT 1) DELETE FROM t",
    "DESCRIBE marts.fct_orders",
    "SHOW TABLES",
    "EXPLAIN SELECT 1",
    "SELECT 'unterminated",
    "SELECT 1 /* open comment",
    "SELECT E'\\'' AS x",
]


@pytest.mark.parametrize("sql", SAFE)
def test_is_safe_select_accepts(sql):
    assert is_safe_select(sql) is True


@pytest.mark.parametrize("sql", UNSAFE)
def test_is_safe_select_cases(sql):
    assert is_safe_select(sql) is False


def test_run_query_rejects_unsafe(tmp_path):
    with pytest.raises(UnsafeSQLError):
        run_query(tmp_path / "zomato.duckdb", "DROP TABLE x")


CITIES = ["Mumbai", "Delhi", "Bangalore"]


def test_template_top_restaurants():
    t = template_sql("top 5 restaurants by revenue in Mumbai", ["Mumbai"])
    assert t is not None
    assert "LIMIT 5" in t.sql
    assert t.params == ["Mumbai"]


def test_template_city_is_case_insensitive():
    t = template_sql("Top 3 restaurants by GMV in mumbai?", CITIES)
    assert t is not None and t.params == ["Mumbai"] and "LIMIT 3" in t.sql


def test_template_default_n_and_no_city():
    t = template_sql("top restaurants by revenue", CITIES)
    assert t is not None and "LIMIT 10" in t.sql and t.params == []


def test_template_n_out_of_range_returns_none():
    assert template_sql("top 500 restaurants by revenue", CITIES) is None
    assert template_sql("top 0 restaurants by revenue", CITIES) is None


def test_template_rejects_unknown_city():
    question = "top 5 restaurants by revenue in Mumbai'; DROP TABLE x"
    assert template_sql(question, CITIES) is None


@pytest.mark.parametrize(
    "question",
    [
        "daily revenue in Delhi",
        "revenue in Delhi",
        "cancellation rate by city",
        "cancel rate by city",
        "p90 delivery time by city",
        "90th percentile delivery by city",
        "average order value in Bangalore",
    ],
)
def test_template_other_intents(question):
    t = template_sql(question, CITIES)
    assert t is not None
    assert is_safe_select(t.sql)


def test_template_unknown_question_returns_none():
    assert template_sql("what is the weather today", CITIES) is None


class FakeLLM:
    provider = "ollama"

    def __init__(self, text="", fail=False):
        self.text = text
        self.fail = fail

    def generate(self, model, prompt, json_mode=False):
        if self.fail:
            raise LLMError("down")
        return self.text


SCHEMA = {"fct_orders": [("order_id", "BIGINT")]}


def test_llm_sql_extracts_fenced():
    text = "Here it is:\n```sql\nSELECT count(*) FROM marts.fct_orders\n```\nDone."
    assert llm_sql("q", SCHEMA, (FakeLLM(text), "fake")) == "SELECT count(*) FROM marts.fct_orders"


def test_llm_sql_unfenced_whole_response():
    assert llm_sql("q", SCHEMA, (FakeLLM(" SELECT 1 "), "fake")) == "SELECT 1"


def test_llm_sql_error_gives_none():
    assert llm_sql("q", SCHEMA, (FakeLLM(fail=True), "fake")) is None


# Integration tests. They need a built warehouse.

@pytest.mark.integration
def test_ask_no_sql_raises(core_warehouse):
    with pytest.raises(NoSqlError):
        ask("what is the weather today", core_warehouse.db_path)


@pytest.mark.integration
def test_ask_llm_unsafe_rejected(core_warehouse):
    fake = FakeLLM("```sql DROP TABLE x```")
    with pytest.raises(UnsafeSQLError):
        ask("delete everything", core_warehouse.db_path, llm=(fake, "fake"))


@pytest.mark.integration
def test_ask_llm_safe_executes(core_warehouse):
    fake = FakeLLM("```sql\nSELECT count(*) AS n FROM marts.fct_orders\n```")
    result = ask("how many orders", core_warehouse.db_path, llm=(fake, "fake"))
    assert result.method == "ollama:fake"
    assert int(result.df["n"].iloc[0]) > 0


@pytest.mark.integration
def test_read_only_blocks_write(warehouse_copy):
    with pytest.raises(duckdb.Error):
        _execute_read_only(warehouse_copy.db_path, "CREATE TABLE t(x INT)")


@pytest.mark.integration
def test_external_access_blocked(warehouse_copy, tmp_path):
    csv = tmp_path / "secret.csv"
    csv.write_text("a,b\n1,2\n", encoding="utf-8")
    path = csv.as_posix()
    with pytest.raises(duckdb.Error):
        _execute_read_only(warehouse_copy.db_path, f"SELECT * FROM read_csv('{path}')")
    with pytest.raises(duckdb.Error):
        _execute_read_only(warehouse_copy.db_path, f"SELECT * FROM '{path}'")
    df = _execute_read_only(warehouse_copy.db_path, "SELECT count(*) AS n FROM marts.fct_orders")
    assert int(df["n"].iloc[0]) > 0


@pytest.mark.integration
def test_run_query_limits_rows(core_warehouse):
    df = run_query(core_warehouse.db_path, "SELECT * FROM marts.fct_orders;", max_rows=5)
    assert len(df) == 5


@pytest.mark.integration
def test_run_query_trailing_comment(core_warehouse):
    df = run_query(core_warehouse.db_path, "SELECT 1 AS x -- note", max_rows=5)
    assert df["x"].tolist() == [1]


@pytest.mark.integration
def test_ask_template_executes(core_warehouse):
    from ai.sql_agent import known_cities

    city = known_cities(core_warehouse.db_path)[0]
    result = ask(f"top 5 restaurants by revenue in {city}", core_warehouse.db_path)
    assert result.method == "template"
    assert len(result.df) <= 5
    assert {"restaurant_name", "gmv"} <= set(result.df.columns)


@pytest.mark.integration
@pytest.mark.parametrize(
    "template",
    [
        "daily revenue in {city}",
        "cancellation rate by city",
        "p90 delivery time by city",
        "average order value in {city}",
    ],
)
def test_all_templates_execute(core_warehouse, template):
    from ai.sql_agent import known_cities

    city = known_cities(core_warehouse.db_path)[0]
    result = ask(template.format(city=city), core_warehouse.db_path)
    assert len(result.df) > 0


def test_text_to_sql_app_imports():
    module = importlib.import_module("ai.text_to_sql")
    assert callable(module.main)
