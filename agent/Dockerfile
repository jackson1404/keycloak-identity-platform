FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY agent_service ./agent_service

RUN useradd --create-home --uid 10001 agent
USER agent

EXPOSE 8001

CMD ["uvicorn", "agent_service.app:app", "--host", "0.0.0.0", "--port", "8001"]
