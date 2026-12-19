"""
Download documents over HTTP into temporary files.

Knows nothing about document formats: it only respects robots.txt, follows redirects safely
(every hop must point to a public address) and enforces the size limit.
"""
from __future__ import annotations

import asyncio
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urljoin

import httpx
from crawl4ai.utils import RobotsParser

from app.document.public_host import ensure_public_host
from app.exception.document_exceptions import DownloadError

MAX_REDIRECTS = 5
TRANSIENT_CLIENT_STATUSES = frozenset({408, 425, 429})


@dataclass(frozen=True)
class DownloadedFile:
    path: Path
    size: int
    content_type: str  # media type without parameters, lowercase; "" when the server sent none


class DocumentDownloader:
    """Use as an async context manager; it owns one HTTP client for all downloads."""

    def __init__(self, user_agent: str, max_bytes: int) -> None:
        self._user_agent = user_agent
        self._max_bytes = max_bytes
        self._robots_parser = RobotsParser()
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> DocumentDownloader:
        self._client = httpx.AsyncClient(headers={"User-Agent": self._user_agent}, follow_redirects=False)
        return self

    async def __aexit__(self, *exc_info) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def download(self, url: str, timeout_seconds: float) -> DownloadedFile:
        """Downloads the document into a temporary file; the caller deletes it."""
        try:
            async with asyncio.timeout(timeout_seconds):
                return await self._download(url)
        except TimeoutError as e:
            raise DownloadError(f"timed out after {timeout_seconds:.0f} s", transient=True) from e

    async def _download(self, url: str) -> DownloadedFile:
        if not await self._robots_parser.can_fetch(url, self._user_agent):
            raise DownloadError("disallowed by robots.txt", transient=False)

        response = await self._open_final_response(url)
        try:
            _check_status(response.status_code)
            _check_content_length(response, self._max_bytes)
            return await self._save(response)
        finally:
            await response.aclose()

    async def _open_final_response(self, url: str) -> httpx.Response:
        """Follows redirects by hand, so that every hop passes the public host check."""
        current_url = url
        for _ in range(MAX_REDIRECTS + 1):
            await ensure_public_host(current_url)
            response = await self._send(current_url)
            if not response.is_redirect:
                return response
            await response.aclose()
            current_url = _redirect_target(response)
        raise DownloadError(f"more than {MAX_REDIRECTS} redirects", transient=False)

    async def _send(self, url: str) -> httpx.Response:
        if self._client is None:
            raise RuntimeError("DocumentDownloader must be used as an async context manager")
        try:
            return await self._client.send(self._client.build_request("GET", url), stream=True)
        except httpx.TransportError as e:
            raise DownloadError(f"request failed: {e!r}", transient=True) from e

    async def _save(self, response: httpx.Response) -> DownloadedFile:
        fd, name = tempfile.mkstemp(prefix="crawl-document-")
        path = Path(name)
        try:
            with os.fdopen(fd, "wb") as file:
                size = await self._write_body(response, file)
        except BaseException:
            # Also on cancellation (timeout), so that no temporary files are left behind
            path.unlink(missing_ok=True)
            raise
        return DownloadedFile(path=path, size=size, content_type=_media_type(response))

    async def _write_body(self, response: httpx.Response, file: BinaryIO) -> int:
        """Streams the body into the file and returns its size."""
        size = 0
        try:
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > self._max_bytes:
                    raise DownloadError(f"larger than {self._max_bytes} bytes", transient=False)
                file.write(chunk)
        except httpx.TransportError as e:
            raise DownloadError(f"download interrupted: {e!r}", transient=True) from e
        return size


def _redirect_target(response: httpx.Response) -> str:
    location = response.headers.get("location")
    if not location:
        raise DownloadError("redirect without Location header", transient=False)
    return urljoin(str(response.url), location)


def _check_status(status_code: int) -> None:
    if status_code == 200:
        return
    transient = status_code >= 500 or status_code in TRANSIENT_CLIENT_STATUSES
    raise DownloadError(f"HTTP {status_code}", transient=transient)


def _check_content_length(response: httpx.Response, max_bytes: int) -> None:
    content_length = response.headers.get("content-length", "")
    if content_length.isdigit() and int(content_length) > max_bytes:
        raise DownloadError(f"Content-Length {content_length} exceeds {max_bytes} bytes", transient=False)


def _media_type(response: httpx.Response) -> str:
    return response.headers.get("content-type", "").split(";")[0].strip().lower()
