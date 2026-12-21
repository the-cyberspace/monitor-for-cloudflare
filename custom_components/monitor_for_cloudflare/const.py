"""Constants for Monitor for Cloudflare."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "monitor_for_cloudflare"

CONF_API_TOKEN: Final = "api_token"

# Entry options.
CONF_ZONE_INTERVAL: Final = "zone_interval"
CONF_ANALYTICS_INTERVAL: Final = "analytics_interval"
CONF_STATUS_INTERVAL: Final = "status_interval"
CONF_STATUS_COMPONENTS: Final = "status_components"
CONF_FAST_MS: Final = "fast_threshold"
CONF_SLOW_MS: Final = "slow_threshold"
CONF_RADAR_INTERVAL: Final = "radar_interval"
CONF_RADAR_LOCATION: Final = "radar_location"
CONF_RADAR_ASN: Final = "radar_asn"
# The status page and Radar are the same for every entry: only one entry needs
# them, otherwise a second entry creates the same sensors again.
CONF_GLOBAL_SENSORS: Final = "global_sensors"

DEFAULT_ZONE_INTERVAL: Final = 10  # minutes
# The first refresh runs in the background; after a failure it retries after
# START_RETRY seconds, doubling up to START_RETRY_MAX.
START_RETRY: Final = 30
START_RETRY_MAX: Final = 900
DEFAULT_ANALYTICS_INTERVAL: Final = 15  # minutes
DEFAULT_STATUS_INTERVAL: Final = 5  # minutes
DEFAULT_FAST_MS: Final = 500
DEFAULT_SLOW_MS: Final = 1500
DEFAULT_RADAR_INTERVAL: Final = 30  # minutes
# Status page components that matter for most users in western Europe; the
# options let the user pick any other component.
DEFAULT_STATUS_COMPONENTS: Final = [
    "Amsterdam, Netherlands - (AMS)",
    "Europe",
    "API",
    "Dashboard",
]

# Cloudflare Radar. The data is published under CC BY-NC 4.0: attribution is
# required and it may not be used commercially.
RADAR_ATTRIBUTION: Final = "Data: Cloudflare Radar (CC BY-NC 4.0)"
RADAR_RECENT: Final = "7d"  # dateRange for outages and anomalies
RADAR_MAX_ITEMS: Final = 100  # worldwide list, filtered locally
# Auto-detected provider (ASN) is looked up again after this time.
RADAR_ASN_REFRESH: Final = timedelta(hours=24)

# Website (subentry) settings.
SUBENTRY_SITE: Final = "site"
CONF_URL: Final = "url"
CONF_KEYWORD: Final = "keyword"
CONF_EXPECTED_STATUS: Final = "expected_status"
CONF_TIMEOUT: Final = "timeout"
CONF_FAILURE_THRESHOLD: Final = "failure_threshold"
CONF_CHECK_INTERVAL: Final = "check_interval"
CONF_FOLLOW_REDIRECTS: Final = "follow_redirects"
CONF_MONITOR_ZONES: Final = "monitor_zone_sites"

DEFAULT_TIMEOUT: Final = 10  # seconds
DEFAULT_FAILURE_THRESHOLD: Final = 2
DEFAULT_CHECK_INTERVAL: Final = 60  # seconds
DEFAULT_EXPECTED_STATUS: Final = "200"

# Rolling windows kept for the website statistics.
SAMPLE_WINDOW: Final = timedelta(hours=24)
BUCKET_WINDOW: Final = timedelta(days=30)
OUTAGE_WINDOW: Final = timedelta(days=90)
MAX_OUTAGES: Final = 100
STORAGE_VERSION: Final = 1

# Cloudflare API limit is 1200 requests per 5 minutes per user; the
# coordinators stay far below that (see README "Rate limits").
TOKEN_VERIFY_INTERVAL: Final = timedelta(hours=1)
ACCOUNT_PROBE_INTERVAL: Final = timedelta(hours=6)

# Firewall actions that count as "blocked" or "challenged".
BLOCK_ACTIONS: Final = frozenset({"block", "drop", "connectionclose"})
CHALLENGE_ACTIONS: Final = frozenset(
    {"challenge", "managed_challenge", "jschallenge", "js_challenge"}
)
# Actions that are not a mitigation and are left out of the query.
IGNORED_ACTIONS: Final = ["skip", "allow", "log", "bypass"]
MAX_EVENTS_PER_POLL: Final = 25

# Zone permission strings as Cloudflare returns them in zone.permissions.
PERM_ANALYTICS: Final = "#analytics:read"
PERM_ZONE_SETTINGS_READ: Final = "#zone_settings:read"
PERM_ZONE_SETTINGS_EDIT: Final = "#zone_settings:edit"
PERM_DNS_READ: Final = "#dns_records:read"
PERM_CACHE_PURGE: Final = "#cache_purge:edit"

# Readable names of the token permissions, used in repairs and diagnostics.
PERMISSION_NAMES: Final = {
    PERM_ANALYTICS: "Zone → Analytics → Read",
    PERM_ZONE_SETTINGS_READ: "Zone → Zone Settings → Read",
    PERM_DNS_READ: "Zone → DNS → Read",
    "certificates": "Zone → SSL and Certificates → Read",
    "tunnels": "Account → Cloudflare Tunnel → Read",
    "turnstile": "Account → Turnstile → Read",
    "workers": "Account → Workers Scripts → Read",
    "pages": "Account → Cloudflare Pages → Read",
}
REQUIRED_ZONE_PERMISSIONS: Final = (
    PERM_ANALYTICS,
    PERM_ZONE_SETTINGS_READ,
    PERM_DNS_READ,
)
ACCOUNT_FEATURES: Final = ("tunnels", "turnstile", "workers", "pages")

SECURITY_LEVELS: Final = [
    "off",
    "essentially_off",
    "low",
    "medium",
    "high",
    "under_attack",
]

EVENT_DNS_CHANGED: Final = f"{DOMAIN}_dns_changed"
EVENT_FIREWALL: Final = f"{DOMAIN}_firewall_event"
EVENT_OUTAGE: Final = f"{DOMAIN}_site_outage"

# User-Agent for every request. Cloudflare's trademark guidelines do not allow
# the brand name in a user agent, so it is a neutral name.
USER_AGENT_NAME: Final = "HomeAssistant-ZoneMonitor"
