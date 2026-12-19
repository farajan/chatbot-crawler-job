"""
Download documents (PDF) over HTTP with size limits, robots.txt and SSRF protection.

URLs and redirects come from third-party websites while the job runs inside the cluster,
so every hop must resolve to a public IP address.
"""
from __future__ import annotations

import asyncio
import ipaddress
import os
import socket
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from crawl4ai.utils import RobotsParser

MAX_REDIRECTS = 5
PDF_MAGIC = b"%PDF-"
# PDF spec allows junk before the header; readers look for it within the first 1024 bytes
PDF_MAGIC_SEARCH_BYTES = 1024
PDF_CONTENT_TYPES = frozenset({"application/pdf", "application/x-pdf"})
# Servers often send downloads with a generic type; the magic bytes decide then
GENERIC_CONTENT_TYPES = frozenset({
    "",
    "application/octet-stream",
    "binary/octet-stream",
    "application/download",
    "application/force-download",
    "application/x-download",
})
TRANSIENT_CLIENT_STATUSES = frozenset({408, 425, 429})


class DocumentDownloadError(Exception):
    """
    transient=True means the document may still exist (timeout, 5xx, connection error),
    so an already stored version should stay fresh.
    """

    def __init__(self, message: str, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


@dataclass(frozen=True)
class DownloadedDocument:
    path: Path
    size: int


class DocumentDownloader:
    def __init__(self, user_agent: str, max_bytes: int, timeout_seconds: float) -> None:
        self._user_agent = user_agent
        self._max_bytes = max_bytes
        self._timeout_seconds = timeout_seconds
        self._robots_parser = RobotsParser()
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> DocumentDownloader:
        self._client = httpx.AsyncClient(
            headers={"User-Agent": self._user_agent},
            timeout=httpx.Timeout(self._timeout_seconds),
            follow_redirects=False,
        )
        return self

    async def __aexit__(self, *exc_info) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def download(self, url: str) -> DownloadedDocument:
        """Download a PDF into a temporary file; the caller is responsible for deleting it."""
        if self._client is None:
            raise RuntimeError("DocumentDownloader must be used as an async context manager")

        if not await self._robots_parser.can_fetch(url, self._user_agent):
            raise DocumentDownloadError("disallowed by robots.txt", transient=False)

        current_url = url
        for _ in range(MAX_REDIRECTS + 1):
            await _ensure_public_host(current_url)
            try:
                response = await self._client.send(self._client.build_request("GET", current_url), stream=True)
            except httpx.TransportError as e:
                raise DocumentDownloadError(f"request failed: {e!r}", transient=True) from e

            try:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        raise DocumentDownloadError("redirect without Location header", transient=False)
                    current_url = urljoin(str(response.url), location)
                    continue

                _check_status(response.status_code)
                _check_content_type(response)
                _check_content_length(response, self._max_bytes)
                return await self._save(response)
            finally:
                await response.aclose()

        raise DocumentDownloadError(f"more than {MAX_REDIRECTS} redirects", transient=False)

    async def _save(self, response: httpx.Response) -> DownloadedDocument:
        fd, name = tempfile.mkstemp(prefix="crawl-document-", suffix=".pdf")
        path = Path(name)
        try:
            size = 0
            head = bytearray()
            with os.fdopen(fd, "wb") as file:
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > self._max_bytes:
                        raise DocumentDownloadError(f"larger than {self._max_bytes} bytes", transient=False)
                    if len(head) < PDF_MAGIC_SEARCH_BYTES:
                        head += chunk[: PDF_MAGIC_SEARCH_BYTES - len(head)]
                    file.write(chunk)
            if PDF_MAGIC not in head:
                raise DocumentDownloadError("content is not a PDF", transient=False)
            return DownloadedDocument(path=path, size=size)
        except httpx.TransportError as e:
            path.unlink(missing_ok=True)
            raise DocumentDownloadError(f"download interrupted: {e!r}", transient=True) from e
        except BaseException:
            # Also on cancellation (timeout), so no temp files are left behind
            path.unlink(missing_ok=True)
            raise


def _check_status(status_code: int) -> None:
    if status_code == 200:
        return
    transient = status_code >= 500 or status_code in TRANSIENT_CLIENT_STATUSES
    raise DocumentDownloadError(f"HTTP {status_code}", transient=transient)


def _check_content_type(response: httpx.Response) -> None:
    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in PDF_CONTENT_TYPES and content_type not in GENERIC_CONTENT_TYPES:
        raise DocumentDownloadError(f"unexpected content type {content_type!r}", transient=False)


def _check_content_length(response: httpx.Response, max_bytes: int) -> None:
    content_length = response.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > max_bytes:
        raise DocumentDownloadError(f"Content-Length {content_length} exceeds {max_bytes} bytes", transient=False)


async def _ensure_public_host(url: str) -> None:
    """Reject URLs whose host resolves to a non-public address (cluster network, metadata service, …)."""
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise DocumentDownloadError(f"unsupported scheme {parsed.scheme!r}", transient=False)
    host = parsed.hostname
    if not host:
        raise DocumentDownloadError("URL without host", transient=False)

    try:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except ValueError as e:
        raise DocumentDownloadError(f"invalid URL: {e}", transient=False) from e
    except socket.gaierror as e:
        raise DocumentDownloadError(f"cannot resolve {host}: {e}", transient=True) from e

    for info in infos:
        address = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global or address.is_multicast:
            raise DocumentDownloadError(f"{host} resolves to non-public address {address}", transient=False)
