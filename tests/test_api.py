"""Tests for the API helpers that the entities do not reach."""

from __future__ import annotations

import ssl
from typing import Any, ClassVar
from unittest.mock import MagicMock, patch

import pytest

from custom_components.monitor_for_cloudflare.api import (
    CloudflareClient,
    CloudflarePermissionError,
    async_tls_certificate,
    certificate_from_packs,
    parse_time,
)
from custom_components.monitor_for_cloudflare.coordinator import dns_diff

from .conftest import API_URL


async def test_paging(aioclient_mock: Any) -> None:
    """Paged lists are followed to the last page."""
    session = MagicMock()

    pages = iter(
        [
            {"success": True, "result": [{"id": 1}], "result_info": {"total_pages": 2}},
            {"success": True, "result": [{"id": 2}], "result_info": {"total_pages": 2}},
        ]
    )

    class Resp:
        status = 200
        headers: ClassVar[dict[str, str]] = {}

        async def json(self, content_type: Any = None) -> Any:
            return next(pages)

        async def __aenter__(self) -> Resp:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

    session.request = MagicMock(return_value=Resp())
    client = CloudflareClient(session, "t", "ua")
    assert await client.async_list_zones() == [{"id": 1}, {"id": 2}]
    assert client.request_count == 2


async def test_permission_on_404(aioclient_mock: Any) -> None:
    """A 404 with a routing code counts as 'not allowed'."""
    from homeassistant.helpers.aiohttp_client import (  # noqa: PLC0415
        async_get_clientsession,
    )

    aioclient_mock.get(
        f"{API_URL}/zones/z/dnssec",
        status=404,
        json={"success": False, "errors": [{"code": 7003, "message": "no route"}]},
    )
    client = CloudflareClient(MagicMock(), "t", "ua")
    client._session = aioclient_mock.create_session(MagicMock())
    with pytest.raises(CloudflarePermissionError):
        await client.async_dnssec("z")
    del async_get_clientsession


async def test_tls_certificate() -> None:
    """The served certificate is read from the TLS connection."""
    writer = MagicMock()
    writer.get_extra_info.return_value = {
        "notAfter": "Mar  1 12:00:00 2027 GMT",
        "issuer": (
            (("countryName", "US"),),
            (("organizationName", "Google Trust Services"),),
        ),
        "subjectAltName": (("DNS", "example.com"), ("DNS", "*.example.com")),
    }

    async def fake_open(*args: Any, **kwargs: Any) -> tuple[Any, Any]:
        return MagicMock(), writer

    with patch("asyncio.open_connection", fake_open):
        info = await async_tls_certificate("example.com", ssl.create_default_context())
    assert info.expires.year == 2027
    assert info.issuer == "Google Trust Services"
    assert info.hosts == ["example.com", "*.example.com"]
    writer.close.assert_called_once()

    writer.get_extra_info.return_value = {}
    with patch("asyncio.open_connection", fake_open), pytest.raises(ssl.SSLError):
        await async_tls_certificate("example.com", ssl.create_default_context())


def test_certificate_from_packs() -> None:
    """Only active packs count; none gives None."""
    assert certificate_from_packs([]) is None
    assert certificate_from_packs([{"status": "expired", "certificates": []}]) is None


def test_parse_time() -> None:
    """Times with and without zone, and garbage."""
    assert parse_time(None) is None
    assert parse_time("nonsense") is None
    assert parse_time("2027-01-01T00:00:00").tzinfo is not None


def test_dns_diff_unchanged() -> None:
    """Identical lists give no changes."""
    records = [{"id": "a", "type": "A", "content": "192.0.2.1"}]
    assert dns_diff(records, records) == []
