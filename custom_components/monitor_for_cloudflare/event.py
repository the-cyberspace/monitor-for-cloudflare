"""Event entities for Monitor for Cloudflare."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import BLOCK_ACTIONS
from .coordinator import (
    AccountCoordinator,
    AnalyticsCoordinator,
    MonitorConfigEntry,
    SiteCoordinator,
)
from .entity import SiteEntity, ZoneEntity

PARALLEL_UPDATES = 0


class DnsChangeEvent(ZoneEntity[AccountCoordinator], EventEntity):
    """A DNS record was added, changed or removed."""

    _attr_event_types = [  # noqa: RUF012
        "record_added",
        "record_changed",
        "record_removed",
    ]

    def __init__(self, coordinator: AccountCoordinator, zone_id: str) -> None:
        """Initialise the event entity."""
        super().__init__(coordinator, coordinator, zone_id, "dns_change")
        self._poll = coordinator.data.poll

    @callback
    def _handle_coordinator_update(self) -> None:
        data = self.coordinator.data
        zone = self.zone
        if data.poll != self._poll and zone is not None:
            self._poll = data.poll
            for change in zone.dns_changes:
                self._trigger_event(
                    str(change["change"]),
                    {k: v for k, v in change.items() if k != "change"},
                )
        super()._handle_coordinator_update()


class FirewallEvent(ZoneEntity[AnalyticsCoordinator], EventEntity):
    """A new request was blocked or challenged by the firewall."""

    _attr_event_types = [  # noqa: RUF012
        "block",
        "challenge",
    ]

    def __init__(self, coordinator: AnalyticsCoordinator, zone_id: str) -> None:
        """Initialise the event entity."""
        super().__init__(coordinator, coordinator.account, zone_id, "firewall")

    @callback
    def _handle_coordinator_update(self) -> None:
        analytics = (self.coordinator.data or {}).get(self.zone_id)
        if analytics and analytics.firewall:
            for event in analytics.firewall.new_events:
                kind = "block" if event.get("action") in BLOCK_ACTIONS else "challenge"
                self._trigger_event(kind, dict(event))
            analytics.firewall.new_events = []
        super()._handle_coordinator_update()


class OutageEvent(SiteEntity, EventEntity):
    """A website went offline or came back."""

    _attr_event_types = [  # noqa: RUF012
        "outage_started",
        "outage_ended",
    ]

    def __init__(self, coordinator: SiteCoordinator) -> None:
        """Initialise the event entity."""
        super().__init__(coordinator, "outage")

    @callback
    def _handle_coordinator_update(self) -> None:
        data = self.coordinator.data
        if data.event and data.outages:
            self._trigger_event(data.event, data.outages[-1].as_dict())
            data.event = None
        super()._handle_coordinator_update()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonitorConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the event entities."""
    runtime = entry.runtime_data
    account = runtime.account
    entities: list[EventEntity] = []
    for zone_id, zone in account.data.zones.items():
        if zone.dns_records is not None:
            entities.append(DnsChangeEvent(account, zone_id))
        analytics = (runtime.analytics.data or {}).get(zone_id)
        if analytics and analytics.firewall is not None:
            entities.append(FirewallEvent(runtime.analytics, zone_id))
    async_add_entities(entities)
    for subentry_id, site in runtime.sites.items():
        async_add_entities([OutageEvent(site)], config_subentry_id=subentry_id)
