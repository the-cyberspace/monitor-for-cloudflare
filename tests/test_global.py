"""Tests for the status page and Radar sensors with more than one entry."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.monitor_for_cloudflare import global_sensors_taken
from custom_components.monitor_for_cloudflare.const import (
    CONF_API_TOKEN,
    CONF_GLOBAL_SENSORS,
    CONF_MONITOR_ZONES,
    DOMAIN,
)
from custom_components.monitor_for_cloudflare.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import TOKEN, CloudflareMock, setup

STATUS_ENTITY = "sensor.cloudflare_status_platform_status"
RADAR_ENTITY = "sensor.cloudflare_radar_internet_outages_nationwide"
GLOBAL_KEYS = ("platform_status", "component_", "incident", "maintenance", "radar_")


def other_entry(**options: bool) -> MockConfigEntry:
    """Return a second entry (another token) without websites."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="example.org",
        unique_id="other-token-id",
        data={CONF_API_TOKEN: "other-token"},
        options=options,
    )


def global_entities(hass: HomeAssistant, entry: MockConfigEntry) -> list[str]:
    """Return the status page and Radar entities of an entry."""
    prefix = f"{entry.entry_id}_"
    return [
        e.entity_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id.startswith(prefix)
        and e.unique_id.removeprefix(prefix).startswith(GLOBAL_KEYS)
    ]


def global_devices(hass: HomeAssistant, entry: MockConfigEntry) -> list[str]:
    """Return the status page and Radar devices of an entry."""
    registry = dr.async_get(hass)
    return [
        suffix
        for suffix in ("platform", "radar")
        if registry.async_get_device_by_identifier(
            (DOMAIN, f"{entry.entry_id}_{suffix}"), entry.entry_id
        )
    ]


async def test_oldest_entry_keeps_them(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Entries from before 0.2.2: only the oldest one keeps the global sensors."""
    second = other_entry()
    await setup(hass, entry)
    await setup(hass, second)
    assert entry.options[CONF_GLOBAL_SENSORS] is True
    assert second.options[CONF_GLOBAL_SENSORS] is False
    assert hass.states.get(STATUS_ENTITY) is not None
    assert hass.states.get(f"{STATUS_ENTITY}_2") is None
    assert global_devices(hass, entry) == ["platform", "radar"]
    assert global_devices(hass, second) == []
    assert global_entities(hass, second) == []
    assert second.runtime_data.status is None
    assert second.runtime_data.radar is None


async def test_other_entry_already_has_them(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """The oldest entry gets nothing when a newer entry already has them."""
    entry.add_to_hass(hass)
    second = other_entry(**{CONF_GLOBAL_SENSORS: True})
    await setup(hass, second)  # sets up every entry of the domain
    assert entry.options[CONF_GLOBAL_SENSORS] is False
    assert global_devices(hass, entry) == []
    assert global_devices(hass, second) == ["platform", "radar"]


async def test_turning_off_removes_devices(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Turning the option off removes the devices and their entities."""
    await setup(hass, entry)
    assert hass.states.get(STATUS_ENTITY) is not None
    assert hass.states.get(RADAR_ENTITY) is not None
    assert global_entities(hass, entry)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_GLOBAL_SENSORS: False}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert global_devices(hass, entry) == []
    assert global_entities(hass, entry) == []
    assert hass.states.get("sensor.example_com_zone_status").state == "active"
    data = await async_get_config_entry_diagnostics(hass, entry)
    assert data["global_sensors"] is False
    assert data["status_page_ok"] is None
    assert data["radar"] is None


async def test_options_flow_field(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """The options show the switch with the current value."""
    await setup(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    schema = result["data_schema"].schema
    key = next(k for k in schema if k == CONF_GLOBAL_SENSORS)
    assert key.default() is True


async def test_new_entry_only_when_free(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """A new entry gets the global sensors only when no entry has them."""
    await setup(hass, entry)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    first = await _create_entry(hass)
    assert first.options[CONF_GLOBAL_SENSORS] is True
    hass.config_entries.async_update_entry(first, unique_id="first-token-id")
    second = await _create_entry(hass)
    assert second.options[CONF_GLOBAL_SENSORS] is False


async def _create_entry(hass: HomeAssistant) -> MockConfigEntry:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN, CONF_MONITOR_ZONES: False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    return result["result"]


def test_taken_counts_unmigrated_oldest() -> None:
    """An oldest entry without a value will get them, so they are taken."""
    old = other_entry()
    new = MockConfigEntry(domain=DOMAIN, options={CONF_GLOBAL_SENSORS: False})
    assert global_sensors_taken([old, new], None) is True
    assert global_sensors_taken([old, new], old.entry_id) is False
    assert global_sensors_taken([new, old], None) is False
