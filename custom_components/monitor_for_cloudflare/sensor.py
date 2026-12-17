"""Sensors for Monitor for Cloudflare."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfInformation,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from .api import parse_time
from .const import (
    CONF_STATUS_COMPONENTS,
    DEFAULT_STATUS_COMPONENTS,
    PERM_ZONE_SETTINGS_EDIT,
    RADAR_ATTRIBUTION,
)
from .coordinator import (
    AccountCoordinator,
    AnalyticsCoordinator,
    FirewallData,
    MonitorConfigEntry,
    RadarCoordinator,
    RadarData,
    RadarOutages,
    RadarTrend,
    SiteCoordinator,
    SiteData,
    StatusCoordinator,
    TrafficData,
    ZoneData,
)
from .entity import (
    MonitorEntity,
    SiteEntity,
    ZoneEntity,
    account_device,
    platform_device,
    radar_device,
)

PARALLEL_UPDATES = 0

ZONE_STATUSES = [
    "active",
    "pending",
    "initializing",
    "moved",
    "deleted",
    "deactivated",
    "read_only",
]
DNSSEC_STATUSES = ["active", "pending", "disabled", "pending_disabled", "error"]
SSL_MODES = ["off", "flexible", "full", "strict", "origin_pull"]
INDICATORS = ["none", "minor", "major", "critical", "maintenance"]
COMPONENT_STATUSES = [
    "operational",
    "degraded_performance",
    "partial_outage",
    "major_outage",
    "under_maintenance",
]
RATINGS = ["fast", "moderate", "slow"]


def _norm(value: Any) -> str | None:
    return None if value is None else str(value).replace("-", "_").lower()


# --------------------------------------------------------------------------
# Zone configuration (account coordinator)
# --------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class ZoneSensorDescription(SensorEntityDescription):
    """A sensor computed from the zone configuration."""

    value_fn: Callable[[ZoneData], Any]
    attrs_fn: Callable[[ZoneData], dict[str, Any]] | None = None
    exists_fn: Callable[[ZoneData], bool] = lambda _zone: True


def _records(zone: ZoneData, proxied: bool | None = None) -> int | None:
    if zone.dns_records is None:
        return None
    if proxied is None:
        return len(zone.dns_records)
    return sum(1 for r in zone.dns_records if bool(r.get("proxied")) is proxied)


def _record_attrs(zone: ZoneData) -> dict[str, Any]:
    records = zone.dns_records or []
    return {
        "by_type": dict(sorted(Counter(str(r.get("type")) for r in records).items())),
        "last_changes": zone.dns_changes[-10:],
    }


def _cert_attrs(zone: ZoneData) -> dict[str, Any]:
    cert = zone.certificate
    if cert is None:
        return {}
    return {"issuer": cert.issuer, "hosts": cert.hosts[:10], "source": cert.source}


ZONE_SENSORS: tuple[ZoneSensorDescription, ...] = (
    ZoneSensorDescription(
        key="zone_status",
        device_class=SensorDeviceClass.ENUM,
        options=ZONE_STATUSES,
        value_fn=lambda z: _norm(z.zone.get("status")),
        attrs_fn=lambda z: {
            "paused": z.zone.get("paused"),
            "name_servers": z.zone.get("name_servers"),
            "activated_on": z.zone.get("activated_on"),
        },
    ),
    ZoneSensorDescription(
        key="plan",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda z: (z.zone.get("plan") or {}).get("name"),
    ),
    ZoneSensorDescription(
        key="dnssec",
        device_class=SensorDeviceClass.ENUM,
        options=DNSSEC_STATUSES,
        value_fn=lambda z: _norm((z.dnssec or {}).get("status")),
        attrs_fn=lambda z: {
            "key_tag": (z.dnssec or {}).get("key_tag"),
            "algorithm": (z.dnssec or {}).get("algorithm"),
            "ds": (z.dnssec or {}).get("ds"),
        },
        exists_fn=lambda z: z.dnssec is not None,
    ),
    ZoneSensorDescription(
        key="ssl_mode",
        device_class=SensorDeviceClass.ENUM,
        options=SSL_MODES,
        value_fn=lambda z: _norm(z.setting("ssl")),
        exists_fn=lambda z: z.settings is not None,
    ),
    ZoneSensorDescription(
        key="min_tls_version",
        value_fn=lambda z: z.setting("min_tls_version"),
        attrs_fn=lambda z: {"tls_1_3": z.setting("tls_1_3")},
        exists_fn=lambda z: z.settings is not None,
    ),
    ZoneSensorDescription(
        key="security_level",
        device_class=SensorDeviceClass.ENUM,
        options=["off", "essentially_off", "low", "medium", "high", "under_attack"],
        value_fn=lambda z: _norm(z.setting("security_level")),
        # Only when the select (which can change it) is not created.
        exists_fn=lambda z: (
            z.settings is not None and PERM_ZONE_SETTINGS_EDIT not in z.permissions
        ),
    ),
    ZoneSensorDescription(
        key="dns_records",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_records,
        attrs_fn=_record_attrs,
        exists_fn=lambda z: z.dns_records is not None,
    ),
    ZoneSensorDescription(
        key="dns_records_proxied",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda z: _records(z, True),
        exists_fn=lambda z: z.dns_records is not None,
    ),
    ZoneSensorDescription(
        key="dns_records_dns_only",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda z: _records(z, False),
        exists_fn=lambda z: z.dns_records is not None,
    ),
    ZoneSensorDescription(
        key="certificate_expiry",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda z: z.certificate.expires if z.certificate else None,
        attrs_fn=_cert_attrs,
    ),
)


class ZoneSensor(ZoneEntity[AccountCoordinator], SensorEntity):
    """A zone configuration sensor."""

    entity_description: ZoneSensorDescription

    def __init__(
        self,
        coordinator: AccountCoordinator,
        zone_id: str,
        description: ZoneSensorDescription,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, coordinator, zone_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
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


# --------------------------------------------------------------------------
# Traffic and firewall (analytics coordinator)
# --------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class TrafficSensorDescription(SensorEntityDescription):
    """A sensor from the GraphQL traffic totals."""

    value_fn: Callable[[TrafficData], Any]
    attrs_fn: Callable[[TrafficData], dict[str, Any]] | None = None


def _status_share(traffic: TrafficData, prefix: str) -> float | None:
    return traffic.percent(traffic.status_classes.get(prefix, 0))


TRAFFIC_SENSORS: tuple[TrafficSensorDescription, ...] = (
    TrafficSensorDescription(
        key="requests_24h",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda t: t.requests,
        attrs_fn=lambda t: {
            "status_classes": t.status_classes,
            "top_countries": t.top_countries,
            "hours": t.hours,
        },
    ),
    TrafficSensorDescription(
        key="requests_last_hour",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda t: t.requests_last_hour,
    ),
    TrafficSensorDescription(
        key="cached_requests_24h",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda t: t.percent(t.cached_requests),
        attrs_fn=lambda t: {"cached_requests": t.cached_requests},
    ),
    TrafficSensorDescription(
        key="bandwidth_24h",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.MEGABYTES,
        suggested_display_precision=1,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda t: t.bytes,
    ),
    TrafficSensorDescription(
        key="cached_bandwidth_24h",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda t: (
            round(t.cached_bytes / t.bytes * 100, 1) if t.bytes else None
        ),
    ),
    TrafficSensorDescription(
        key="threats_24h",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda t: t.threats,
    ),
    TrafficSensorDescription(
        key="page_views_24h",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda t: t.page_views,
    ),
    TrafficSensorDescription(
        key="unique_visitors_today",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda t: t.uniques_today,
        attrs_fn=lambda t: {"yesterday": t.uniques_yesterday},
    ),
    TrafficSensorDescription(
        key="client_errors_24h",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda t: _status_share(t, "4xx"),
    ),
    TrafficSensorDescription(
        key="server_errors_24h",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda t: _status_share(t, "5xx"),
    ),
    TrafficSensorDescription(
        key="encrypted_requests_24h",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda t: t.percent(t.encrypted_requests),
    ),
)


@dataclass(frozen=True, kw_only=True)
class FirewallSensorDescription(SensorEntityDescription):
    """A sensor from the firewall events."""

    value_fn: Callable[[FirewallData], Any]
    attrs_fn: Callable[[FirewallData], dict[str, Any]] | None = None


def _fw_attrs(fw: FirewallData) -> dict[str, Any]:
    return {
        "by_rule": fw.by_rule,
        "by_country": fw.by_country,
        "by_source": fw.by_source,
        "top_rule": next(iter(fw.by_rule), None),
        "top_country": next(iter(fw.by_country), None),
        "truncated": fw.truncated,
    }


FIREWALL_SENSORS: tuple[FirewallSensorDescription, ...] = (
    FirewallSensorDescription(
        key="firewall_blocked_24h",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda f: f.blocked,
        attrs_fn=_fw_attrs,
    ),
    FirewallSensorDescription(
        key="firewall_challenged_24h",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda f: f.challenged,
    ),
    FirewallSensorDescription(
        key="last_firewall_event",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda f: parse_time((f.last or {}).get("time")),
        attrs_fn=lambda f: dict(f.last or {}),
    ),
)


class TrafficSensor(ZoneEntity[AnalyticsCoordinator], SensorEntity):
    """A traffic sensor."""

    entity_description: TrafficSensorDescription

    def __init__(
        self,
        coordinator: AnalyticsCoordinator,
        zone_id: str,
        description: TrafficSensorDescription,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, coordinator.account, zone_id, description.key)
        self.entity_description = description

    def _traffic(self) -> TrafficData | None:
        data = (self.coordinator.data or {}).get(self.zone_id)
        return data.traffic if data else None

    @property
    def available(self) -> bool:
        """Traffic data must exist."""
        return super().available and self._traffic() is not None

    @property
    def native_value(self) -> Any:
        """Return the state."""
        traffic = self._traffic()
        return None if traffic is None else self.entity_description.value_fn(traffic)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes."""
        traffic = self._traffic()
        if traffic is None or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(traffic)


class FirewallSensor(ZoneEntity[AnalyticsCoordinator], SensorEntity):
    """A firewall sensor."""

    entity_description: FirewallSensorDescription

    def __init__(
        self,
        coordinator: AnalyticsCoordinator,
        zone_id: str,
        description: FirewallSensorDescription,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, coordinator.account, zone_id, description.key)
        self.entity_description = description

    def _firewall(self) -> FirewallData | None:
        data = (self.coordinator.data or {}).get(self.zone_id)
        return data.firewall if data else None

    @property
    def available(self) -> bool:
        """Firewall data must exist."""
        return super().available and self._firewall() is not None

    @property
    def native_value(self) -> Any:
        """Return the state."""
        firewall = self._firewall()
        return None if firewall is None else self.entity_description.value_fn(firewall)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes."""
        firewall = self._firewall()
        if firewall is None or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(firewall)


# --------------------------------------------------------------------------
# Token and account features
# --------------------------------------------------------------------------


class TokenExpirySensor(MonitorEntity[AccountCoordinator], SensorEntity):
    """When the API token expires."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_translation_key = "token_expiry"

    def __init__(self, coordinator: AccountCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_token_expiry"
        self._attr_device_info = account_device(entry)

    @property
    def native_value(self) -> datetime | None:
        """Return the expiry (None: the token never expires)."""
        return parse_time(self.coordinator.data.token.get("expires_on"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Token status and the permissions it lacks."""
        data = self.coordinator.data
        return {
            "status": data.token.get("status"),
            "not_before": data.token.get("not_before"),
            "zones": len(data.zones),
            "missing_permissions": data.missing,
        }


def _tunnel_attrs(items: list[Any]) -> dict[str, Any]:
    return {
        "tunnels": {str(t.get("name")): t.get("status") for t in items},
        "healthy": sum(1 for t in items if t.get("status") == "healthy"),
    }


def _pages_attrs(items: list[Any]) -> dict[str, Any]:
    return {
        "projects": {
            str(p.get("name")): (
                ((p.get("latest_deployment") or {}).get("latest_stage") or {}).get(
                    "status"
                )
            )
            for p in items
        }
    }


ACCOUNT_SENSORS: dict[str, Callable[[list[Any]], dict[str, Any]]] = {
    "tunnels": _tunnel_attrs,
    "turnstile": lambda items: {
        "widgets": {str(w.get("name")): w.get("mode") for w in items}
    },
    "workers": lambda items: {"scripts": [str(w.get("id")) for w in items]},
    "pages": _pages_attrs,
}


class AccountFeatureSensor(MonitorEntity[AccountCoordinator], SensorEntity):
    """Number of tunnels, Turnstile widgets, Workers or Pages projects."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: AccountCoordinator, feature: str) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.feature = feature
        self._attr_translation_key = feature
        self._attr_unique_id = f"{entry.entry_id}_{feature}"
        self._attr_device_info = account_device(entry)

    @property
    def available(self) -> bool:
        """The token must (still) allow this feature."""
        return (
            super().available and self.feature in self.coordinator.data.account_features
        )

    @property
    def native_value(self) -> int | None:
        """Return the number of items."""
        items = self.coordinator.data.account_features.get(self.feature)
        return None if items is None else len(items)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return details per item."""
        items = self.coordinator.data.account_features.get(self.feature)
        return None if items is None else ACCOUNT_SENSORS[self.feature](items)


# --------------------------------------------------------------------------
# Status page
# --------------------------------------------------------------------------


class PlatformStatusSensor(MonitorEntity[StatusCoordinator], SensorEntity):
    """Overall status indicator of the status page."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = INDICATORS
    _attr_translation_key = "platform_status"

    def __init__(self, coordinator: StatusCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_platform_status"
        self._attr_device_info = platform_device(entry)

    @property
    def native_value(self) -> str | None:
        """Return the indicator."""
        if self.coordinator.data is None:
            return None
        value = self.coordinator.data.indicator
        return value if value in INDICATORS else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the description and maintenance windows."""
        data = self.coordinator.data
        if data is None:
            return None
        return {
            "description": data.description,
            "scheduled_maintenances": data.maintenances[:10],
        }


class ComponentSensor(MonitorEntity[StatusCoordinator], SensorEntity):
    """Status of one status page component (for example a data centre)."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = COMPONENT_STATUSES
    _attr_translation_key = "component"

    def __init__(self, coordinator: StatusCoordinator, name: str) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.component = name
        self._attr_translation_placeholders = {"component": name}
        self._attr_unique_id = f"{entry.entry_id}_component_{slugify(name)}"
        self._attr_device_info = platform_device(entry)

    @property
    def available(self) -> bool:
        """The component must still exist on the status page."""
        data = self.coordinator.data
        return (
            super().available and data is not None and self.component in data.components
        )

    @property
    def native_value(self) -> str | None:
        """Return the component status."""
        status = self.coordinator.data.components[self.component]["status"]
        return status if status in COMPONENT_STATUSES else None


# --------------------------------------------------------------------------
# Cloudflare Radar
# --------------------------------------------------------------------------


def _radar_outage_attrs(part: RadarOutages) -> dict[str, Any]:
    return {
        "outages_7d": part.recent,
        "latest_outage": part.latest,
        "traffic_anomalies_active": part.anomalies_active,
        "traffic_anomalies_7d": part.anomalies_recent,
    }


@dataclass(frozen=True, kw_only=True)
class RadarSensorDescription(SensorEntityDescription):
    """A Radar sensor: which part of the data and how to show it."""

    part_fn: Callable[[RadarData], RadarOutages | RadarTrend | None]
    value_fn: Callable[[Any], float | int | None]
    attrs_fn: Callable[[RadarData, Any], dict[str, Any]]


RADAR_SENSORS: tuple[RadarSensorDescription, ...] = (
    RadarSensorDescription(
        key="radar_country_outages",
        state_class=SensorStateClass.MEASUREMENT,
        part_fn=lambda d: d.country_outages,
        value_fn=lambda p: p.active,
        attrs_fn=lambda d, p: {"location": d.location, **_radar_outage_attrs(p)},
    ),
    RadarSensorDescription(
        key="radar_provider_outages",
        state_class=SensorStateClass.MEASUREMENT,
        part_fn=lambda d: d.provider_outages,
        value_fn=lambda p: p.active,
        attrs_fn=lambda d, p: {
            "asn": d.asn,
            "asn_name": d.asn_name,
            **_radar_outage_attrs(p),
        },
    ),
    RadarSensorDescription(
        key="radar_country_traffic_change",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        part_fn=lambda d: d.country_traffic,
        value_fn=lambda p: p.change,
        attrs_fn=lambda d, p: {
            "location": d.location,
            "measured_at": p.measured_at,
            "compared_with": p.compared_with,
        },
    ),
    RadarSensorDescription(
        key="radar_provider_traffic_change",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        part_fn=lambda d: d.provider_traffic,
        value_fn=lambda p: p.change,
        attrs_fn=lambda d, p: {
            "asn": d.asn,
            "asn_name": d.asn_name,
            "measured_at": p.measured_at,
            "compared_with": p.compared_with,
        },
    ),
)


class RadarSensor(MonitorEntity[RadarCoordinator], SensorEntity):
    """Internet outages and traffic trends from Cloudflare Radar."""

    _attr_attribution = RADAR_ATTRIBUTION
    entity_description: RadarSensorDescription

    def __init__(
        self, coordinator: RadarCoordinator, description: RadarSensorDescription
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.entity_description = description
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = radar_device(entry)

    @property
    def _part(self) -> RadarOutages | RadarTrend | None:
        data = self.coordinator.data
        return None if data is None else self.entity_description.part_fn(data)

    @property
    def available(self) -> bool:
        """Unavailable while this part of Radar has no data."""
        return super().available and self._part is not None

    @property
    def native_value(self) -> float | int | None:
        """Return the number of active outages or the traffic change."""
        part = self._part
        return None if part is None else self.entity_description.value_fn(part)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the scope and the latest outage (kept small)."""
        part = self._part
        if part is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data, part)


# --------------------------------------------------------------------------
# Websites
# --------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class SiteSensorDescription(SensorEntityDescription):
    """A website sensor."""

    value_fn: Callable[[SiteData], Any]
    attrs_fn: Callable[[SiteData], dict[str, Any]] | None = None


def _ms(**kwargs: Any) -> dict[str, Any]:
    return {
        "device_class": SensorDeviceClass.DURATION,
        "native_unit_of_measurement": UnitOfTime.MILLISECONDS,
        "state_class": SensorStateClass.MEASUREMENT,
        "suggested_display_precision": 0,
        **kwargs,
    }


def _pct() -> dict[str, Any]:
    return {
        "native_unit_of_measurement": PERCENTAGE,
        "state_class": SensorStateClass.MEASUREMENT,
        "suggested_display_precision": 2,
    }


def _last_outage(data: SiteData) -> datetime | None:
    return data.outages[-1].start if data.outages else None


def _outage_attrs(data: SiteData) -> dict[str, Any]:
    if not data.outages:
        return {"outages_90d": 0}
    last = data.outages[-1].as_dict()
    return {
        "end": last["end"],
        "duration_s": last["duration_s"],
        "reason": last["reason"],
        "outages_90d": len(data.outages),
        "recent": [o.as_dict() for o in data.outages[-10:]],
    }


SITE_SENSORS: tuple[SiteSensorDescription, ...] = (
    SiteSensorDescription(
        key="response_time",
        **_ms(),
        value_fn=lambda d: d.last.response_ms if d.last else None,
    ),
    SiteSensorDescription(
        key="status_code",
        value_fn=lambda d: d.last.status_code if d.last else None,
        attrs_fn=lambda d: {"error": d.last.error if d.last else None},
    ),
    SiteSensorDescription(
        key="cache_status",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: (
            (d.last.cache_status or "").lower() or None if d.last else None
        ),
        attrs_fn=lambda d: {"server": d.last.server if d.last else None},
    ),
    SiteSensorDescription(
        key="data_center",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.last.colo if d.last else None,
    ),
    SiteSensorDescription(
        key="uptime_24h",
        **_pct(),
        value_fn=lambda d: d.stats.uptime_24h,
        attrs_fn=lambda d: {"checks": d.stats.checks_24h},
    ),
    SiteSensorDescription(
        key="uptime_7d", **_pct(), value_fn=lambda d: d.stats.uptime_7d
    ),
    SiteSensorDescription(
        key="uptime_30d",
        **_pct(),
        value_fn=lambda d: d.stats.uptime_30d,
        attrs_fn=lambda d: {"daily": d.stats.daily},
    ),
    SiteSensorDescription(
        key="response_time_average",
        **_ms(),
        value_fn=lambda d: d.stats.avg_ms,
    ),
    SiteSensorDescription(
        key="response_time_p95", **_ms(), value_fn=lambda d: d.stats.p95_ms
    ),
    SiteSensorDescription(
        key="response_time_fastest",
        **_ms(entity_registry_enabled_default=False),
        value_fn=lambda d: d.stats.min_ms,
    ),
    SiteSensorDescription(
        key="response_time_slowest",
        **_ms(entity_registry_enabled_default=False),
        value_fn=lambda d: d.stats.max_ms,
    ),
    SiteSensorDescription(
        key="speed",
        device_class=SensorDeviceClass.ENUM,
        options=RATINGS,
        value_fn=lambda d: d.stats.rating,
        attrs_fn=lambda d: {
            "fast_share": d.stats.fast_share,
            "slow_share": d.stats.slow_share,
        },
    ),
    SiteSensorDescription(
        key="last_outage",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_last_outage,
        attrs_fn=_outage_attrs,
    ),
)


class SiteSensor(SiteEntity, SensorEntity):
    """A website sensor."""

    entity_description: SiteSensorDescription

    def __init__(
        self, coordinator: SiteCoordinator, description: SiteSensorDescription
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        """Return the state."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes."""
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonitorConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    runtime = entry.runtime_data
    account = runtime.account
    entities: list[SensorEntity] = [TokenExpirySensor(account)]
    for zone_id, zone in account.data.zones.items():
        entities.extend(
            ZoneSensor(account, zone_id, d) for d in ZONE_SENSORS if d.exists_fn(zone)
        )
        analytics = (runtime.analytics.data or {}).get(zone_id)
        if analytics and analytics.traffic is not None:
            entities.extend(
                TrafficSensor(runtime.analytics, zone_id, d) for d in TRAFFIC_SENSORS
            )
        if analytics and analytics.firewall is not None:
            entities.extend(
                FirewallSensor(runtime.analytics, zone_id, d) for d in FIREWALL_SENSORS
            )
    entities.extend(
        AccountFeatureSensor(account, feature)
        for feature in account.data.account_features
    )
    if runtime.status is not None:
        entities.append(PlatformStatusSensor(runtime.status))
        entities.extend(
            ComponentSensor(runtime.status, name)
            for name in entry.options.get(
                CONF_STATUS_COMPONENTS, DEFAULT_STATUS_COMPONENTS
            )
        )
    if runtime.radar is not None:
        entities.extend(RadarSensor(runtime.radar, d) for d in RADAR_SENSORS)
    async_add_entities(entities)
    for subentry_id, site in runtime.sites.items():
        async_add_entities(
            [SiteSensor(site, d) for d in SITE_SENSORS],
            config_subentry_id=subentry_id,
        )
