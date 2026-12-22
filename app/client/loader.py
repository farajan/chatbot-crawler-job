"""
Find the rules of a crawl job's client: one YAML file per client in clients/, picked by the job's user_id.

Clients without a file get the defaults, the same crawl as without this feature.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import yaml

from app.client.rules import ClientRules, DocumentRules

logger = logging.getLogger("crawler")

CLIENTS_DIR = Path(__file__).resolve().parent.parent.parent / "clients"


@dataclass(frozen=True)
class Client:
    name: str  # file name without .yaml
    rules: ClientRules


def find_document_rules(user_id: UUID | None, directory: Path = CLIENTS_DIR) -> DocumentRules:
    """Never raises: broken client files are logged and the crawl goes on with the defaults."""
    try:
        client = load_clients(directory).get(user_id)
    except Exception:
        logger.exception("Client files in %s could not be read, crawling with the defaults", directory)
        return DocumentRules()

    if client is None:
        return DocumentRules()
    logger.info("Client rules of user %s from clients/%s.yaml", user_id, client.name)
    return client.rules.documents


def load_clients(directory: Path = CLIENTS_DIR) -> dict[UUID, Client]:
    """Raises on an invalid file and on a user listed in two files."""
    clients: dict[UUID, Client] = {}
    for path in sorted(directory.glob("*.yaml")):
        client = Client(name=path.stem, rules=ClientRules.model_validate(yaml.safe_load(path.read_text("utf-8"))))
        for user_id in client.rules.user_ids:
            if user_id in clients:
                raise ValueError(f"User {user_id} is in both {clients[user_id].name}.yaml and {path.name}")
            clients[user_id] = client
    return clients
