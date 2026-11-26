FROM python:3.13.12-slim-bookworm
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY cliente.py .
ENTRYPOINT ["python", "/app/cliente.py"]
