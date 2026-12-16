"""Buttons for Monitor for Cloudflare."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PERM_CACHE_PURGE
from .coordinator import AccountCoordinator, MonitorConfigEntry
from .entity import ZoneEntity
from .helpers import async_call_api

PARALLEL_UPDATES = 1


class PurgeCacheButton(ZoneEntity[AccountCoordinator], ButtonEntity):
    """Purge everything from the cache of a zone."""

    def __init__(self, coordinator: AccountCoordinator, zone_id: str) -> None:
        """Initialise the button."""
        super().__init__(coordinator, coordinator, zone_id, "purge_cache")

    async def async_press(self) -> None:
        """Purge the cache."""
        await async_call_api(
            self.coordinator.client.async_purge_everything(self.zone_id)
        )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonitorConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the buttons."""
    account = entry.runtime_data.account
    async_add_entities(
        PurgeCacheButton(account, zone_id)
        for zone_id, zone in account.data.zones.items()
        if PERM_CACHE_PURGE in zone.permissions
    )
