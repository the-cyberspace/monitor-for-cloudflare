"""Switches for Monitor for Cloudflare."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PERM_ZONE_SETTINGS_EDIT
from .coordinator import AccountCoordinator, MonitorConfigEntry, SiteCoordinator
from .entity import SiteEntity, ZoneEntity
from .helpers import async_call_api

PARALLEL_UPDATES = 1


class DevelopmentModeSwitch(ZoneEntity[AccountCoordinator], SwitchEntity):
    """Development mode (bypasses the cache for three hours)."""

    def __init__(self, coordinator: AccountCoordinator, zone_id: str) -> None:
        """Initialise the switch."""
        super().__init__(coordinator, coordinator, zone_id, "development_mode")

    @property
    def is_on(self) -> bool | None:
        """Return True when development mode is on."""
        zone = self.zone
        value = zone.setting("development_mode") if zone else None
        return None if value is None else value == "on"

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Seconds until Cloudflare switches it off again."""
        zone = self.zone
        if zone is None or zone.settings is None:
            return None
        setting = zone.settings.get("development_mode") or {}
        return {"time_remaining_s": setting.get("time_remaining")}

    async def _async_set(self, value: str) -> None:
        await async_call_api(
            self.coordinator.client.async_set_setting(
                self.zone_id, "development_mode", value
            )
        )
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn development mode on."""
        await self._async_set("on")

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn development mode off."""
        await self._async_set("off")


class MonitoringSwitch(SiteEntity, SwitchEntity):
    """Pause or resume the checks of a website."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: SiteCoordinator) -> None:
        """Initialise the switch."""
        super().__init__(coordinator, "monitoring")

    @property
    def is_on(self) -> bool:
        """Return True while checking."""
        return not self.coordinator.paused

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Resume checking."""
        self.coordinator.async_set_paused(False)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Pause checking."""
        self.coordinator.async_set_paused(True)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonitorConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switches."""
    runtime = entry.runtime_data
    account = runtime.account
    async_add_entities(
        DevelopmentModeSwitch(account, zone_id)
        for zone_id, zone in account.data.zones.items()
        if zone.settings is not None and PERM_ZONE_SETTINGS_EDIT in zone.permissions
    )
    for subentry_id, site in runtime.sites.items():
        async_add_entities([MonitoringSwitch(site)], config_subentry_id=subentry_id)
