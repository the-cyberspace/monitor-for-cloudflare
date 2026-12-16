"""Base entities and devices for Monitor for Cloudflare."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)

from .const import DOMAIN
from .coordinator import (
    AccountCoordinator,
    MonitorConfigEntry,
    SiteCoordinator,
    ZoneData,
)

MANUFACTURER = "Cloudflare, Inc."


def zone_device(zone: dict[str, Any]) -> DeviceInfo:
    """Return the device of a zone, named after the zone."""
    return DeviceInfo(
        identifiers={(DOMAIN, zone["id"])},
        entry_type=DeviceEntryType.SERVICE,
        name=zone["name"],
        manufacturer=MANUFACTURER,
        model=f"Zone ({(zone.get('plan') or {}).get('name') or 'unknown plan'})",
        configuration_url=f"https://dash.cloudflare.com/{(zone.get('account') or {}).get('id', '')}/{zone['name']}",
    )


def account_device(entry: MonitorConfigEntry) -> DeviceInfo:
    """Return the device for the token and account-level features."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}_account")},
        entry_type=DeviceEntryType.SERVICE,
        translation_key="account",
        translation_placeholders={"title": entry.title},
        manufacturer=MANUFACTURER,
        model="API token",
        configuration_url="https://dash.cloudflare.com/profile/api-tokens",
    )


def platform_device(entry: MonitorConfigEntry) -> DeviceInfo:
    """Return the device for the public status page."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}_platform")},
        entry_type=DeviceEntryType.SERVICE,
        translation_key="platform",
        manufacturer=MANUFACTURER,
        model="Status page",
        configuration_url="https://www.cloudflarestatus.com/",
    )


def radar_device(entry: MonitorConfigEntry) -> DeviceInfo:
    """Return the device for the Cloudflare Radar sensors."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}_radar")},
        entry_type=DeviceEntryType.SERVICE,
        translation_key="radar",
        manufacturer=MANUFACTURER,
        model="Radar",
        configuration_url="https://radar.cloudflare.com/",
    )


def site_device(site: SiteCoordinator) -> DeviceInfo:
    """Return the device of a monitored website."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"site_{site.subentry.subentry_id}")},
        entry_type=DeviceEntryType.SERVICE,
        translation_key="site",
        translation_placeholders={"name": site.subentry.title},
        model="Website check",
        configuration_url=site.url,
    )


class MonitorEntity[C: DataUpdateCoordinator[Any]](CoordinatorEntity[C]):
    """Common naming."""

    _attr_has_entity_name = True


class ZoneEntity[C: DataUpdateCoordinator[Any]](MonitorEntity[C]):
    """An entity of one zone; its data may come from any coordinator."""

    def __init__(
        self,
        coordinator: C,
        account: AccountCoordinator,
        zone_id: str,
        key: str,
    ) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)
        self._account = account
        self.zone_id = zone_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{zone_id}_{key}"
        self._attr_device_info = zone_device(account.data.zones[zone_id].zone)

    @property
    def zone(self) -> ZoneData | None:
        """Return the latest zone data."""
        if self._account.data is None:
            return None
        return self._account.data.zones.get(self.zone_id)

    @property
    def available(self) -> bool:
        """The zone must still be readable."""
        return super().available and self.zone is not None


class SiteEntity(MonitorEntity[SiteCoordinator]):
    """An entity of one monitored website."""

    def __init__(self, coordinator: SiteCoordinator, key: str) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)
        self._attr_translation_key = key
        self._attr_unique_id = f"{coordinator.subentry.subentry_id}_{key}"
        self._attr_device_info = site_device(coordinator)
