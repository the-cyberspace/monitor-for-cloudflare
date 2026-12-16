"""Monitor for Cloudflare®: watch your own zones, traffic and websites."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from .api import CloudflareClient
from .const import (
    CONF_API_TOKEN,
    DOMAIN,
    STORAGE_VERSION,
    SUBENTRY_SITE,
    USER_AGENT_NAME,
)
from .coordinator import (
    AccountCoordinator,
    AnalyticsCoordinator,
    MonitorConfigEntry,
    MonitorRuntime,
    RadarCoordinator,
    SiteCoordinator,
    StatusCoordinator,
)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.EVENT,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_user_agent(hass: HomeAssistant) -> str:
    """Return a neutral User-Agent (no brand name, no personal data)."""
    integration = await async_get_integration(hass, DOMAIN)
    return f"{USER_AGENT_NAME}/{integration.version} HomeAssistant"


async def async_setup_entry(hass: HomeAssistant, entry: MonitorConfigEntry) -> bool:
    """Set up Monitor for Cloudflare from a config entry."""
    session = async_get_clientsession(hass)
    user_agent = await async_user_agent(hass)
    client = CloudflareClient(session, entry.data[CONF_API_TOKEN], user_agent)
    account = AccountCoordinator(hass, entry, client)
    await account.async_config_entry_first_refresh()
    analytics = AnalyticsCoordinator(hass, entry, client, account)
    status = StatusCoordinator(hass, entry, session, user_agent)
    await analytics.async_config_entry_first_refresh()
    # The status page is not essential: a failure must not block the setup.
    await status.async_refresh()
    # Radar is optional too (it needs Account → Radar → Read on the token).
    radar = RadarCoordinator(hass, entry, client, session, user_agent)
    await radar.async_refresh()
    runtime = MonitorRuntime(client, account, analytics, status, radar)
    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_SITE:
            continue
        site = SiteCoordinator(hass, entry, subentry, session, user_agent)
        await site.async_config_entry_first_refresh()
        runtime.sites[subentry.subentry_id] = site
    entry.runtime_data = runtime
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(
    hass: HomeAssistant, entry: MonitorConfigEntry
) -> None:
    """Reload after options or websites changed; drop history of removed sites."""
    runtime = entry.runtime_data
    for subentry_id, site in runtime.sites.items():
        if subentry_id not in entry.subentries:
            await site.async_remove_store()
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: MonitorConfigEntry) -> bool:
    """Unload a config entry and save the website history."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        for site in entry.runtime_data.sites.values():
            if site.subentry.subentry_id in entry.subentries:
                await site.async_save()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: MonitorConfigEntry) -> None:
    """Remove stored website history and repair issues of this entry."""
    for subentry_id in entry.subentries:
        await Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.{subentry_id}"
        ).async_remove()
    for issue in ("missing_permissions", "token_expiring"):
        ir.async_delete_issue(hass, DOMAIN, f"{issue}_{entry.entry_id}")
