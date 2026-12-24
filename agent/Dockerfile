FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY agent_service ./agent_service

RUN useradd --create-home --uid 10001 agent
USER agent

CMD ["python", "-m", "agent_service", "get", "/api/agent/identity"]
