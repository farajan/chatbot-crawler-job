# Chatbot Crawler Job

Kubernetes Job that crawls a website and stores pages in PostgreSQL. Created programmatically by a Spring Boot backend via the K8s API.

After the page crawl, documents linked from the crawled pages are downloaded and their text is stored as further
crawl pages (skipped when `MAX_PAGES` is 1 or `CRAWL_DOCUMENTS` is `false`). A failure of the documents never fails
the job. Each document is read in a short-lived child process with a hard timeout and its own memory limit.
Supported formats: PDF, DOCX, DOC, ODT, XLSX, XLS, ODS, PPTX, RTF, TXT, MD, CSV. See `document-formats-plan.md`.

The browser does not load images; the chatbot reads only text. When the site is down, the crawl of pages waits
5 minutes after every 10 failed pages in a row (no answer or 5xx) and ends when no page has succeeded for an hour.

Clients that need special care have their own package in `app/clients/`, picked by the crawl job's `user_id`: the pace
of their site (one page at a time, at most one every few seconds), pages not worth crawling, which documents to keep
and their own document limit.

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `CRAWL_JOB_ID` | yes | — | UUID of the crawl job to execute |
| `MAX_DEPTH` | no | `5` | Maximum crawl depth |
| `MAX_PAGES` | no | `2000` | Maximum number of pages to crawl |
| `CRAWL_DOCUMENTS` | no | `true` | Download documents linked from crawled pages |
| `MAX_DOCUMENTS` | no | `1000` | Maximum number of linked documents to download per run; new documents go first |
| `MAX_DOCUMENT_FAILURES_IN_ROW` | no | `50` | Temporary failures in a row (site down) that stop the document downloads |
| `MAX_DOCUMENT_BYTES` | no | `26214400` | Maximum size of one document (25 MiB) |
| `MAX_DOCUMENT_UNPACKED_BYTES` | no | `104857600` | Maximum unpacked size of ZIP based formats (100 MiB) |
| `MAX_DOCUMENT_PAGES` | no | `100` | Maximum number of PDF pages (or slides) extracted from one document |
| `MAX_DOCUMENT_TABLE_ROWS` | no | `2000` | Maximum number of table rows read from one document |
| `MAX_DOCUMENT_CHARACTERS` | no | `200000` | Maximum text length of one document |
| `DOCUMENT_TIMEOUT_SECONDS` | no | `60` | Timeout for downloading one document, and again for extracting its text |
| `DOCUMENTS_TOTAL_TIMEOUT_SECONDS` | no | `7200` | Time budget for the whole document pass (2 h) |
| `DB_HOST` | no | `127.0.0.1` | PostgreSQL host (K8s ConfigMap) |
| `DB_PORT` | no | `5432` | PostgreSQL port |
| `DB_NAME` | no | `chatbot` | Database name |
| `DB_USER` | no | `chatbot` | Database user |
| `DB_PASSWORD` | no | `postgres` | Database password (K8s Secret) |

## Local Run

Defaults are in `.env.localhost` — no manual env setup needed:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m app.main
```

DOC documents need the `antiword` program (in the Docker image; on Linux `apt install antiword`). Without it they fail
as a temporary error and the rest of the crawl goes on.

PDF text is read without OCR: scanned documents fail. So do documents whose fonts have no map to Unicode and
whose text therefore comes out as garbage, unless the glyphs are named after Windows-1250 bytes (old Windows
printer drivers); those are repaired.

## Tests

Unit tests run without a database and without network:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Test fixtures are generated from `tests/fixtures/source` by `tests/fixtures/generate.sh` (LibreOffice in Docker).

## Docker

```bash
docker build -t chatbot-crawler-job .
docker run --rm \
  -e CRAWL_JOB_ID=<uuid> \
  -e DB_HOST=host.docker.internal \
  --shm-size=256m \
  chatbot-crawler-job
```

## Kubernetes

The Spring Boot backend creates a K8s Job with this image. Configuration sources:

- **ConfigMap** — `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`
- **Secret** (`secretKeyRef`) — `DB_PASSWORD`
- **Job spec** (per execution) — `CRAWL_JOB_ID`, `MAX_DEPTH`, `MAX_PAGES`
- Mount `/dev/shm` as `emptyDir` with `medium: Memory` for Chromium stability
- `backoffLimit` controls retry behavior (exit code 0 = success, non-zero = failure)
