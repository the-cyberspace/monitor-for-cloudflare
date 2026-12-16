"""Select entities for Monitor for Cloudflare."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PERM_ZONE_SETTINGS_EDIT, SECURITY_LEVELS
from .coordinator import AccountCoordinator, MonitorConfigEntry
from .entity import ZoneEntity
from .helpers import async_call_api

PARALLEL_UPDATES = 1


class SecurityLevelSelect(ZoneEntity[AccountCoordinator], SelectEntity):
    """Security level, including "I'm under attack" mode."""

    _attr_options = SECURITY_LEVELS
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: AccountCoordinator, zone_id: str) -> None:
        """Initialise the select."""
        super().__init__(coordinator, coordinator, zone_id, "security_level")

    @property
    def current_option(self) -> str | None:
        """Return the current security level."""
        zone = self.zone
        value = zone.setting("security_level") if zone else None
        return value if value in SECURITY_LEVELS else None

    async def async_select_option(self, option: str) -> None:
        """Change the security level."""
        await async_call_api(
            self.coordinator.client.async_set_setting(
                self.zone_id, "security_level", option
            )
        )
        await self.coordinator.async_request_refresh()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonitorConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the selects."""
    account = entry.runtime_data.account
    async_add_entities(
        SecurityLevelSelect(account, zone_id)
        for zone_id, zone in account.data.zones.items()
        if zone.settings is not None and PERM_ZONE_SETTINGS_EDIT in zone.permissions
    )
