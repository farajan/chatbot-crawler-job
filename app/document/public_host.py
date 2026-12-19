"""
SSRF protection: a document URL (and every redirect) must point to a public address.

URLs and redirects come from third-party websites while the job runs inside the cluster,
next to the database and the cloud metadata service.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import ParseResult, urlparse

from app.exception.document_exceptions import DownloadError


async def ensure_public_host(url: str) -> None:
    """Raises DownloadError unless every address of the URL's host is public."""
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise DownloadError(f"unsupported scheme {parsed.scheme!r}", transient=False)
    if not parsed.hostname:
        raise DownloadError("URL without host", transient=False)

    for address in await _resolve(parsed.hostname, _port(parsed, scheme)):
        if not _is_public(address):
            raise DownloadError(f"{parsed.hostname} resolves to non-public address {address}", transient=False)


async def _resolve(host: str, port: int) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise DownloadError(f"cannot resolve {host}: {e}", transient=True) from e
    # Strip the IPv6 zone index ("fe80::1%eth0")
    return [ipaddress.ip_address(str(info[4][0]).split("%")[0]) for info in infos]


def _port(parsed: ParseResult, scheme: str) -> int:
    try:
        port = parsed.port
    except ValueError as e:
        raise DownloadError(f"invalid port in URL: {e}", transient=False) from e
    if port is not None:
        return port
    return 443 if scheme == "https" else 80


def _is_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast
