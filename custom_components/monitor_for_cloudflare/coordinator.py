"""Data update coordinators for Monitor for Cloudflare.

Five coordinators run on their own interval so the Cloudflare API limit
(1200 requests per 5 minutes) is never close:

* ``AccountCoordinator``: token, zones, settings, DNSSEC, DNS records,
  certificates and the optional account features (default every 10 min).
* ``AnalyticsCoordinator``: GraphQL traffic and firewall events (15 min).
* ``StatusCoordinator``: the public status page (5 min, no token).
* ``RadarCoordinator``: Cloudflare Radar outages and traffic trends (30 min).
* ``SiteCoordinator``: one per monitored website (default every minute).
"""

from __future__ import annotations

import asyncio
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import logging
import math
import ssl
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.ssl import client_context

from .api import (
    CertificateInfo,
    CheckResult,
    CloudflareAuthError,
    CloudflareClient,
    CloudflareError,
    CloudflarePermissionError,
    StatusPageError,
    async_check_site,
    async_public_ip,
    async_status_summary,
    async_tls_certificate,
    certificate_from_packs,
    parse_time,
)
from .const import (
    ACCOUNT_FEATURES,
    ACCOUNT_PROBE_INTERVAL,
    BLOCK_ACTIONS,
    BUCKET_WINDOW,
    CHALLENGE_ACTIONS,
    CONF_ANALYTICS_INTERVAL,
    CONF_CHECK_INTERVAL,
    CONF_EXPECTED_STATUS,
    CONF_FAILURE_THRESHOLD,
    CONF_FAST_MS,
    CONF_FOLLOW_REDIRECTS,
    CONF_KEYWORD,
    CONF_RADAR_ASN,
    CONF_RADAR_INTERVAL,
    CONF_RADAR_LOCATION,
    CONF_SLOW_MS,
    CONF_STATUS_INTERVAL,
    CONF_TIMEOUT,
    CONF_URL,
    CONF_ZONE_INTERVAL,
    DEFAULT_ANALYTICS_INTERVAL,
    DEFAULT_CHECK_INTERVAL,
    DEFAULT_EXPECTED_STATUS,
    DEFAULT_FAILURE_THRESHOLD,
    DEFAULT_FAST_MS,
    DEFAULT_RADAR_INTERVAL,
    DEFAULT_SLOW_MS,
    DEFAULT_STATUS_INTERVAL,
    DEFAULT_TIMEOUT,
    DEFAULT_ZONE_INTERVAL,
    DOMAIN,
    EVENT_DNS_CHANGED,
    EVENT_FIREWALL,
    EVENT_OUTAGE,
    IGNORED_ACTIONS,
    MAX_EVENTS_PER_POLL,
    MAX_OUTAGES,
    OUTAGE_WINDOW,
    PERMISSION_NAMES,
    RADAR_ASN_REFRESH,
    RADAR_MAX_ITEMS,
    RADAR_RECENT,
    REQUIRED_ZONE_PERMISSIONS,
    SAMPLE_WINDOW,
    STORAGE_VERSION,
    TOKEN_VERIFY_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

TOKEN_EXPIRY_WARNING = timedelta(days=14)


@dataclass(slots=True)
class MonitorRuntime:
    """Everything one config entry keeps at runtime."""

    client: CloudflareClient
    account: AccountCoordinator
    analytics: AnalyticsCoordinator
    status: StatusCoordinator | None
    radar: RadarCoordinator | None
    sites: dict[str, SiteCoordinator] = field(default_factory=dict)
    # First refresh in the background; the platforms follow once it is done.
    start: asyncio.Task[None] | None = None
    platforms_loaded: bool = False


type MonitorConfigEntry = ConfigEntry[MonitorRuntime]


# --------------------------------------------------------------------------
# Account / zones
# --------------------------------------------------------------------------


@dataclass(slots=True)
class ZoneData:
    """Configuration facts of one zone."""

    zone: dict[str, Any]
    settings: dict[str, dict[str, Any]] | None = None
    dnssec: dict[str, Any] | None = None
    dns_records: list[dict[str, Any]] | None = None
    certificate: CertificateInfo | None = None
    dns_changes: list[dict[str, Any]] = field(default_factory=list)

    @property
    def permissions(self) -> set[str]:
        """Return the permissions the token has on this zone."""
        return set(self.zone.get("permissions") or [])

    def setting(self, key: str) -> Any:
        """Return the value of a zone setting, or None."""
        if self.settings is None or key not in self.settings:
            return None
        return self.settings[key].get("value")


@dataclass(slots=True)
class AccountData:
    """Result of one account poll."""

    token: dict[str, Any]
    zones: dict[str, ZoneData]
    account_features: dict[str, list[Any]]
    missing: dict[str, list[str]]
    poll: int = 0


class AccountCoordinator(DataUpdateCoordinator[AccountData]):
    """Token, zones and zone configuration."""

    config_entry: MonitorConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: MonitorConfigEntry, client: CloudflareClient
    ) -> None:
        """Initialise the coordinator."""
        minutes = entry.options.get(CONF_ZONE_INTERVAL, DEFAULT_ZONE_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} account",
            update_interval=timedelta(minutes=minutes),
        )
        self.client = client
        self._token: dict[str, Any] | None = None
        self._token_checked: datetime | None = None
        self._account_checked: datetime | None = None
        self._account: dict[str, list[Any]] = {}
        self._account_missing: list[str] = []
        self._ssl: ssl.SSLContext | None = None
        self._poll = 0

    @callback
    def async_set_token(self, token: dict[str, Any]) -> None:
        """Use a token check done during setup, so the first refresh skips it."""
        now = dt_util.utcnow()
        self._token = token
        self._token_checked = now
        self._update_token_issue(now)

    async def _async_update_data(self) -> AccountData:
        try:
            return await self._async_fetch()
        except CloudflareAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except CloudflareError as err:
            raise UpdateFailed(f"Cloudflare API: {err}") from err

    async def _async_fetch(self) -> AccountData:
        now = dt_util.utcnow()
        if (
            self._token is None
            or self._token_checked is None
            or now - self._token_checked >= TOKEN_VERIFY_INTERVAL
        ):
            self._token = await self.client.async_verify_token()
            self._token_checked = now
            self._update_token_issue(now)
        old = self.data.zones if self.data else {}
        zones: dict[str, ZoneData] = {}
        missing: dict[str, list[str]] = {}
        for zone in await self.client.async_list_zones():
            data = ZoneData(zone=zone)
            perms = data.permissions
            if lacking := [p for p in REQUIRED_ZONE_PERMISSIONS if p not in perms]:
                missing[zone["name"]] = [PERMISSION_NAMES[p] for p in lacking]
            data.settings = await self._optional(self.client.async_zone_settings, zone)
            data.dnssec = await self._optional(self.client.async_dnssec, zone)
            data.dns_records = await self._optional(self.client.async_dns_records, zone)
            data.certificate = await self._async_certificate(zone, missing)
            previous = old.get(zone["id"])
            if previous and previous.dns_records is not None and data.dns_records:
                data.dns_changes = dns_diff(previous.dns_records, data.dns_records)
                for change in data.dns_changes:
                    self.hass.bus.async_fire(
                        EVENT_DNS_CHANGED, {"zone": zone["name"], **change}
                    )
            zones[zone["id"]] = data
        await self._async_account_features(zones, now)
        if self._account_missing:
            missing["account"] = [PERMISSION_NAMES[f] for f in self._account_missing]
        self._update_permission_issue(
            {k: v for k, v in missing.items() if k != "account"}
        )
        self._poll += 1
        return AccountData(
            token=dict(self._token),
            zones=zones,
            account_features=dict(self._account),
            missing=missing,
            poll=self._poll,
        )

    async def _optional(
        self, method: Callable[[str], Any], zone: dict[str, Any]
    ) -> Any:
        try:
            return await method(zone["id"])
        except CloudflarePermissionError:
            return None

    async def _async_certificate(
        self, zone: dict[str, Any], missing: dict[str, list[str]]
    ) -> CertificateInfo | None:
        try:
            packs = await self.client.async_certificate_packs(zone["id"])
        except CloudflarePermissionError:
            packs = None
            missing.setdefault(f"{zone['name']} (optional)", []).append(
                PERMISSION_NAMES["certificates"]
            )
        if packs and (info := certificate_from_packs(packs)):
            return info
        # Fallback: look at the certificate a visitor gets.
        if self._ssl is None:
            self._ssl = client_context()
        try:
            return await async_tls_certificate(zone["name"], self._ssl)
        except (OSError, TimeoutError, ssl.SSLError) as err:
            _LOGGER.debug("TLS certificate check for %s failed: %s", zone["name"], err)
            return None

    async def _async_account_features(
        self, zones: dict[str, ZoneData], now: datetime
    ) -> None:
        """Refresh allowed account features; re-probe missing ones every 6 h."""
        probe = (
            self._account_checked is None
            or now - self._account_checked >= ACCOUNT_PROBE_INTERVAL
        )
        if probe:
            self._account_checked = now
        accounts = sorted(
            {
                z.zone["account"]["id"]
                for z in zones.values()
                if (z.zone.get("account") or {}).get("id")
            }
        )
        found: dict[str, list[Any]] = {}
        lacking: list[str] = []
        for feature in ACCOUNT_FEATURES:
            if not probe and feature not in self._account:
                lacking.append(feature)
                continue
            items: list[Any] = []
            allowed = False
            for account_id in accounts:
                try:
                    items.extend(
                        await self.client.async_account_list(account_id, feature)
                    )
                    allowed = True
                except CloudflarePermissionError:
                    continue
            if allowed:
                found[feature] = items
            else:
                lacking.append(feature)
        self._account = found
        self._account_missing = lacking

    def _update_token_issue(self, now: datetime) -> None:
        issue_id = f"token_expiring_{self.config_entry.entry_id}"
        expires = parse_time((self._token or {}).get("expires_on"))
        if expires and expires - now < TOKEN_EXPIRY_WARNING:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="token_expiring",
                translation_placeholders={
                    "title": self.config_entry.title,
                    "date": dt_util.as_local(expires).strftime("%Y-%m-%d"),
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    def _update_permission_issue(self, missing: dict[str, list[str]]) -> None:
        issue_id = f"missing_permissions_{self.config_entry.entry_id}"
        required = {k: v for k, v in missing.items() if not k.endswith("(optional)")}
        if required:
            text = "; ".join(f"{zone}: {', '.join(p)}" for zone, p in required.items())
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="missing_permissions",
                translation_placeholders={
                    "title": self.config_entry.title,
                    "permissions": text,
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)


def _record_key(record: dict[str, Any]) -> tuple[Any, ...]:
    return (
        record.get("type"),
        record.get("name"),
        record.get("content"),
        record.get("proxied"),
        record.get("ttl"),
        record.get("priority"),
    )


def dns_diff(
    old: list[dict[str, Any]], new: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Return added, removed and changed records (by record id)."""
    before = {r.get("id"): r for r in old}
    after = {r.get("id"): r for r in new}
    changes: list[dict[str, Any]] = []

    def short(record: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": record.get("type"),
            "name": record.get("name"),
            "content": record.get("content"),
            "proxied": record.get("proxied"),
        }

    for rid, record in after.items():
        if rid not in before:
            changes.append({"change": "record_added", **short(record)})
        elif _record_key(before[rid]) != _record_key(record):
            changes.append(
                {
                    "change": "record_changed",
                    **short(record),
                    "old_content": before[rid].get("content"),
                    "old_proxied": before[rid].get("proxied"),
                }
            )
    changes.extend(
        {"change": "record_removed", **short(record)}
        for rid, record in before.items()
        if rid not in after
    )
    return changes


# --------------------------------------------------------------------------
# GraphQL analytics
# --------------------------------------------------------------------------

TRAFFIC_QUERY = """
query ($zone: String!, $since: Time!, $until: Time!, $day0: Date!, $day1: Date!) {
  viewer {
    zones(filter: {zoneTag: $zone}) {
      hours: httpRequests1hGroups(
        limit: 30
        filter: {datetime_geq: $since, datetime_lt: $until}
        orderBy: [datetime_ASC]
      ) {
        dimensions { datetime }
        sum {
          requests cachedRequests bytes cachedBytes threats pageViews
          encryptedRequests
          responseStatusMap { edgeResponseStatus requests }
          countryMap { clientCountryName requests threats }
        }
      }
      days: httpRequests1dGroups(
        limit: 2
        filter: {date_geq: $day0, date_leq: $day1}
        orderBy: [date_ASC]
      ) {
        dimensions { date }
        uniq { uniques }
        sum { requests pageViews }
      }
    }
  }
}
"""

FIREWALL_QUERY = """
query ($zone: String!, $since: Time!, $until: Time!, $ignored: [String!]) {
  viewer {
    zones(filter: {zoneTag: $zone}) {
      events: firewallEventsAdaptive(
        limit: 1000
        filter: {datetime_geq: $since, datetime_lt: $until, action_notin: $ignored}
        orderBy: [datetime_DESC]
      ) {
        action source ruleId description clientCountryName
        clientRequestHTTPHost clientRequestPath datetime rayName
      }
    }
  }
}
"""


@dataclass(slots=True)
class TrafficData:
    """Derived 24-hour traffic figures of one zone."""

    requests: int = 0
    cached_requests: int = 0
    bytes: int = 0
    cached_bytes: int = 0
    threats: int = 0
    page_views: int = 0
    encrypted_requests: int = 0
    requests_last_hour: int | None = None
    status_classes: dict[str, int] = field(default_factory=dict)
    top_countries: dict[str, int] = field(default_factory=dict)
    uniques_today: int | None = None
    uniques_yesterday: int | None = None
    hours: int = 0

    def percent(self, part: int) -> float | None:
        """Return part of all requests as a percentage."""
        if not self.requests:
            return None
        return round(part / self.requests * 100, 1)


@dataclass(slots=True)
class FirewallData:
    """Firewall events of the last 24 hours."""

    blocked: int = 0
    challenged: int = 0
    total: int = 0
    truncated: bool = False
    by_rule: dict[str, int] = field(default_factory=dict)
    by_country: dict[str, int] = field(default_factory=dict)
    by_source: dict[str, int] = field(default_factory=dict)
    last: dict[str, Any] | None = None
    new_events: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class ZoneAnalytics:
    """Analytics of one zone; None parts are not allowed for this token."""

    traffic: TrafficData | None = None
    firewall: FirewallData | None = None


def parse_traffic(
    data: dict[str, Any], now: datetime, today: str, yesterday: str
) -> TrafficData:
    """Turn the GraphQL answer into totals."""
    zone = (data.get("viewer") or {}).get("zones") or [{}]
    hours = zone[0].get("hours") or []
    days = zone[0].get("days") or []
    out = TrafficData(hours=len(hours))
    statuses: Counter[str] = Counter()
    countries: Counter[str] = Counter()
    last_full = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    for group in hours:
        total = group.get("sum") or {}
        out.requests += int(total.get("requests") or 0)
        out.cached_requests += int(total.get("cachedRequests") or 0)
        out.bytes += int(total.get("bytes") or 0)
        out.cached_bytes += int(total.get("cachedBytes") or 0)
        out.threats += int(total.get("threats") or 0)
        out.page_views += int(total.get("pageViews") or 0)
        out.encrypted_requests += int(total.get("encryptedRequests") or 0)
        for item in total.get("responseStatusMap") or []:
            code = int(item.get("edgeResponseStatus") or 0)
            statuses[f"{code // 100}xx"] += int(item.get("requests") or 0)
        for item in total.get("countryMap") or []:
            countries[str(item.get("clientCountryName"))] += int(
                item.get("requests") or 0
            )
        started = parse_time((group.get("dimensions") or {}).get("datetime"))
        if started == last_full:
            out.requests_last_hour = int(total.get("requests") or 0)
    out.status_classes = dict(sorted(statuses.items()))
    out.top_countries = dict(countries.most_common(10))
    for day in days:
        date = (day.get("dimensions") or {}).get("date")
        uniques = int((day.get("uniq") or {}).get("uniques") or 0)
        if date == today:
            out.uniques_today = uniques
        elif date == yesterday:
            out.uniques_yesterday = uniques
    return out


def parse_firewall(data: dict[str, Any]) -> tuple[FirewallData, list[dict[str, Any]]]:
    """Count firewall events; return the counts and the raw events."""
    zone = (data.get("viewer") or {}).get("zones") or [{}]
    events: list[dict[str, Any]] = zone[0].get("events") or []
    out = FirewallData(total=len(events), truncated=len(events) >= 1000)
    rules: Counter[str] = Counter()
    countries: Counter[str] = Counter()
    sources: Counter[str] = Counter()
    for event in events:
        action = str(event.get("action"))
        if action in BLOCK_ACTIONS:
            out.blocked += 1
        elif action in CHALLENGE_ACTIONS:
            out.challenged += 1
        rules[str(event.get("description") or event.get("ruleId") or "?")] += 1
        countries[str(event.get("clientCountryName") or "?")] += 1
        sources[str(event.get("source") or "?")] += 1
    out.by_rule = dict(rules.most_common(10))
    out.by_country = dict(countries.most_common(10))
    out.by_source = dict(sources.most_common())
    if events:
        out.last = short_event(events[0])
    return out, events


def short_event(event: dict[str, Any]) -> dict[str, Any]:
    """Return the event fields shown in Home Assistant (no client IP)."""
    return {
        "time": event.get("datetime"),
        "action": event.get("action"),
        "rule": event.get("description") or event.get("ruleId"),
        "source": event.get("source"),
        "country": event.get("clientCountryName"),
        "host": event.get("clientRequestHTTPHost"),
        "path": event.get("clientRequestPath"),
        "ray": event.get("rayName"),
    }


class AnalyticsCoordinator(DataUpdateCoordinator[dict[str, ZoneAnalytics]]):
    """GraphQL Analytics for every zone the token may read analytics of."""

    config_entry: MonitorConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: MonitorConfigEntry,
        client: CloudflareClient,
        account: AccountCoordinator,
    ) -> None:
        """Initialise the coordinator."""
        minutes = entry.options.get(CONF_ANALYTICS_INTERVAL, DEFAULT_ANALYTICS_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} analytics",
            update_interval=timedelta(minutes=minutes),
        )
        self.client = client
        self.account = account
        # Rays already seen per zone; None until the first poll (baseline).
        self._seen: dict[str, set[str]] = {}

    async def _async_update_data(self) -> dict[str, ZoneAnalytics]:
        now = dt_util.utcnow().replace(microsecond=0)
        since = now - timedelta(hours=24)
        today = now.date()
        variables = {
            "since": since.isoformat().replace("+00:00", "Z"),
            "until": now.isoformat().replace("+00:00", "Z"),
            "day0": (today - timedelta(days=1)).isoformat(),
            "day1": today.isoformat(),
            "ignored": IGNORED_ACTIONS,
        }
        result: dict[str, ZoneAnalytics] = {}
        zones = self.account.data.zones if self.account.data else {}
        try:
            for zone_id, zone in zones.items():
                result[zone_id] = await self._async_zone(zone_id, zone, variables, now)
        except CloudflareAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except CloudflareError as err:
            raise UpdateFailed(f"Cloudflare GraphQL: {err}") from err
        return result

    async def _async_zone(
        self,
        zone_id: str,
        zone: ZoneData,
        variables: dict[str, Any],
        now: datetime,
    ) -> ZoneAnalytics:
        out = ZoneAnalytics()
        if "#analytics:read" not in zone.permissions:
            return out
        base = {
            "zone": zone_id,
            "since": variables["since"],
            "until": variables["until"],
        }
        try:
            traffic = await self.client.async_graphql(
                TRAFFIC_QUERY,
                {**base, "day0": variables["day0"], "day1": variables["day1"]},
            )
            out.traffic = parse_traffic(
                traffic, now, variables["day1"], variables["day0"]
            )
        except CloudflarePermissionError as err:
            _LOGGER.debug("Traffic analytics not allowed for %s: %s", zone_id, err)
        try:
            raw = await self.client.async_graphql(
                FIREWALL_QUERY, {**base, "ignored": variables["ignored"]}
            )
        except CloudflarePermissionError as err:
            _LOGGER.debug("Firewall events not allowed for %s: %s", zone_id, err)
            return out
        firewall, events = parse_firewall(raw)
        rays = {str(e.get("rayName")) for e in events}
        if zone_id in self._seen:
            fresh = [
                e for e in events if str(e.get("rayName")) not in self._seen[zone_id]
            ]
            # Oldest first, and never a flood after a long pause.
            for event in reversed(fresh[:MAX_EVENTS_PER_POLL]):
                short = short_event(event)
                firewall.new_events.append(short)
                self.hass.bus.async_fire(
                    EVENT_FIREWALL, {"zone": zone.zone.get("name"), **short}
                )
        self._seen[zone_id] = rays
        out.firewall = firewall
        return out


# --------------------------------------------------------------------------
# Status page
# --------------------------------------------------------------------------


@dataclass(slots=True)
class StatusData:
    """The parts of the status page the entities use."""

    indicator: str
    description: str
    incidents: list[dict[str, Any]]
    maintenances: list[dict[str, Any]]
    components: dict[str, dict[str, Any]]


class StatusCoordinator(DataUpdateCoordinator[StatusData]):
    """Public Cloudflare status page (no token needed)."""

    config_entry: MonitorConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: MonitorConfigEntry,
        session: aiohttp.ClientSession,
        user_agent: str,
    ) -> None:
        """Initialise the coordinator."""
        minutes = entry.options.get(CONF_STATUS_INTERVAL, DEFAULT_STATUS_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} status",
            update_interval=timedelta(minutes=minutes),
        )
        self._session = session
        self._user_agent = user_agent

    async def _async_update_data(self) -> StatusData:
        try:
            raw = await async_status_summary(self._session, self._user_agent)
        except StatusPageError as err:
            raise UpdateFailed(f"Status page: {err}") from err
        status = raw.get("status") or {}
        return StatusData(
            indicator=str(status.get("indicator") or "none"),
            description=str(status.get("description") or ""),
            incidents=[
                {
                    "name": i.get("name"),
                    "status": i.get("status"),
                    "impact": i.get("impact"),
                    "started": i.get("started_at") or i.get("created_at"),
                    "url": i.get("shortlink"),
                }
                for i in raw.get("incidents") or []
                if i.get("status") not in ("resolved", "postmortem")
            ],
            maintenances=[
                {
                    "name": m.get("name"),
                    "status": m.get("status"),
                    "scheduled_for": m.get("scheduled_for"),
                    "scheduled_until": m.get("scheduled_until"),
                }
                for m in raw.get("scheduled_maintenances") or []
            ],
            components={
                str(c.get("name")): {
                    "id": c.get("id"),
                    "status": c.get("status"),
                    "group": bool(c.get("group")),
                }
                for c in raw.get("components") or []
            },
        )


# --------------------------------------------------------------------------
# Cloudflare Radar
# --------------------------------------------------------------------------


@dataclass(slots=True)
class RadarOutages:
    """Outage annotations and traffic anomalies of a country or network."""

    active: int
    recent: int
    latest: dict[str, Any] | None
    anomalies_active: int
    anomalies_recent: int


@dataclass(slots=True)
class RadarTrend:
    """Traffic in the last complete hour compared with a week before."""

    change: float
    measured_at: str
    compared_with: str


@dataclass(slots=True)
class RadarData:
    """Result of one Radar poll; a part is None when it is not available."""

    location: str | None = None
    asn: int | None = None
    asn_name: str | None = None
    country_outages: RadarOutages | None = None
    provider_outages: RadarOutages | None = None
    country_traffic: RadarTrend | None = None
    provider_traffic: RadarTrend | None = None


def _is_active(item: dict[str, Any], now: datetime) -> bool:
    end = parse_time(item.get("endDate"))
    return end is None or end > now


def _codes(*details: Any) -> set[str]:
    codes: set[str] = set()
    for detail in details:
        for item in detail if isinstance(detail, list) else [detail]:
            if not isinstance(item, dict):
                continue
            code = item.get("code") or (item.get("location") or {}).get("code")
            if code:
                codes.add(str(code).upper())
    return codes


def in_location(item: dict[str, Any], location: str) -> bool:
    """Whether an outage or anomaly concerns a country.

    Radar's location filter skips outages of a single network (ASN) in that
    country, so the worldwide list is filtered here instead.
    """
    codes = {str(c).upper() for c in item.get("locations") or []}
    codes |= {
        str(e.get("entityLocation")).upper()
        for e in item.get("entities") or []
        if e.get("entityLocation")
    }
    codes |= _codes(
        item.get("locationsDetails"),
        item.get("asnsDetails"),
        item.get("locationDetails"),
        item.get("asnDetails"),
    )
    return location.upper() in codes


def short_annotation(item: dict[str, Any]) -> dict[str, Any]:
    """Return the few fields of an outage annotation that fit in an attribute."""
    outage = item.get("outage") or {}
    return {
        "description": str(item.get("description") or "")[:255] or None,
        "start": item.get("startDate"),
        "end": item.get("endDate"),
        "cause": outage.get("outageCause"),
        "type": outage.get("outageType"),
        "scope": item.get("scope"),
        "url": item.get("linkedUrl"),
    }


def parse_outages(
    annotations: list[dict[str, Any]],
    anomalies: list[dict[str, Any]],
    now: datetime,
) -> RadarOutages:
    """Count active and recent outages and pick the latest one."""
    # False positives of the automatic anomaly detection are left out.
    anomalies = [a for a in anomalies if a.get("status") != "FP"]
    latest = max(
        annotations,
        key=lambda a: (
            parse_time(a.get("startDate")) or datetime.min.replace(tzinfo=UTC)
        ),
        default=None,
    )
    return RadarOutages(
        active=sum(1 for a in annotations if _is_active(a, now)),
        recent=len(annotations),
        latest=short_annotation(latest) if latest else None,
        anomalies_active=sum(1 for a in anomalies if _is_active(a, now)),
        anomalies_recent=len(anomalies),
    )


def parse_trend(result: dict[str, Any]) -> RadarTrend | None:
    """Compare the last complete hour with the same hour a week earlier.

    Radar normalises a series to its maximum, so the ratio of two points of
    the same series is the real ratio of the traffic.
    """
    serie = result.get("serie_0") or {}
    meta = result.get("meta") or {}
    updated = parse_time(meta.get("lastUpdated"))
    points: dict[datetime, float] = {}
    for stamp, value in zip(
        serie.get("timestamps") or [], serie.get("values") or [], strict=False
    ):
        when = parse_time(stamp)
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        # Skip an hour that is not complete yet: it would look like a dip.
        if when is None or (updated and when + timedelta(hours=1) > updated):
            continue
        points[when] = number
    if not points:
        return None
    last = max(points)
    before = points.get(last - timedelta(days=7))
    if not before:
        return None
    return RadarTrend(
        change=round((points[last] / before - 1) * 100, 1),
        measured_at=last.isoformat(),
        compared_with=(last - timedelta(days=7)).isoformat(),
    )


class RadarCoordinator(DataUpdateCoordinator[RadarData]):
    """Cloudflare Radar: internet outages and traffic of the country and provider.

    About 7 requests per poll (default every 30 minutes). Each part fails on its
    own; a failed part keeps its previous value.
    """

    config_entry: MonitorConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: MonitorConfigEntry,
        client: CloudflareClient,
        session: aiohttp.ClientSession,
        user_agent: str,
    ) -> None:
        """Initialise the coordinator."""
        minutes = entry.options.get(CONF_RADAR_INTERVAL, DEFAULT_RADAR_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} radar",
            update_interval=timedelta(minutes=minutes),
        )
        self.client = client
        self._session = session
        self._user_agent = user_agent
        location = str(entry.options.get(CONF_RADAR_LOCATION) or "").strip()
        self.location: str | None = (
            location or hass.config.country or ""
        ).upper() or None
        self.configured_asn = int(entry.options.get(CONF_RADAR_ASN) or 0)
        self._asn: tuple[int, str | None] | None = None
        self._asn_checked: datetime | None = None

    async def _async_resolve_asn(self, now: datetime) -> tuple[int, str | None] | None:
        """Return the provider network: from the options or the public IP."""
        if self._asn is not None and (
            self.configured_asn
            or (self._asn_checked and now - self._asn_checked < RADAR_ASN_REFRESH)
        ):
            return self._asn
        if self.configured_asn:
            result = await self.client.async_radar(
                f"/entities/asns/{self.configured_asn}", {}
            )
            name = (result.get("asn") or {}).get("name")
            self._asn = (self.configured_asn, str(name) if name else None)
        else:
            ip = await async_public_ip(self._session, self._user_agent)
            result = await self.client.async_radar("/entities/ip", {"ip": ip})
            info = result.get("ip") or {}
            if not str(info.get("asn") or "").isdigit():
                return self._asn
            name = info.get("asnOrgName") or info.get("asnName")
            self._asn = (int(info["asn"]), str(name) if name else None)
        self._asn_checked = now
        return self._asn

    async def _async_outages(
        self, now: datetime, *, location: str | None = None, asn: int | None = None
    ) -> RadarOutages:
        query = {"dateRange": RADAR_RECENT, "limit": str(RADAR_MAX_ITEMS)}
        if asn is not None:
            query["asn"] = str(asn)
        outages = list(
            (await self.client.async_radar("/annotations/outages", query)).get(
                "annotations"
            )
            or []
        )
        anomalies = list(
            (await self.client.async_radar("/traffic_anomalies", query)).get(
                "trafficAnomalies"
            )
            or []
        )
        if location:
            outages = [a for a in outages if in_location(a, location)]
            anomalies = [a for a in anomalies if in_location(a, location)]
        return parse_outages(outages, anomalies, now)

    async def _async_trend(self, path: str, scope: dict[str, str]) -> RadarTrend | None:
        result = await self.client.async_radar(
            path, {**scope, "dateRange": "8d", "aggInterval": "1h"}
        )
        return parse_trend(result)

    async def _async_update_data(self) -> RadarData:
        now = dt_util.utcnow()
        old = self.data or RadarData()
        data = RadarData(location=self.location)
        failures: list[str] = []
        attempts = 0

        async def part(name: str, call: Any, previous: Any) -> Any:
            nonlocal attempts
            attempts += 1
            try:
                return await call
            except (CloudflareAuthError, CloudflarePermissionError):
                raise
            except CloudflareError as err:
                _LOGGER.debug("Radar %s failed: %s", name, err)
                failures.append(f"{name}: {err}")
                return previous

        try:
            if self.location:
                data.country_outages = await part(
                    "outages",
                    self._async_outages(now, location=self.location),
                    old.country_outages,
                )
                data.country_traffic = await part(
                    "http traffic",
                    self._async_trend("/http/timeseries", {"location": self.location}),
                    old.country_traffic,
                )
            asn = await part("provider", self._async_resolve_asn(now), self._asn)
            if asn is not None:
                data.asn, data.asn_name = asn
                data.provider_outages = await part(
                    "provider outages",
                    self._async_outages(now, asn=asn[0]),
                    old.provider_outages,
                )
                data.provider_traffic = await part(
                    "provider traffic",
                    self._async_trend("/netflows/timeseries", {"asn": str(asn[0])}),
                    old.provider_traffic,
                )
        except CloudflarePermissionError as err:
            raise UpdateFailed(
                f"Radar needs the token permission Account → Radar → Read: {err}"
            ) from err
        except CloudflareAuthError as err:
            raise UpdateFailed(f"Radar: {err}") from err
        if attempts and len(failures) == attempts:
            raise UpdateFailed(f"Radar: {'; '.join(failures)}")
        return data


# --------------------------------------------------------------------------
# Website checks
# --------------------------------------------------------------------------


@dataclass(slots=True)
class Outage:
    """A period in which the site was offline."""

    start: datetime
    end: datetime | None
    reason: str | None

    @property
    def duration(self) -> timedelta | None:
        """Return how long the outage lasted (so far)."""
        return (self.end or dt_util.utcnow()) - self.start

    def as_dict(self) -> dict[str, Any]:
        """Serialise for storage and attributes."""
        duration = self.duration
        return {
            "start": self.start.isoformat(),
            "end": self.end.isoformat() if self.end else None,
            "duration_s": round(duration.total_seconds()) if duration else None,
            "reason": self.reason,
        }


@dataclass(slots=True)
class SiteStats:
    """Statistics derived from the stored checks."""

    uptime_24h: float | None = None
    uptime_7d: float | None = None
    uptime_30d: float | None = None
    avg_ms: float | None = None
    p95_ms: float | None = None
    min_ms: float | None = None
    max_ms: float | None = None
    fast_share: float | None = None
    slow_share: float | None = None
    rating: str | None = None
    checks_24h: int = 0
    daily: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class SiteData:
    """What the website entities show."""

    last: CheckResult | None
    online: bool | None
    online_since: datetime | None
    consecutive_failures: int
    stats: SiteStats
    outages: list[Outage]
    paused: bool
    event: str | None = None


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


class SiteCoordinator(DataUpdateCoordinator[SiteData]):
    """Checks one website and keeps 30 days of compact history."""

    config_entry: MonitorConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: MonitorConfigEntry,
        subentry: ConfigSubentry,
        session: aiohttp.ClientSession,
        user_agent: str,
    ) -> None:
        """Initialise the coordinator."""
        self.subentry = subentry
        conf = subentry.data
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} site {subentry.title}",
            update_interval=timedelta(
                seconds=conf.get(CONF_CHECK_INTERVAL, DEFAULT_CHECK_INTERVAL)
            ),
            always_update=True,
        )
        self._session = session
        self._user_agent = user_agent
        self.url: str = conf[CONF_URL]
        self.timeout = float(conf.get(CONF_TIMEOUT, DEFAULT_TIMEOUT))
        self.threshold = int(
            conf.get(CONF_FAILURE_THRESHOLD, DEFAULT_FAILURE_THRESHOLD)
        )
        self.keyword: str | None = conf.get(CONF_KEYWORD) or None
        self.follow_redirects = bool(conf.get(CONF_FOLLOW_REDIRECTS, True))
        self.expected = parse_expected(
            conf.get(CONF_EXPECTED_STATUS, DEFAULT_EXPECTED_STATUS)
        )
        self.fast_ms = float(entry.options.get(CONF_FAST_MS, DEFAULT_FAST_MS))
        self.slow_ms = float(entry.options.get(CONF_SLOW_MS, DEFAULT_SLOW_MS))
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.{subentry.subentry_id}"
        )
        # (timestamp, response ms or None, ok) of the last 24 hours.
        self.samples: deque[tuple[float, float | None, bool]] = deque()
        # hour timestamp -> [checks, failures] of the last 30 days.
        self.buckets: dict[int, list[int]] = {}
        self.outages: list[Outage] = []
        self.failures = 0
        self.first_failure: datetime | None = None
        self.online: bool | None = None
        self.online_since: datetime | None = None
        self.paused = False
        self.last: CheckResult | None = None

    async def async_load_history(self) -> None:
        """Load the stored history (during setup, before the first check)."""
        stored = await self._store.async_load() or {}
        self.samples = deque(
            (float(t), None if m is None else float(m), bool(ok))
            for t, m, ok in stored.get("samples", [])
        )
        self.buckets = {int(k): list(v) for k, v in stored.get("buckets", {}).items()}
        self.outages = [
            Outage(
                start=dt_util.parse_datetime(o["start"]) or dt_util.utcnow(),
                end=dt_util.parse_datetime(o["end"]) if o.get("end") else None,
                reason=o.get("reason"),
            )
            for o in stored.get("outages", [])
        ]
        self.paused = bool(stored.get("paused", False))
        since = stored.get("online_since")
        self.online_since = dt_util.parse_datetime(since) if since else None
        self.online = stored.get("online")

    def _serialize(self) -> dict[str, Any]:
        return {
            "samples": [list(s) for s in self.samples],
            "buckets": {str(k): v for k, v in self.buckets.items()},
            "outages": [o.as_dict() for o in self.outages],
            "paused": self.paused,
            "online": self.online,
            "online_since": self.online_since.isoformat()
            if self.online_since
            else None,
        }

    async def async_save(self) -> None:
        """Write the history now (on unload)."""
        await self._store.async_save(self._serialize())

    async def async_remove_store(self) -> None:
        """Delete the history (subentry removed)."""
        await self._store.async_remove()

    @callback
    def async_set_paused(self, paused: bool) -> None:
        """Pause or resume checking."""
        self.paused = paused
        self._store.async_delay_save(self._serialize, 5)
        self.async_set_updated_data(self._build(None))

    async def _async_update_data(self) -> SiteData:
        if self.paused:
            return self._build(None)
        result = await async_check_site(
            self._session,
            self.url,
            timeout=self.timeout,
            expected=self.expected,
            keyword=self.keyword,
            follow_redirects=self.follow_redirects,
            user_agent=self._user_agent,
        )
        event = self.record(result)
        self._store.async_delay_save(self._serialize, 120)
        return self._build(event)

    def record(self, result: CheckResult) -> str | None:
        """Add one check result; return 'outage_started'/'outage_ended'."""
        self.last = result
        ts = result.checked_at.timestamp()
        self.samples.append((ts, result.response_ms, result.ok))
        hour = int(ts // 3600 * 3600)
        bucket = self.buckets.setdefault(hour, [0, 0])
        bucket[0] += 1
        if not result.ok:
            bucket[1] += 1
        self._prune(ts)
        event: str | None = None
        if result.ok:
            if self.online is not True:
                self.online_since = result.checked_at
                if self.outages and self.outages[-1].end is None:
                    self.outages[-1].end = result.checked_at
                    event = "outage_ended"
            self.online = True
            self.failures = 0
            self.first_failure = None
        else:
            self.failures += 1
            if self.failures == 1:
                self.first_failure = result.checked_at
            if self.failures >= self.threshold and self.online is not False:
                self.online = False
                self.online_since = self.first_failure
                self.outages.append(
                    Outage(self.first_failure or result.checked_at, None, result.error)
                )
                self.outages = self.outages[-MAX_OUTAGES:]
                event = "outage_started"
        if event:
            outage = self.outages[-1].as_dict()
            self.hass.bus.async_fire(
                EVENT_OUTAGE,
                {"url": self.url, "name": self.subentry.title, "type": event, **outage},
            )
        return event

    def _prune(self, now: float) -> None:
        while self.samples and self.samples[0][0] < now - SAMPLE_WINDOW.total_seconds():
            self.samples.popleft()
        oldest = now - BUCKET_WINDOW.total_seconds()
        for hour in [h for h in self.buckets if h < oldest - 3600]:
            del self.buckets[hour]
        cutoff = dt_util.utcnow() - OUTAGE_WINDOW
        self.outages = [o for o in self.outages if (o.end or cutoff) >= cutoff]

    def _uptime(self, since: float) -> float | None:
        checks = fails = 0
        for hour, (count, failed) in self.buckets.items():
            if hour + 3600 > since:
                checks += count
                fails += failed
        if not checks:
            return None
        return round((checks - fails) / checks * 100, 2)

    def stats(self) -> SiteStats:
        """Compute the derived statistics."""
        now = dt_util.utcnow().timestamp()
        out = SiteStats(checks_24h=len(self.samples))
        if self.samples:
            good = sum(1 for _, _, ok in self.samples if ok)
            out.uptime_24h = round(good / len(self.samples) * 100, 2)
        out.uptime_7d = self._uptime(now - 7 * 86400)
        out.uptime_30d = self._uptime(now - 30 * 86400)
        times = [m for _, m, ok in self.samples if ok and m is not None]
        if times:
            out.avg_ms = round(sum(times) / len(times))
            out.p95_ms = round(percentile(times, 95) or 0)
            out.min_ms = round(min(times))
            out.max_ms = round(max(times))
            out.fast_share = round(
                sum(1 for t in times if t < self.fast_ms) / len(times) * 100, 1
            )
            out.slow_share = round(
                sum(1 for t in times if t >= self.slow_ms) / len(times) * 100, 1
            )
            if out.avg_ms < self.fast_ms:
                out.rating = "fast"
            elif out.avg_ms >= self.slow_ms:
                out.rating = "slow"
            else:
                out.rating = "moderate"
        days: dict[str, list[int]] = {}
        for hour, (count, failed) in sorted(self.buckets.items()):
            day = dt_util.as_local(datetime.fromtimestamp(hour, UTC)).date().isoformat()
            total = days.setdefault(day, [0, 0])
            total[0] += count
            total[1] += failed
        out.daily = [
            {"date": day, "uptime": round((c - f) / c * 100, 2), "checks": c}
            for day, (c, f) in days.items()
            if c
        ][-30:]
        return out

    def _build(self, event: str | None) -> SiteData:
        return SiteData(
            last=self.last,
            online=None if self.paused else self.online,
            online_since=self.online_since,
            consecutive_failures=self.failures,
            stats=self.stats(),
            outages=list(self.outages),
            paused=self.paused,
            event=event,
        )


def parse_expected(value: str | list[Any]) -> set[int]:
    """Parse '200, 301-302' into {200, 301, 302}."""
    parts = (
        value if isinstance(value, list) else str(value).replace(";", ",").split(",")
    )
    codes: set[int] = set()
    for raw in parts:
        part = str(raw).strip()
        if not part:
            continue
        if "-" in part:
            low, high = (int(x) for x in part.split("-", 1))
            codes.update(range(low, high + 1))
        else:
            codes.add(int(part))
    return codes or {200}
