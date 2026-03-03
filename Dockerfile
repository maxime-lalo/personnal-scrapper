FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 9117

CMD ["gunicorn", "--bind", "0.0.0.0:9117", "--workers", "2", "--timeout", "120", "app:app"]
