FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/requirements.txt
COPY src/live_fetcher /app/src/live_fetcher
COPY src/task1 /app/src/task1
COPY src/task3/deployment /app/src/task3/deployment
COPY configs/set_trading_calendar.json /app/configs/set_trading_calendar.json
COPY public/index.html /app/public/index.html

USER 1000:1000
EXPOSE 7860

CMD ["python", "-m", "src.live_fetcher.operations.server"]
