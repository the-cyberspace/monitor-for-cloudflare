"""Tests for the website checks and their statistics."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import aiohttp
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.monitor_for_cloudflare.api import CheckResult
from custom_components.monitor_for_cloudflare.const import DOMAIN, EVENT_OUTAGE
from custom_components.monitor_for_cloudflare.coordinator import (
    parse_expected,
    percentile,
)

from .conftest import CloudflareMock, setup

ONLINE = "binary_sensor.example_com_website_online"


async def tick(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: int = 61
) -> None:
    """Advance time so the website is checked again."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_site_online(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """A good answer is online, with headers as sensors."""
    await setup(hass, entry)
    online = hass.states.get(ONLINE)
    assert online.state == "on"
    assert online.attributes["expected_status"] == [200]
    assert online.attributes["failure_threshold"] == 2
    assert online.attributes["check_interval_s"] == 60
    assert hass.states.get("sensor.example_com_website_status_code").state == "200"
    assert hass.states.get("sensor.example_com_website_cache_status").state == "dynamic"
    assert hass.states.get("sensor.example_com_website_data_center").state == "AMS"
    response = hass.states.get("sensor.example_com_website_response_time")
    assert response.attributes["unit_of_measurement"] == "ms"
    assert float(response.state) >= 0
    assert hass.states.get("sensor.example_com_website_uptime_24h").state == "100.0"
    assert (
        hass.states.get("sensor.example_com_website_uptime_30d").attributes["daily"][0][
            "uptime"
        ]
        == 100
    )
    assert hass.states.get("sensor.example_com_website_speed").state == "fast"
    assert hass.states.get("sensor.example_com_website_last_outage").state == "unknown"


async def test_outage_cycle(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Two failed checks start an outage; a good check ends it."""
    fired = async_capture_events(hass, EVENT_OUTAGE)
    await setup(hass, entry)
    cf.site_status = 502
    cf.register()
    await tick(hass, freezer)
    assert hass.states.get(ONLINE).state == "on"  # one failure is not an outage
    assert hass.states.get(ONLINE).attributes["consecutive_failures"] == 1
    await tick(hass, freezer)
    assert hass.states.get(ONLINE).state == "off"
    assert fired[-1].data["type"] == "outage_started"
    assert fired[-1].data["reason"] == "status 502"
    event = hass.states.get("event.example_com_website_outage")
    assert event.attributes["event_type"] == "outage_started"
    cf.site_exc = TimeoutError()
    cf.register()
    await tick(hass, freezer)
    assert (
        hass.states.get("sensor.example_com_website_status_code").attributes["error"]
        == "timeout"
    )
    cf.site_exc = aiohttp.ClientConnectionError()
    cf.register()
    await tick(hass, freezer)
    assert (
        hass.states.get("sensor.example_com_website_status_code").attributes["error"]
        == "ClientConnectionError"
    )
    cf.site_exc = None
    cf.site_status = 200
    cf.register()
    await tick(hass, freezer)
    assert hass.states.get(ONLINE).state == "on"
    assert fired[-1].data["type"] == "outage_ended"
    assert fired[-1].data["duration_s"] >= 180
    last = hass.states.get("sensor.example_com_website_last_outage")
    assert last.attributes["outages_90d"] == 1
    assert last.attributes["reason"] == "status 502"
    uptime = float(hass.states.get("sensor.example_com_website_uptime_24h").state)
    assert uptime == round(2 / 6 * 100, 2)


async def test_keyword_and_speed(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A missing keyword fails the check."""
    await setup(hass, entry)
    subentry = next(iter(entry.subentries.values()))
    hass.config_entries.async_update_subentry(
        entry,
        subentry,
        data={**subentry.data, "keyword": "Missing text", "failure_threshold": 1},
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    online = hass.states.get(ONLINE)
    assert online.state == "off"
    assert online.attributes["keyword_found"] is False
    assert online.attributes["last_error"] == "keyword missing"


async def test_pause(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict,
) -> None:
    """The monitoring switch pauses the checks and survives a reload."""
    await setup(hass, entry)
    switch = "switch.example_com_website_monitoring"
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": switch}, blocking=True
    )
    assert hass.states.get(switch).state == "off"
    assert hass.states.get(ONLINE).state == "unavailable"
    checks = hass.states.get("sensor.example_com_website_uptime_24h").attributes[
        "checks"
    ]
    await tick(hass, freezer)
    assert (
        hass.states.get("sensor.example_com_website_uptime_24h").attributes["checks"]
        == checks
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(switch).state == "off"
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": switch}, blocking=True
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(ONLINE).state == "on"


async def test_history_restored(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry, hass_storage: dict
) -> None:
    """Stored samples, buckets and outages are loaded and pruned."""
    subentry_id = next(iter(entry.subentries))
    now = datetime.now(UTC)
    old_hour = int((now - timedelta(days=40)).timestamp() // 3600 * 3600)
    hour = int((now - timedelta(days=3)).timestamp() // 3600 * 3600)
    hass_storage[f"{DOMAIN}.{entry.entry_id}.{subentry_id}"] = {
        "version": 1,
        "key": f"{DOMAIN}.{entry.entry_id}.{subentry_id}",
        "data": {
            "samples": [
                [(now - timedelta(hours=30)).timestamp(), 100, True],
                [(now - timedelta(hours=1)).timestamp(), 2000, True],
                [(now - timedelta(minutes=30)).timestamp(), None, False],
            ],
            "buckets": {str(old_hour): [60, 0], str(hour): [60, 6]},
            "outages": [
                {
                    "start": (now - timedelta(days=100)).isoformat(),
                    "end": (now - timedelta(days=99)).isoformat(),
                    "reason": "old",
                },
                {
                    "start": (now - timedelta(days=3)).isoformat(),
                    "end": (now - timedelta(days=3, minutes=-5)).isoformat(),
                    "reason": "timeout",
                },
            ],
            "paused": False,
            "online": True,
            "online_since": (now - timedelta(days=3)).isoformat(),
        },
    }
    await setup(hass, entry)
    uptime_24h = hass.states.get("sensor.example_com_website_uptime_24h")
    assert uptime_24h.attributes["checks"] == 3  # 30 h old sample pruned
    assert float(
        hass.states.get("sensor.example_com_website_uptime_7d").state
    ) == round(55 / 61 * 100, 2)
    assert (
        hass.states.get("sensor.example_com_website_last_outage").attributes[
            "outages_90d"
        ]
        == 1
    )
    assert (
        hass.states.get(ONLINE)
        .attributes["since"]
        .startswith(str((now - timedelta(days=3)).date()))
    )


async def test_slow_rating(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Average above the slow threshold rates slow; between is moderate."""
    await setup(hass, entry)
    site = next(iter(entry.runtime_data.sites.values()))
    site.samples.clear()
    now = datetime.now(UTC)
    for ms in (1600, 1700, 1800):
        site.record(CheckResult(now, True, ms, 200, None))
    assert site.stats().rating == "slow"
    site.samples.clear()
    site.record(CheckResult(now, True, 800, 200, None))
    stats = site.stats()
    assert stats.rating == "moderate"
    assert stats.fast_share == 0
    assert stats.slow_share == 0


def test_helpers() -> None:
    """Status code parsing and percentile."""
    assert parse_expected("200, 301-302;404") == {200, 301, 302, 404}
    assert parse_expected(["204"]) == {204}
    assert parse_expected("") == {200}
    assert percentile([], 95) is None
    assert percentile([5, 1, 3, 2, 4], 95) == 5
    assert percentile([5, 1, 3, 2, 4], 40) == 2


async def test_remove_site(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry, hass_storage: dict
) -> None:
    """Removing a website deletes its history."""
    await setup(hass, entry)
    subentry_id = next(iter(entry.subentries))
    key = f"{DOMAIN}.{entry.entry_id}.{subentry_id}"
    await entry.runtime_data.sites[subentry_id].async_save()
    assert key in hass_storage
    hass.config_entries.async_remove_subentry(entry, subentry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert key not in hass_storage
    assert hass.states.get(ONLINE) is None
