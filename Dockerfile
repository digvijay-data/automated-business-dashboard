FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Kolkata BIZPULSE_HOME=/app
WORKDIR /app

COPY requirements.txt pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir --no-deps .

COPY app ./app
COPY config.yaml ./
COPY .streamlit ./.streamlit

EXPOSE 8501
# default: the dashboard. docker-compose also runs `bizpulse schedule` from this image.
CMD ["streamlit", "run", "app/streamlit_app.py", "--server.port=8501", "--server.address=0.0.0.0"]
