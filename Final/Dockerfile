FROM apache/airflow:3.4.0-python3.12
COPY requirements.txt /tmp/project-requirements.txt
RUN pip install --no-cache-dir "apache-airflow==${AIRFLOW_VERSION}" -r /tmp/project-requirements.txt
