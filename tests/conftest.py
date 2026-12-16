"""Fixtures for Monitor for Cloudflare tests.

All data is synthetic and modelled on real API answers of a Free plan zone:
example.com, documentation IP ranges (RFC 5737/3849) and made-up ids.
"""

from __future__ import annotations

from collections.abc import Generator
import copy
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.monitor_for_cloudflare.api import (
    API_URL,
    GRAPHQL_URL,
    STATUS_URL,
    TRACE_URL,
    CertificateInfo,
)
from custom_components.monitor_for_cloudflare.const import (
    CONF_API_TOKEN,
    DOMAIN,
    SUBENTRY_SITE,
)
from custom_components.monitor_for_cloudflare.coordinator import (
    ACCOUNT_FEATURES,
)

TOKEN = "test-token-0123456789"
TOKEN_ID = "0000aaaa1111bbbb2222cccc3333dddd"
ZONE_ID = "1111aaaa2222bbbb3333cccc4444dddd"
ACCOUNT_ID = "9999aaaa8888bbbb7777cccc6666dddd"
SITE_URL = "https://example.com/"
ZONE_URL = f"{API_URL}/zones/{ZONE_ID}"

ZONE_PERMISSIONS = [
    "#analytics:read",
    "#cache_purge:edit",
    "#dns_records:read",
    "#dns_records:edit",
    "#ssl:read",
    "#zone:read",
    "#zone_settings:read",
    "#zone_settings:edit",
]


def zone(**overrides: Any) -> dict[str, Any]:
    """Return a zone as /zones lists it."""
    data = {
        "id": ZONE_ID,
        "name": "example.com",
        "status": "active",
        "paused": False,
        "type": "full",
        "development_mode": 0,
        "name_servers": ["ada.ns.cloudflare.com", "bob.ns.cloudflare.com"],
        "original_name_servers": ["ns1.example.net", "ns2.example.net"],
        "activated_on": "2026-12-09T20:24:09Z",
        "account": {"id": ACCOUNT_ID, "name": "Example account"},
        "permissions": list(ZONE_PERMISSIONS),
        "plan": {"id": "free", "name": "Free Website"},
    }
    data.update(overrides)
    return data


SETTINGS = [
    {"id": "ssl", "value": "strict"},
    {"id": "min_tls_version", "value": "1.2"},
    {"id": "tls_1_3", "value": "on"},
    {"id": "always_use_https", "value": "on"},
    {"id": "development_mode", "value": "off", "time_remaining": 0},
    {"id": "security_level", "value": "medium"},
]

DNSSEC = {
    "status": "active",
    "key_tag": 12345,
    "algorithm": "13",
    "ds": "example.com. 3600 IN DS 12345 13 2 ABCDEF",
}

DNS_RECORDS = [
    {
        "id": "r1",
        "type": "A",
        "name": "example.com",
        "content": "192.0.2.1",
        "proxied": True,
        "ttl": 1,
    },
    {
        "id": "r2",
        "type": "AAAA",
        "name": "example.com",
        "content": "2001:db8::1",
        "proxied": True,
        "ttl": 1,
    },
    {
        "id": "r3",
        "type": "CNAME",
        "name": "www.example.com",
        "content": "example.com",
        "proxied": True,
        "ttl": 1,
    },
    {
        "id": "r4",
        "type": "MX",
        "name": "example.com",
        "content": "mx.example.net",
        "proxied": False,
        "ttl": 3600,
        "priority": 10,
    },
    {
        "id": "r5",
        "type": "TXT",
        "name": "example.com",
        "content": "v=spf1 -all",
        "proxied": False,
        "ttl": 3600,
    },
]


def hour(offset: int, now: datetime) -> str:
    """Return the ISO time of the hour `offset` hours before the current one."""
    start = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=offset)
    return start.isoformat().replace("+00:00", "Z")


def traffic(now: datetime | None = None) -> dict[str, Any]:
    """Return a GraphQL traffic answer with two hourly groups and two days."""
    now = now or datetime.now(UTC)
    group = {
        "requests": 100,
        "cachedRequests": 25,
        "bytes": 2_000_000,
        "cachedBytes": 500_000,
        "threats": 3,
        "pageViews": 40,
        "encryptedRequests": 100,
        "responseStatusMap": [
            {"edgeResponseStatus": 200, "requests": 90},
            {"edgeResponseStatus": 404, "requests": 8},
            {"edgeResponseStatus": 502, "requests": 2},
        ],
        "countryMap": [
            {"clientCountryName": "NL", "requests": 80, "threats": 0},
            {"clientCountryName": "US", "requests": 20, "threats": 3},
        ],
    }
    today = now.date()
    return {
        "data": {
            "viewer": {
                "zones": [
                    {
                        "hours": [
                            {"dimensions": {"datetime": hour(2, now)}, "sum": group},
                            {"dimensions": {"datetime": hour(1, now)}, "sum": group},
                        ],
                        "days": [
                            {
                                "dimensions": {
                                    "date": (today - timedelta(days=1)).isoformat()
                                },
                                "uniq": {"uniques": 500},
                                "sum": {"requests": 9000, "pageViews": 1500},
                            },
                            {
                                "dimensions": {"date": today.isoformat()},
                                "uniq": {"uniques": 120},
                                "sum": {"requests": 200, "pageViews": 80},
                            },
                        ],
                    }
                ]
            }
        },
        "errors": None,
    }


def fw_event(ray: str, action: str = "block", minutes: int = 5) -> dict[str, Any]:
    """Return one raw firewall event."""
    when = datetime.now(UTC) - timedelta(minutes=minutes)
    return {
        "action": action,
        "source": "firewallCustom",
        "ruleId": "rule1",
        "description": "Block scanners" if action == "block" else "Challenge login",
        "clientCountryName": "US" if action == "block" else "DE",
        "clientRequestHTTPHost": "example.com",
        "clientRequestPath": "/.env",
        "datetime": when.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "rayName": ray,
    }


def firewall(events: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Return a GraphQL firewall answer."""
    if events is None:
        events = [
            fw_event("ray3", "managed_challenge", 1),
            fw_event("ray2", "block", 2),
            fw_event("ray1", "block", 3),
        ]
    return {"data": {"viewer": {"zones": [{"events": events}]}}, "errors": None}


STATUS = {
    "status": {"indicator": "minor", "description": "Partially Degraded Service"},
    "components": [
        {
            "id": "c1",
            "name": "Amsterdam, Netherlands - (AMS)",
            "status": "operational",
            "group": False,
        },
        {"id": "c2", "name": "Europe", "status": "partial_outage", "group": True},
        {"id": "c3", "name": "API", "status": "operational", "group": False},
        {
            "id": "c4",
            "name": "Dashboard",
            "status": "degraded_performance",
            "group": False,
        },
        {
            "id": "c5",
            "name": "Frankfurt, Germany - (FRA)",
            "status": "under_maintenance",
            "group": False,
        },
    ],
    "incidents": [
        {
            "name": "Elevated errors",
            "status": "investigating",
            "impact": "minor",
            "started_at": "2026-12-16T08:00:00Z",
            "shortlink": "https://stspg.io/x",
        },
        {"name": "Old one", "status": "resolved", "impact": "minor"},
    ],
    "scheduled_maintenances": [
        {
            "name": "FRA maintenance",
            "status": "in_progress",
            "scheduled_for": "2026-12-16T02:00:00Z",
            "scheduled_until": "2026-12-16T10:00:00Z",
        },
        {
            "name": "AMS maintenance",
            "status": "scheduled",
            "scheduled_for": "2026-12-20T02:00:00Z",
            "scheduled_until": "2026-12-20T06:00:00Z",
        },
    ],
}

FORBIDDEN = {
    "success": False,
    "errors": [{"code": 9109, "message": "Unauthorized to access requested resource"}],
    "result": None,
}
ACCOUNT_FORBIDDEN = {
    "success": False,
    "errors": [{"code": 10000, "message": "Authentication error"}],
    "result": None,
}


RADAR_ASN = 64500  # documentation ASN (RFC 5398)


def radar_series(last: float = 0.9, week_ago: float = 1.0) -> dict[str, Any]:
    """Return an hourly Radar series of 8 days, normalised to its maximum."""
    end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    stamps = [end - timedelta(hours=h) for h in range(8 * 24, 0, -1)]
    values = ["0.8"] * len(stamps)
    values[-1] = str(last)
    values[-1 - 7 * 24] = str(week_ago)
    return {
        "serie_0": {
            "timestamps": [t.isoformat().replace("+00:00", "Z") for t in stamps],
            "values": values,
        },
        "meta": {"lastUpdated": end.isoformat().replace("+00:00", "Z")},
    }


def radar_outage(location: str = "NL", active: bool = True) -> dict[str, Any]:
    """Return an outage annotation of one network in a country."""
    now = datetime.now(UTC)
    return {
        "id": "1",
        "description": "Example ISP had a fixed-line outage",
        "startDate": (now - timedelta(hours=2)).isoformat(),
        "endDate": None if active else (now - timedelta(hours=1)).isoformat(),
        "locations": [],
        "asns": [RADAR_ASN],
        "asnsDetails": [
            {
                "asn": str(RADAR_ASN),
                "name": "EXAMPLE-ISP",
                "location": {"code": location, "name": "Example"},
            }
        ],
        "scope": None,
        "linkedUrl": "https://radar.example.org/1",
        "outage": {"outageCause": "POWER_OUTAGE", "outageType": "NETWORK"},
    }


def ok(result: Any, pages: int = 1) -> dict[str, Any]:
    """Wrap a result like the v4 API does."""
    return {
        "success": True,
        "errors": [],
        "messages": [],
        "result": result,
        "result_info": {"page": 1, "total_pages": pages},
    }


class CloudflareMock:
    """Register the Cloudflare endpoints on the aiohttp mocker."""

    def __init__(self, aioclient_mock: AiohttpClientMocker) -> None:
        """Store the mocker and the default answers."""
        self.mock = aioclient_mock
        self.verify: dict[str, Any] = ok(
            {"id": TOKEN_ID, "status": "active", "expires_on": "2027-12-09T22:59:59Z"}
        )
        self.verify_status = 200
        self.zones: list[dict[str, Any]] = [zone()]
        self.settings: Any = ok(SETTINGS)
        self.settings_status = 200
        self.dnssec: Any = ok(DNSSEC)
        self.dns: Any = ok(DNS_RECORDS)
        self.certs: Any = FORBIDDEN
        self.certs_status = 403
        self.traffic: Any = traffic()
        self.firewall: Any = firewall()
        self.status: Any = STATUS
        self.status_code = 200
        self.account: dict[str, Any] = dict.fromkeys(ACCOUNT_FEATURES)
        self.site_status = 200
        self.site_headers = {
            "cf-cache-status": "DYNAMIC",
            "cf-ray": "abcdef0123456789-AMS",
            "server": "cloudflare",
        }
        self.site_text = "<html>Example Domain</html>"
        self.site_exc: BaseException | None = None
        self.radar_outages: list[dict[str, Any]] = [radar_outage()]
        self.radar_anomalies: list[dict[str, Any]] = []
        self.radar_status = 200

    def register(self) -> None:
        """(Re)register every endpoint."""
        m = self.mock
        m.clear_requests()
        m.get(
            f"{API_URL}/user/tokens/verify", json=self.verify, status=self.verify_status
        )
        m.get(f"{API_URL}/zones", json=ok(self.zones))
        m.get(f"{ZONE_URL}/settings", json=self.settings, status=self.settings_status)
        m.patch(f"{ZONE_URL}/settings/development_mode", json=ok({}))
        m.patch(f"{ZONE_URL}/settings/security_level", json=ok({}))
        m.post(f"{ZONE_URL}/purge_cache", json=ok({"id": ZONE_ID}))
        m.get(f"{ZONE_URL}/dnssec", json=self.dnssec)
        m.get(f"{ZONE_URL}/dns_records", json=self.dns)
        m.get(
            f"{ZONE_URL}/ssl/certificate_packs",
            json=self.certs,
            status=self.certs_status,
        )
        paths = {
            "tunnels": "cfd_tunnel",
            "turnstile": "challenges/widgets",
            "workers": "workers/scripts",
            "pages": "pages/projects",
        }
        for feature, path in paths.items():
            items = self.account[feature]
            if items is None:
                m.get(
                    f"{API_URL}/accounts/{ACCOUNT_ID}/{path}",
                    json=ACCOUNT_FORBIDDEN,
                    status=403,
                )
            else:
                m.get(f"{API_URL}/accounts/{ACCOUNT_ID}/{path}", json=ok(items))
        m.post(GRAPHQL_URL, side_effect=self._graphql)
        m.get(STATUS_URL, json=self.status, status=self.status_code)
        radar = f"{API_URL}/radar"
        m.get(TRACE_URL, text="fl=1\nip=192.0.2.10\nloc=NL\n")
        m.get(
            f"{radar}/entities/ip",
            json=ok({"ip": {"asn": str(RADAR_ASN), "asnOrgName": "Example ISP"}}),
            status=self.radar_status,
        )
        m.get(
            f"{radar}/entities/asns/{RADAR_ASN}",
            json=ok({"asn": {"asn": RADAR_ASN, "name": "Example ISP (options)"}}),
        )
        m.get(
            f"{radar}/annotations/outages",
            json=ok({"annotations": self.radar_outages}),
            status=self.radar_status,
        )
        m.get(
            f"{radar}/traffic_anomalies",
            json=ok({"trafficAnomalies": self.radar_anomalies}),
            status=self.radar_status,
        )
        m.get(
            f"{radar}/http/timeseries",
            json=ok(radar_series()),
            status=self.radar_status,
        )
        m.get(
            f"{radar}/netflows/timeseries",
            json=ok(radar_series(1.1, 1.0)),
            status=self.radar_status,
        )
        if self.site_exc is not None:
            m.get(SITE_URL, exc=self.site_exc)
        else:
            m.get(
                SITE_URL,
                text=self.site_text,
                status=self.site_status,
                headers=self.site_headers,
            )

    async def _graphql(self, method: str, url: Any, data: Any) -> Any:
        from pytest_homeassistant_custom_component.test_util.aiohttp import (  # noqa: PLC0415
            AiohttpClientMockResponse,
        )

        query = (data or {}).get("query", "") if isinstance(data, dict) else ""
        body = self.firewall if "firewallEventsAdaptive" in query else self.traffic
        return AiohttpClientMockResponse(method, url, json=copy.deepcopy(body))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable custom integrations in all tests."""


@pytest.fixture(autouse=True)
def tls_certificate() -> Generator[Any]:
    """Never open a real TLS connection."""
    info = CertificateInfo(
        expires=datetime(2027, 3, 1, 12, 0, tzinfo=UTC),
        issuer="Google Trust Services",
        hosts=["example.com", "*.example.com"],
        source="tls",
    )
    with patch(
        "custom_components.monitor_for_cloudflare.coordinator.async_tls_certificate",
        return_value=info,
    ) as mock:
        yield mock


@pytest.fixture
def cf(aioclient_mock: AiohttpClientMocker) -> CloudflareMock:
    """Return the registered Cloudflare mock."""
    mock = CloudflareMock(aioclient_mock)
    mock.register()
    return mock


@pytest.fixture
def entry() -> MockConfigEntry:
    """Return a config entry with one website."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="example.com",
        unique_id=TOKEN_ID,
        data={CONF_API_TOKEN: TOKEN},
        subentries_data=[
            ConfigSubentryData(
                subentry_type=SUBENTRY_SITE,
                title="example.com",
                unique_id=SITE_URL,
                data={
                    "url": SITE_URL,
                    "keyword": "",
                    "expected_status": "200",
                    "timeout": 10,
                    "failure_threshold": 2,
                    "check_interval": 60,
                    "follow_redirects": True,
                },
            )
        ],
    )


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> MockConfigEntry:
    """Add and set up the entry."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
