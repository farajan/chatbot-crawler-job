#!/bin/bash
# Regenerates the binary test fixtures from tests/fixtures/source with LibreOffice in Docker.
# The generated files are committed; run this only when the sources change.
set -euo pipefail

FIXTURES_DIR="$(cd "$(dirname "$0")" && pwd)"

docker run --rm -v "$FIXTURES_DIR:/fixtures" ubuntu:noble bash -euo pipefail -c '
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
    libreoffice-writer-nogui libreoffice-calc-nogui fonts-dejavu-core >/dev/null
  cd /tmp
  cp /fixtures/source/sample.html /fixtures/source/sample.csv .

  # Text documents: HTML -> ODT (Writer) -> the other formats
  soffice --headless --infilter="HTML (StarWriter)" --convert-to odt sample.html >/dev/null
  soffice --headless --convert-to pdf sample.odt >/dev/null
  soffice --headless --convert-to docx sample.odt >/dev/null
  soffice --headless --convert-to doc sample.odt >/dev/null
  soffice --headless --convert-to rtf sample.odt >/dev/null

  # Spreadsheets: CSV (semicolon, UTF-8) -> the spreadsheet formats
  soffice --headless --infilter=CSV:59,34,76,1 --convert-to xlsx sample.csv >/dev/null
  soffice --headless --infilter=CSV:59,34,76,1 --convert-to xls sample.csv >/dev/null
  soffice --headless --infilter=CSV:59,34,76,1 --convert-to ods sample.csv >/dev/null

  cp sample.odt sample.pdf sample.docx sample.doc sample.rtf sample.xlsx sample.xls sample.ods /fixtures/
'
ls -l "$FIXTURES_DIR"
