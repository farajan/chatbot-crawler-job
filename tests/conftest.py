"""
Unit tests run without a database and without network.

Settings need CRAWL_JOB_ID; tests never use it, but importing services reads the configuration.
"""
import os
from pathlib import Path

import pytest

os.environ.setdefault("CRAWL_JOB_ID", "00000000-0000-0000-0000-000000000000")

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES_DIR


@pytest.fixture
def limits():
    from app.document.extraction.model import ExtractionLimits

    return ExtractionLimits(max_pages=100, max_table_rows=2000, max_characters=200_000, command_timeout_seconds=60)
