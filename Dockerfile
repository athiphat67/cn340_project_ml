FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860

WORKDIR /app
COPY src/live_fetcher /app/src/live_fetcher

USER 1000:1000
EXPOSE 7860

CMD ["python", "-m", "src.live_fetcher.server"]
