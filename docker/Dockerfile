# Airflow image with the project packages.
# The base image sets Airflow 3.0.6 and Python 3.12.
FROM apache/airflow:3.0.6-python3.12

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
