"""
Exceptions raised while crawling documents linked from a website.

`transient` decides what happens to an already stored version of the document:
- True: the document may still exist (timeout, server error, broken environment), so the stored version stays fresh.
- False: the document is gone or unreadable, so the stored version goes stale on its own.
"""
from __future__ import annotations


class DocumentError(Exception):
    def __init__(self, message: str, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


class DownloadError(DocumentError):
    """The document could not be downloaded."""


class FileCheckError(DocumentError):
    """The downloaded file is not the document the link promised. Always permanent."""

    def __init__(self, message: str) -> None:
        super().__init__(message, transient=False)


class ExtractionError(DocumentError):
    """No text could be extracted from the document."""
