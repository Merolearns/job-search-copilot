FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV JOB_COPILOT_DB=/data/job_search_copilot.db
RUN mkdir -p /data

EXPOSE 5006

CMD ["gunicorn", "app:create_app()", "--bind", "0.0.0.0:5006", "--workers", "1", "--threads", "4", "--timeout", "120"]
