import asyncio

import pytest

from app.document.public_host import ensure_public_host
from app.exception.document_exceptions import DownloadError


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/a.pdf",
        "http://localhost/a.pdf",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.1/a.pdf",
        "http://[::ffff:10.0.0.1]/a.pdf",
        "http://[::1]/a.pdf",
    ],
)
def test_rejects_non_public_addresses(url):
    with pytest.raises(DownloadError) as error:
        asyncio.run(ensure_public_host(url))
    assert error.value.transient is False


def test_rejects_other_schemes():
    with pytest.raises(DownloadError):
        asyncio.run(ensure_public_host("file:///etc/passwd"))


def test_accepts_public_address():
    asyncio.run(ensure_public_host("https://1.1.1.1/a.pdf"))
