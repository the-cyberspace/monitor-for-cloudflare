"""Tests for the zone, traffic, firewall, account and status entities."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import Event, HomeAssistant
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.monitor_for_cloudflare.const import (
    EVENT_DNS_CHANGED,
    EVENT_FIREWALL,
)

from .conftest import DNS_RECORDS, CloudflareMock, firewall, fw_event, ok, setup


def state(hass: HomeAssistant, entity_id: str) -> Any:
    """Return a state that must exist."""
    found = hass.states.get(entity_id)
    assert found is not None, entity_id
    return found


async def test_zone_sensors(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Zone configuration becomes sensors."""
    await setup(hass, entry)
    assert state(hass, "sensor.example_com_zone_status").state == "active"
    assert state(hass, "sensor.example_com_plan").state == "Free Website"
    assert state(hass, "sensor.example_com_dnssec").state == "active"
    assert state(hass, "sensor.example_com_ssl_mode").state == "strict"
    tls = state(hass, "sensor.example_com_minimum_tls_version")
    assert tls.state == "1.2"
    assert tls.attributes["tls_1_3"] == "on"
    records = state(hass, "sensor.example_com_dns_records")
    assert records.state == "5"
    assert records.attributes["by_type"]["A"] == 1
    assert state(hass, "sensor.example_com_proxied_dns_records").state == "3"
    assert state(hass, "sensor.example_com_dns_only_records").state == "2"
    cert = state(hass, "sensor.example_com_edge_certificate_expiry")
    assert cert.state == "2027-03-01T12:00:00+00:00"
    assert cert.attributes["source"] == "tls"
    assert state(hass, "binary_sensor.example_com_zone_problem").state == "off"
    assert state(hass, "binary_sensor.example_com_always_use_https").state == "on"
    # Editable settings are a switch and a select, not a sensor.
    assert hass.states.get("sensor.example_com_security_level") is None
    assert state(hass, "select.example_com_security_level").state == "medium"
    assert state(hass, "switch.example_com_development_mode").state == "off"
    assert state(hass, "button.example_com_purge_cache")


async def test_read_only_token(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Without edit rights the settings are read-only entities."""
    cf.zones[0]["permissions"] = [
        "#zone:read",
        "#zone_settings:read",
        "#dns_records:read",
        "#analytics:read",
    ]
    cf.register()
    await setup(hass, entry)
    assert state(hass, "sensor.example_com_security_level").state == "medium"
    assert state(hass, "binary_sensor.example_com_development_mode").state == "off"
    assert hass.states.get("select.example_com_security_level") is None
    assert hass.states.get("button.example_com_purge_cache") is None


async def test_certificate_from_api(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry, tls_certificate
) -> None:
    """With SSL read rights the certificate comes from the API."""
    cf.certs_status = 200
    cf.certs = ok(
        [
            {"status": "pending_validation", "certificates": []},
            {
                "status": "active",
                "certificate_authority": "google",
                "hosts": ["example.com"],
                "certificates": [
                    {
                        "expires_on": "2027-02-01T00:00:00Z",
                        "issuer": "GoogleTrustServices",
                    },
                    {"expires_on": "2027-01-15T00:00:00Z", "hosts": ["*.example.com"]},
                    {"expires_on": None},
                ],
            },
        ]
    )
    cf.register()
    await setup(hass, entry)
    cert = state(hass, "sensor.example_com_edge_certificate_expiry")
    assert cert.state == "2027-01-15T00:00:00+00:00"
    assert cert.attributes["source"] == "api"
    assert cert.attributes["issuer"] == "google"
    tls_certificate.assert_not_called()


async def test_certificate_unknown(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry, tls_certificate
) -> None:
    """A failing TLS handshake leaves the sensor unknown."""
    tls_certificate.side_effect = OSError("refused")
    await setup(hass, entry)
    cert = state(hass, "sensor.example_com_edge_certificate_expiry")
    assert cert.state == "unknown"
    assert "source" not in cert.attributes


async def test_traffic_sensors(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """GraphQL totals become sensors with the right units."""
    await setup(hass, entry)
    requests = state(hass, "sensor.example_com_requests_24h")
    assert requests.state == "200"
    assert requests.attributes["status_classes"] == {"2xx": 180, "4xx": 16, "5xx": 4}
    assert requests.attributes["top_countries"]["NL"] == 160
    assert state(hass, "sensor.example_com_requests_last_hour").state == "100"
    cached = state(hass, "sensor.example_com_cached_requests_24h")
    assert cached.state == "25.0"
    assert cached.attributes["unit_of_measurement"] == "%"
    bandwidth = state(hass, "sensor.example_com_bandwidth_24h")
    assert float(bandwidth.state) == 4.0
    assert bandwidth.attributes["unit_of_measurement"] == "MB"
    assert state(hass, "sensor.example_com_cached_bandwidth_24h").state == "25.0"
    assert state(hass, "sensor.example_com_threats_24h").state == "6"
    assert state(hass, "sensor.example_com_page_views_24h").state == "80"
    visitors = state(hass, "sensor.example_com_unique_visitors_today")
    assert visitors.state == "120"
    assert visitors.attributes["yesterday"] == 500
    assert state(hass, "sensor.example_com_client_errors_4xx_24h").state == "8.0"
    assert state(hass, "sensor.example_com_server_errors_5xx_24h").state == "2.0"
    assert state(hass, "sensor.example_com_encrypted_requests_24h").state == "100.0"


async def test_traffic_empty(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """No traffic gives zero counts and unknown percentages."""
    cf.traffic = {"data": {"viewer": {"zones": [{"hours": [], "days": []}]}}}
    cf.register()
    await setup(hass, entry)
    assert state(hass, "sensor.example_com_requests_24h").state == "0"
    assert state(hass, "sensor.example_com_cached_requests_24h").state == "unknown"
    assert state(hass, "sensor.example_com_cached_bandwidth_24h").state == "unknown"
    assert state(hass, "sensor.example_com_requests_last_hour").state == "unknown"


async def test_firewall(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Firewall counts, attributes and new-event notifications."""
    fired = async_capture_events(hass, EVENT_FIREWALL)
    await setup(hass, entry)
    blocked = state(hass, "sensor.example_com_firewall_blocked_24h")
    assert blocked.state == "2"
    assert blocked.attributes["top_rule"] == "Block scanners"
    assert blocked.attributes["top_country"] == "US"
    assert blocked.attributes["truncated"] is False
    assert state(hass, "sensor.example_com_firewall_challenged_24h").state == "1"
    last = state(hass, "sensor.example_com_last_firewall_event")
    assert last.attributes["action"] == "managed_challenge"
    assert "clientIP" not in last.attributes
    # The first poll is the baseline: no events.
    assert fired == []
    assert state(hass, "event.example_com_firewall").state == "unknown"

    cf.firewall = firewall(
        [fw_event("ray5", "block", 0), fw_event("ray4", "challenge", 1)]
        + firewall()["data"]["viewer"]["zones"][0]["events"]
    )
    cf.register()
    freezer.tick(timedelta(minutes=16))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [e.data["ray"] for e in fired] == ["ray4", "ray5"]
    event = state(hass, "event.example_com_firewall")
    assert event.attributes["event_type"] == "block"
    assert event.attributes["ray"] == "ray5"


async def test_dns_changes(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Added, changed and removed records fire events."""
    fired: list[Event] = async_capture_events(hass, EVENT_DNS_CHANGED)
    await setup(hass, entry)
    records = [dict(r) for r in DNS_RECORDS if r["id"] != "r5"]
    records[0]["content"] = "192.0.2.99"
    records.append(
        {
            "id": "r6",
            "type": "A",
            "name": "new.example.com",
            "content": "192.0.2.6",
            "proxied": False,
            "ttl": 1,
        }
    )
    cf.dns = ok(records)
    cf.register()
    freezer.tick(timedelta(minutes=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    changes = {e.data["change"]: e.data for e in fired}
    assert changes["record_changed"]["old_content"] == "192.0.2.1"
    assert changes["record_added"]["name"] == "new.example.com"
    assert changes["record_removed"]["type"] == "TXT"
    event = state(hass, "event.example_com_dns_change")
    assert event.attributes["event_type"] in {
        "record_added",
        "record_changed",
        "record_removed",
    }
    assert (
        len(state(hass, "sensor.example_com_dns_records").attributes["last_changes"])
        == 3
    )


async def test_token_and_account_features(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Account features appear only when the token may read them."""
    cf.account["tunnels"] = [
        {"name": "home", "status": "healthy"},
        {"name": "lab", "status": "degraded"},
    ]
    cf.account["pages"] = [
        {"name": "docs", "latest_deployment": {"latest_stage": {"status": "success"}}}
    ]
    cf.account["turnstile"] = [{"name": "contact", "mode": "managed"}]
    cf.register()
    await setup(hass, entry)
    token = state(hass, "sensor.example_com_account_token_expiry")
    assert token.state == "2027-12-09T22:59:59+00:00"
    assert token.attributes["missing_permissions"]["account"] == [
        "Account → Workers Scripts → Read"
    ]
    tunnels = state(hass, "sensor.example_com_account_tunnels")
    assert tunnels.state == "2"
    assert tunnels.attributes["healthy"] == 1
    problem = state(hass, "binary_sensor.example_com_account_tunnel_problem")
    assert problem.state == "on"
    assert problem.attributes["unhealthy"] == ["lab"]
    assert state(hass, "sensor.example_com_account_pages_projects").attributes[
        "projects"
    ] == {"docs": "success"}
    assert state(hass, "sensor.example_com_account_turnstile_widgets").state == "1"
    assert hass.states.get("sensor.example_com_account_workers") is None


async def test_account_features_refresh(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Allowed features refresh every poll; a later 403 makes them unavailable."""
    cf.account["workers"] = [{"id": "w1"}]
    cf.register()
    await setup(hass, entry)
    assert state(hass, "sensor.example_com_account_workers").state == "1"
    cf.account["workers"] = None
    cf.register()
    freezer.tick(timedelta(minutes=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state(hass, "sensor.example_com_account_workers").state == "unavailable"


async def test_status_page(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Status page indicator, components, incidents and maintenance."""
    await setup(hass, entry)
    overall = state(hass, "sensor.cloudflare_status_platform_status")
    assert overall.state == "minor"
    assert len(overall.attributes["scheduled_maintenances"]) == 2
    assert (
        state(hass, "sensor.cloudflare_status_amsterdam_netherlands_ams").state
        == "operational"
    )
    assert state(hass, "sensor.cloudflare_status_europe").state == "partial_outage"
    assert (
        state(hass, "sensor.cloudflare_status_dashboard").state
        == "degraded_performance"
    )
    incident = state(hass, "binary_sensor.cloudflare_status_incident")
    assert incident.state == "on"
    assert incident.attributes["count"] == 1
    maintenance = state(hass, "binary_sensor.cloudflare_status_maintenance_in_progress")
    assert maintenance.state == "on"
    assert maintenance.attributes["items"][0]["name"] == "FRA maintenance"


async def test_status_component_gone(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A component that disappears, or an unknown state, is handled."""
    await setup(hass, entry)
    cf.status = {
        "status": {"indicator": "weird"},
        "components": [{"name": "Europe", "status": "something_new"}],
    }
    cf.register()
    freezer.tick(timedelta(minutes=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state(hass, "sensor.cloudflare_status_platform_status").state == "unknown"
    assert state(hass, "sensor.cloudflare_status_europe").state == "unknown"
    assert state(hass, "sensor.cloudflare_status_api").state == "unavailable"
    assert state(hass, "binary_sensor.cloudflare_status_incident").state == "off"


async def test_zone_disappears(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Entities of a zone the token can no longer see become unavailable."""
    await setup(hass, entry)
    cf.zones = []
    cf.register()
    freezer.tick(timedelta(minutes=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state(hass, "sensor.example_com_zone_status").state == "unavailable"
    assert state(hass, "switch.example_com_development_mode").state == "unavailable"
