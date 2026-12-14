FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FASTEMBED_CACHE_PATH=/models

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
# Run as an unprivileged user, not root.
RUN useradd --system --uid 10001 app && mkdir -p /models && chown app /models && chmod +x entrypoint.sh
USER app

EXPOSE 8000
ENTRYPOINT ["./entrypoint.sh"]
