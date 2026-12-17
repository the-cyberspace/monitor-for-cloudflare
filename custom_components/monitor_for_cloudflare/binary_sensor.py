"""Binary sensors for Monitor for Cloudflare."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PERM_ZONE_SETTINGS_EDIT
from .coordinator import (
    AccountCoordinator,
    MonitorConfigEntry,
    SiteCoordinator,
    StatusCoordinator,
    ZoneData,
)
from .entity import (
    MonitorEntity,
    SiteEntity,
    ZoneEntity,
    account_device,
    platform_device,
)

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ZoneBinaryDescription(BinarySensorEntityDescription):
    """A binary sensor from the zone configuration."""

    value_fn: Callable[[ZoneData], bool | None]
    attrs_fn: Callable[[ZoneData], dict[str, Any]] | None = None
    exists_fn: Callable[[ZoneData], bool] = lambda _zone: True


def _on(value: Any) -> bool | None:
    return None if value is None else value == "on"


ZONE_BINARY: tuple[ZoneBinaryDescription, ...] = (
    ZoneBinaryDescription(
        # On when the zone is not active (name servers not pointing to
        # Cloudflare yet, moved, paused ...).
        key="zone_problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda z: (
            z.zone.get("status") != "active" or bool(z.zone.get("paused"))
        ),
        attrs_fn=lambda z: {
            "status": z.zone.get("status"),
            "paused": z.zone.get("paused"),
            "name_servers": z.zone.get("name_servers"),
            "original_name_servers": z.zone.get("original_name_servers"),
        },
    ),
    ZoneBinaryDescription(
        key="always_use_https",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda z: _on(z.setting("always_use_https")),
        exists_fn=lambda z: z.settings is not None,
    ),
    ZoneBinaryDescription(
        key="development_mode",
        value_fn=lambda z: _on(z.setting("development_mode")),
        # Only when the switch (which can change it) is not created.
        exists_fn=lambda z: (
            z.settings is not None and PERM_ZONE_SETTINGS_EDIT not in z.permissions
        ),
    ),
)


class ZoneBinarySensor(ZoneEntity[AccountCoordinator], BinarySensorEntity):
    """A zone binary sensor."""

    entity_description: ZoneBinaryDescription

    def __init__(
        self,
        coordinator: AccountCoordinator,
        zone_id: str,
        description: ZoneBinaryDescription,
    ) -> None:
        """Initialise the binary sensor."""
        super().__init__(coordinator, coordinator, zone_id, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        zone = self.zone
        return None if zone is None else self.entity_description.value_fn(zone)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes."""
        zone = self.zone
        if zone is None or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(zone)


class TunnelProblemSensor(MonitorEntity[AccountCoordinator], BinarySensorEntity):
    """On when a tunnel is not healthy."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "tunnel_problem"

    def __init__(self, coordinator: AccountCoordinator) -> None:
        """Initialise the binary sensor."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_tunnel_problem"
        self._attr_device_info = account_device(entry)

    @property
    def available(self) -> bool:
        """Tunnels must be readable."""
        return super().available and "tunnels" in self.coordinator.data.account_features

    @property
    def is_on(self) -> bool:
        """Return True when any tunnel is degraded or down."""
        tunnels = self.coordinator.data.account_features.get("tunnels") or []
        return any(t.get("status") not in ("healthy", "inactive") for t in tunnels)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Name the unhealthy tunnels."""
        tunnels = self.coordinator.data.account_features.get("tunnels") or []
        return {
            "unhealthy": [
                t.get("name")
                for t in tunnels
                if t.get("status") not in ("healthy", "inactive")
            ]
        }


class PlatformBinarySensor(MonitorEntity[StatusCoordinator], BinarySensorEntity):
    """An open incident or a running maintenance on the status page."""

    def __init__(self, coordinator: StatusCoordinator, key: str) -> None:
        """Initialise the binary sensor."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = platform_device(entry)
        self._attr_device_class = (
            BinarySensorDeviceClass.PROBLEM if key == "incident" else None
        )

    @property
    def available(self) -> bool:
        """Status page data must exist."""
        return super().available and self.coordinator.data is not None

    def _items(self) -> list[dict[str, Any]]:
        data = self.coordinator.data
        if self.translation_key == "incident":
            return data.incidents
        return [m for m in data.maintenances if m.get("status") == "in_progress"]

    @property
    def is_on(self) -> bool:
        """Return True when there is at least one."""
        return bool(self._items())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """List them."""
        items = self._items()
        return {"count": len(items), "items": items[:10]}


class SiteOnlineSensor(SiteEntity, BinarySensorEntity):
    """Website reachable (after the configured number of failed checks)."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator: SiteCoordinator) -> None:
        """Initialise the binary sensor."""
        super().__init__(coordinator, "online")

    @property
    def available(self) -> bool:
        """Unknown while paused or before the first check."""
        return super().available and self.coordinator.data.online is not None

    @property
    def is_on(self) -> bool | None:
        """Return True when online."""
        return self.coordinator.data.online

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Current settings and the last result."""
        site = self.coordinator
        data = site.data
        last = data.last
        return {
            "url": site.url,
            "since": data.online_since.isoformat() if data.online_since else None,
            "consecutive_failures": data.consecutive_failures,
            "last_check": last.checked_at.isoformat() if last else None,
            "last_error": last.error if last else None,
            "keyword": site.keyword,
            "keyword_found": last.keyword_found if last else None,
            "expected_status": sorted(site.expected),
            "timeout_s": site.timeout,
            "failure_threshold": site.threshold,
            "check_interval_s": (
                site.update_interval.total_seconds() if site.update_interval else None
            ),
        }


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonitorConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    runtime = entry.runtime_data
    account = runtime.account
    entities: list[BinarySensorEntity] = []
    for zone_id, zone in account.data.zones.items():
        entities.extend(
            ZoneBinarySensor(account, zone_id, d)
            for d in ZONE_BINARY
            if d.exists_fn(zone)
        )
    if "tunnels" in account.data.account_features:
        entities.append(TunnelProblemSensor(account))
    if runtime.status is not None:
        entities.extend(
            PlatformBinarySensor(runtime.status, key)
            for key in ("incident", "maintenance")
        )
    async_add_entities(entities)
    for subentry_id, site in runtime.sites.items():
        async_add_entities([SiteOnlineSensor(site)], config_subentry_id=subentry_id)
