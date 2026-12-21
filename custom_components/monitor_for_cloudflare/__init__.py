"""Monitor for Cloudflare®: watch your own zones, traffic and websites."""

from __future__ import annotations

import asyncio
from datetime import datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
)
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from .api import CloudflareAuthError, CloudflareClient, CloudflareError
from .const import (
    CONF_API_TOKEN,
    CONF_GLOBAL_SENSORS,
    DOMAIN,
    START_RETRY,
    START_RETRY_MAX,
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


def global_sensors_taken(entries: list[ConfigEntry], entry_id: str | None) -> bool:
    """Return True when another entry already has the status page and Radar.

    An entry that has no value yet (set up before 0.2.2) counts when it is the
    oldest entry, because that is the entry that gets them on its next setup.
    """
    return any(
        e.options.get(CONF_GLOBAL_SENSORS, index == 0)
        for index, e in enumerate(entries)
        if e.entry_id != entry_id
    )


@callback
def _async_global_sensors(hass: HomeAssistant, entry: MonitorConfigEntry) -> bool:
    """Return whether this entry has the status page and Radar sensors.

    Entries from before 0.2.2 have no value yet: only the oldest entry gets
    them, and only when no other entry has them already.
    """
    if CONF_GLOBAL_SENSORS not in entry.options:
        entries = hass.config_entries.async_entries(DOMAIN, include_ignore=False)
        others = any(
            e.options.get(CONF_GLOBAL_SENSORS)
            for e in entries
            if e.entry_id != entry.entry_id
        )
        value = bool(entries) and entries[0].entry_id == entry.entry_id and not others
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_GLOBAL_SENSORS: value}
        )
    return bool(entry.options[CONF_GLOBAL_SENSORS])


@callback
def _async_remove_global_devices(
    hass: HomeAssistant, entry: MonitorConfigEntry
) -> None:
    """Drop the status page and Radar devices (and their entities) of this entry."""
    registry = dr.async_get(hass)
    for suffix in ("platform", "radar"):
        device = registry.async_get_device_by_identifier(
            (DOMAIN, f"{entry.entry_id}_{suffix}"), entry.entry_id
        )
        if device is not None:
            registry.async_remove_device(device.id)


async def async_setup_entry(hass: HomeAssistant, entry: MonitorConfigEntry) -> bool:
    """Set up Monitor for Cloudflare from a config entry.

    Only the token is checked here, so a revoked token or an unreachable API
    still ends in reauth or a retry. The first full refresh runs in the
    background and does not hold up the start of Home Assistant; the entities
    are added once it has data.
    """
    session = async_get_clientsession(hass)
    user_agent = await async_user_agent(hass)
    client = CloudflareClient(session, entry.data[CONF_API_TOKEN], user_agent)
    try:
        token = await client.async_verify_token()
    except CloudflareAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except CloudflareError as err:
        raise ConfigEntryNotReady(f"Cloudflare API: {err}") from err
    account = AccountCoordinator(hass, entry, client)
    account.async_set_token(token)
    analytics = AnalyticsCoordinator(hass, entry, client, account)
    status: StatusCoordinator | None = None
    radar: RadarCoordinator | None = None
    if _async_global_sensors(hass, entry):
        # The status page and Radar are optional: a failure never blocks.
        status = StatusCoordinator(hass, entry, session, user_agent)
        radar = RadarCoordinator(hass, entry, client, session, user_agent)
    else:
        _async_remove_global_devices(hass, entry)
    runtime = MonitorRuntime(client, account, analytics, status, radar)
    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_SITE:
            continue
        site = SiteCoordinator(hass, entry, subentry, session, user_agent)
        await site.async_load_history()
        runtime.sites[subentry.subentry_id] = site
    entry.runtime_data = runtime
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    runtime.start = entry.async_create_background_task(
        hass,
        _async_start(hass, entry),
        f"{DOMAIN} first refresh {entry.title}",
        # Not eager: the platforms may only be forwarded once the entry is loaded.
        eager_start=False,
    )
    return True


async def _async_start(
    hass: HomeAssistant, entry: MonitorConfigEntry, delay: float = START_RETRY
) -> None:
    """Fetch the first data, then add the entities.

    The account and the analytics must succeed, because the entities depend
    on them. After a failure this tries again later with a growing delay. A
    revoked token stops here: the coordinator has started reauth, which
    reloads the entry.
    """
    runtime = entry.runtime_data
    for coordinator in (runtime.account, runtime.analytics):
        await coordinator.async_refresh()
        if not coordinator.last_update_success:
            if not isinstance(coordinator.last_exception, ConfigEntryAuthFailed):
                _async_retry_start(hass, entry, delay)
            return
    await asyncio.gather(
        *(
            coordinator.async_refresh()
            for coordinator in (
                runtime.status,
                runtime.radar,
                *runtime.sites.values(),
            )
            if coordinator is not None
        )
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    runtime.platforms_loaded = True


@callback
def _async_retry_start(
    hass: HomeAssistant, entry: MonitorConfigEntry, delay: float
) -> None:
    """Try the first refresh again after a delay."""

    @callback
    def _retry(_now: datetime) -> None:
        entry.runtime_data.start = entry.async_create_background_task(
            hass,
            _async_start(hass, entry, min(delay * 2, START_RETRY_MAX)),
            f"{DOMAIN} first refresh {entry.title}",
            eager_start=False,
        )

    entry.async_on_unload(async_call_later(hass, delay, _retry))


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
    runtime = entry.runtime_data
    if runtime.start is not None and not runtime.start.done():
        # Still starting: stop that first, the platforms are not set up yet.
        runtime.start.cancel()
        await asyncio.wait([runtime.start])
    unloaded = True
    if runtime.platforms_loaded:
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
