"""Airflow DAG for the Zomato batch pipeline.

The DAG has no business logic. It runs the steps of pipeline/steps.py in STEP_ORDER.
The environment variable ZOMATO_HOME gives the project folder. The default is
two folders above this file.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

ZOMATO_HOME = os.environ.get("ZOMATO_HOME", str(Path(__file__).resolve().parents[2]))
if ZOMATO_HOME not in sys.path:
    sys.path.insert(0, ZOMATO_HOME)

from airflow.providers.standard.operators.python import PythonOperator  # noqa: E402
from airflow.sdk import DAG  # noqa: E402

from pipeline.steps import STEP_ORDER, airflow_callable  # noqa: E402

with DAG(
    dag_id="zomato_batch",
    schedule="@daily",
    start_date=datetime(2025, 1, 1),
    catchup=False,
    is_paused_upon_creation=True,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=2)},
    tags=["zomato"],
) as dag:
    previous = None
    for name in STEP_ORDER:
        task = PythonOperator(task_id=name, python_callable=airflow_callable(name))
        if previous is not None:
            previous >> task
        previous = task
