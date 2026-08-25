FROM python:3.13-slim

WORKDIR /app

COPY server/pyproject.toml server/pyproject.toml
RUN pip install --no-cache-dir ./server

COPY server/ server/
COPY pyproject.toml pyproject.toml

CMD ["python", "server/run.py"]
