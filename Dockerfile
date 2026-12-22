FROM mcr.microsoft.com/playwright/python:v1.58.0-noble

WORKDIR /app

# antiword reads DOC (Word 97-2003) documents.
# tini runs as PID 1: it reaps processes killed after an extraction timeout and forwards signals to Python.
RUN apt-get update \
    && apt-get install -y --no-install-recommends antiword tini \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --timeout=120 -r requirements.txt

COPY app/ ./app/
COPY clients/ ./clients/

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "app.main"]
