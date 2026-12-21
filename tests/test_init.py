"""Tests for setup, unload, errors and repairs."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.monitor_for_cloudflare.api import CloudflareClient
from custom_components.monitor_for_cloudflare.const import DOMAIN, START_RETRY
from custom_components.monitor_for_cloudflare.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import CloudflareMock, ok, setup, zone


async def test_setup_and_unload(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry, hass_storage: dict
) -> None:
    """The entry loads, unloads (saving history) and can be removed."""
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    key = f"{DOMAIN}.{entry.entry_id}.{next(iter(entry.subentries))}"
    assert key in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert key not in hass_storage


async def test_auth_failure_starts_reauth(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """A revoked token stops the setup and asks for a new one."""
    cf.verify_status = 401
    cf.verify = {"success": False, "errors": [{"code": 1000, "message": "bad"}]}
    cf.register()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert flows and flows[0]["context"]["source"] == "reauth"


async def test_api_down_retries(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """A server error means retry later."""
    cf.verify_status = 503
    cf.register()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_api_error_without_permission_code(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """An unexpected API error in the first refresh is retried in the background."""
    cf.settings = {"success": False, "errors": [{"code": 1234, "message": "odd"}]}
    cf.settings_status = 400
    cf.register()
    await setup(hass, entry)
    # The start of Home Assistant is not held up: the entry is loaded, but the
    # entities wait for the first data.
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.example_com_zone_status") is None
    data = await async_get_config_entry_diagnostics(hass, entry)
    assert data["started"] is False
    # Still failing after START_RETRY seconds: the next try waits twice as long.
    freezer.tick(timedelta(seconds=START_RETRY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("sensor.example_com_zone_status") is None
    cf.settings = ok({})
    cf.settings_status = 200
    cf.register()
    freezer.tick(timedelta(seconds=START_RETRY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("sensor.example_com_zone_status") is None
    freezer.tick(timedelta(seconds=START_RETRY))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("sensor.example_com_zone_status").state == "active"
    assert entry.runtime_data.platforms_loaded
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_unload_while_starting(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """An entry that is still waiting for its first data unloads cleanly."""
    cf.traffic = {"data": None, "errors": [{"message": "internal"}]}
    cf.register()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert not entry.runtime_data.platforms_loaded
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_unload_cancels_running_start(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Unloading during the first refresh stops it before the platforms load."""
    entry.add_to_hass(hass)
    gate = asyncio.Event()
    original = CloudflareClient.async_list_zones

    async def slow(self: CloudflareClient) -> list[dict[str, Any]]:
        await gate.wait()
        return await original(self)

    with patch.object(CloudflareClient, "async_list_zones", slow):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED
        runtime = entry.runtime_data
        start = runtime.start
        assert start is not None and not start.done()
        assert await hass.config_entries.async_unload(entry.entry_id)
    assert start.cancelled()
    assert not runtime.platforms_loaded
    assert hass.states.get("sensor.example_com_zone_status") is None


async def test_auth_error_in_first_refresh(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry, aioclient_mock
) -> None:
    """A 401 after the token check starts reauth and stops the start."""
    cf.register()
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        "https://api.cloudflare.com/client/v4/user/tokens/verify", json=cf.verify
    )
    aioclient_mock.get(
        "https://api.cloudflare.com/client/v4/zones",
        status=401,
        json={"success": False, "errors": [{"code": 10000, "message": "auth"}]},
    )
    await setup(hass, entry)
    assert any(
        f["context"]["source"] == "reauth"
        for f in hass.config_entries.flow.async_progress()
    )
    assert not entry.runtime_data.platforms_loaded


async def test_invalid_json_retries(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry, aioclient_mock
) -> None:
    """Garbage from the API is a connection problem."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        "https://api.cloudflare.com/client/v4/user/tokens/verify", text="<html>"
    )
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_rate_limit(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry, aioclient_mock
) -> None:
    """HTTP 429 is a temporary failure."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        "https://api.cloudflare.com/client/v4/user/tokens/verify",
        status=429,
        headers={"Retry-After": "30"},
    )
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_missing_permissions_issue(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """A token without analytics/settings/DNS rights raises a repair."""
    cf.zones = [zone(permissions=["#zone:read"])]
    cf.settings = {"success": False, "errors": [{"code": 9109, "message": "no"}]}
    cf.settings_status = 403
    cf.dnssec = {"success": False, "errors": [{"code": 9109, "message": "no"}]}
    cf.dns = {"success": False, "errors": [{"code": 9109, "message": "no"}]}
    cf.register()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, f"missing_permissions_{entry.entry_id}"
    )
    assert issue is not None
    assert "Analytics" in issue.translation_placeholders["permissions"]
    # No traffic, DNS or settings entities, but the zone status is there.
    assert hass.states.get("sensor.example_com_requests_24h") is None
    assert hass.states.get("sensor.example_com_dns_records") is None
    assert hass.states.get("sensor.example_com_zone_status").state == "active"
    assert hass.states.get("switch.example_com_development_mode") is None
    assert hass.states.get("button.example_com_purge_cache") is None


async def test_token_expiring_issue(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A token that expires within 14 days raises a repair, which clears again."""
    soon = (dt_util.utcnow() + timedelta(days=3)).isoformat()
    cf.verify = ok({"id": "x", "status": "active", "expires_on": soon})
    cf.register()
    await setup(hass, entry)
    registry = ir.async_get(hass)
    issue_id = f"token_expiring_{entry.entry_id}"
    assert registry.async_get_issue(DOMAIN, issue_id) is not None
    cf.verify = ok({"id": "x", "status": "active"})
    cf.register()
    freezer.tick(timedelta(hours=1, minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert registry.async_get_issue(DOMAIN, issue_id) is None


async def test_status_page_down_does_not_block(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """The setup continues without the status page."""
    cf.status_code = 500
    cf.register()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert (
        hass.states.get("sensor.cloudflare_status_platform_status").state
        == "unavailable"
    )


async def test_graphql_error_retries(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A GraphQL error that is not about permissions is retried in the background."""
    good = cf.traffic
    cf.traffic = {"data": None, "errors": [{"message": "internal"}]}
    cf.register()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.example_com_requests_24h") is None
    cf.traffic = good
    cf.register()
    freezer.tick(timedelta(seconds=START_RETRY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("sensor.example_com_requests_24h") is not None


async def test_graphql_permission_errors(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Analytics paths the plan may not use are skipped."""
    denied = {
        "data": None,
        "errors": [{"message": "zone does not have access to the path"}],
    }
    cf.traffic = denied
    cf.firewall = denied
    cf.register()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.example_com_requests_24h") is None
    assert hass.states.get("sensor.example_com_firewall_blocked_24h") is None
    assert hass.states.get("event.example_com_firewall") is None


async def test_graphql_auth_error(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry, aioclient_mock
) -> None:
    """A 401 on GraphQL starts reauth."""
    await setup(hass, entry)
    runtime = entry.runtime_data
    aioclient_mock.clear_requests()
    aioclient_mock.post(
        "https://api.cloudflare.com/client/v4/graphql",
        status=401,
        json={"success": False, "errors": []},
    )
    await runtime.analytics.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert any(
        f["context"]["source"] == "reauth"
        for f in hass.config_entries.flow.async_progress()
    )
