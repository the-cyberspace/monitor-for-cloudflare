"""Diagnostics for Monitor for Cloudflare.

The token is redacted, as are account ids and names, e-mail addresses, DNS
record contents (they reveal IP addresses) and firewall event details.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_API_TOKEN, PERMISSION_NAMES
from .coordinator import MonitorConfigEntry, RadarCoordinator

TO_REDACT = {
    CONF_API_TOKEN,
    "id",
    "account",
    "owner",
    "email",
    "content",
    "public_key",
    "digest",
    "ds",
    "ray",
    "path",
    "url",
}


def _radar(radar: RadarCoordinator | None) -> dict[str, Any] | None:
    """Return the Radar state; None when this entry has no Radar sensors."""
    if radar is None:
        return None
    return {
        "ok": radar.last_update_success,
        "location": radar.location,
        "asn_from_options": bool(radar.configured_asn),
        "parts": (
            {
                k: v is not None
                for k, v in asdict(radar.data).items()
                if k not in ("location", "asn", "asn_name")
            }
            if radar.data
            else None
        ),
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MonitorConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics for a config entry."""
    runtime = entry.runtime_data
    account = runtime.account.data
    if account is None:
        # The first refresh (in the background) has not finished yet.
        return {
            "entry": async_redact_data(
                {"data": dict(entry.data), "options": dict(entry.options)}, TO_REDACT
            ),
            "started": False,
            "api_requests_since_start": runtime.client.request_count,
        }
    zones: dict[str, Any] = {}
    for index, zone in enumerate(account.zones.values()):
        analytics = (runtime.analytics.data or {}).get(zone.zone["id"])
        zones[f"zone_{index}"] = {
            "status": zone.zone.get("status"),
            "plan": (zone.zone.get("plan") or {}).get("name"),
            "permissions": sorted(zone.permissions),
            "settings_readable": zone.settings is not None,
            "settings": (
                {k: v.get("value") for k, v in zone.settings.items()}
                if zone.settings
                else None
            ),
            "dnssec_status": (zone.dnssec or {}).get("status"),
            "dns_record_count": (
                len(zone.dns_records) if zone.dns_records is not None else None
            ),
            "certificate_source": zone.certificate.source if zone.certificate else None,
            "traffic": (
                asdict(analytics.traffic) if analytics and analytics.traffic else None
            ),
            "firewall_counts": (
                {
                    "blocked": analytics.firewall.blocked,
                    "challenged": analytics.firewall.challenged,
                    "truncated": analytics.firewall.truncated,
                }
                if analytics and analytics.firewall
                else None
            ),
        }
    return {
        "entry": async_redact_data(
            {"data": dict(entry.data), "options": dict(entry.options)}, TO_REDACT
        ),
        "token": async_redact_data(dict(account.token), TO_REDACT),
        "missing_permissions": account.missing,
        "account_features_allowed": sorted(account.account_features),
        "permission_names": PERMISSION_NAMES,
        "zones": zones,
        "api_requests_since_start": runtime.client.request_count,
        "global_sensors": runtime.status is not None,
        "status_page_ok": (
            runtime.status.last_update_success if runtime.status else None
        ),
        "radar": _radar(runtime.radar),
        "sites": [
            {
                "online": site.online,
                "paused": site.paused,
                "samples_24h": len(site.samples),
                "hour_buckets": len(site.buckets),
                "outages": len(site.outages),
            }
            for site in runtime.sites.values()
        ],
    }
