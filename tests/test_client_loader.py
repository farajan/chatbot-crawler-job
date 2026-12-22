import logging
import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.client.loader import CLIENTS_DIR, find_document_rules, load_clients
from app.client.rules import DocumentRules

USER_ID = uuid.UUID("019d595a-60fa-738f-9cc4-a88be31ab16f")


def write(directory: Path, name: str, text: str) -> None:
    (directory / f"{name}.yaml").write_text(text, "utf-8")


def test_every_client_file_is_valid():
    assert load_clients(CLIENTS_DIR), "clients/ has no client file"


def test_finds_the_rules_by_user_id(tmp_path):
    write(tmp_path, "obec", f"user_ids: ['{USER_ID}']\ndocuments:\n  max_documents: 5\n")

    assert find_document_rules(USER_ID, tmp_path).max_documents == 5


def test_other_users_get_the_defaults(tmp_path):
    write(tmp_path, "obec", f"user_ids: ['{USER_ID}']\ndocuments:\n  max_documents: 5\n")

    assert find_document_rules(uuid.uuid4(), tmp_path) == DocumentRules()
    assert find_document_rules(None, tmp_path) == DocumentRules()


def test_patterns_are_normalized(tmp_path):
    write(tmp_path, "obec", f"user_ids: ['{USER_ID}']\ndocuments:\n  exclude_pages: ['https://www.Obec.cz/Archiv*']\n")

    assert find_document_rules(USER_ID, tmp_path).exclude_pages == ["obec.cz/archiv*"]


def test_a_typo_in_a_rule_is_an_error(tmp_path):
    write(tmp_path, "obec", f"user_ids: ['{USER_ID}']\ndocuments:\n  exclude_page: ['obec.cz/*']\n")

    with pytest.raises(ValidationError):
        load_clients(tmp_path)


def test_a_user_in_two_files_is_an_error(tmp_path):
    write(tmp_path, "obec-a", f"user_ids: ['{USER_ID}']\n")
    write(tmp_path, "obec-b", f"user_ids: ['{USER_ID}']\n")

    with pytest.raises(ValueError, match="obec-a.yaml and obec-b.yaml"):
        load_clients(tmp_path)


def test_broken_files_mean_the_defaults(tmp_path, caplog):
    write(tmp_path, "obec", "user_ids: [not-a-uuid]\n")

    with caplog.at_level(logging.ERROR):
        assert find_document_rules(USER_ID, tmp_path) == DocumentRules()
    assert "could not be read" in caplog.text
