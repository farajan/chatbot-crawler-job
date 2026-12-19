FROM mcr.microsoft.com/playwright/python:v1.58.0-noble

WORKDIR /app

# catdoc reads DOC (Word 97-2003) documents
RUN apt-get update \
    && apt-get install -y --no-install-recommends catdoc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --timeout=120 -r requirements.txt

COPY app/ ./app/

CMD ["python", "-m", "app.main"]
