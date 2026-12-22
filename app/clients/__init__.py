"""
Exceptions for individual clients: one package per client, picked by the crawl job's user_id.

A client package has:
- USER_IDS: its users on staging and on production
- MAX_DOCUMENTS: its limit of downloaded documents, instead of MAX_DOCUMENTS from the environment
- PARALLEL_PAGES: how many pages are crawled at once, instead of crawl4ai's 20
- keep_document(link, today): whether a linked document is worth downloading

Clients not listed here are crawled like everyone else.
"""
from __future__ import annotations

from types import ModuleType
from uuid import UUID

from app.clients import mestocernosice

CLIENTS: list[ModuleType] = [mestocernosice]


def find_client(user_id: UUID) -> ModuleType | None:
    return next((client for client in CLIENTS if user_id in client.USER_IDS), None)
