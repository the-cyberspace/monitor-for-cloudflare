"""Config flow for Monitor for Cloudflare."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryData,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import probatio

from . import async_user_agent, global_sensors_taken
from .api import (
    CloudflareAuthError,
    CloudflareClient,
    CloudflareError,
    StatusPageError,
    async_status_summary,
)
from .const import (
    CONF_ANALYTICS_INTERVAL,
    CONF_API_TOKEN,
    CONF_CHECK_INTERVAL,
    CONF_EXPECTED_STATUS,
    CONF_FAILURE_THRESHOLD,
    CONF_FAST_MS,
    CONF_FOLLOW_REDIRECTS,
    CONF_GLOBAL_SENSORS,
    CONF_KEYWORD,
    CONF_MONITOR_ZONES,
    CONF_RADAR_ASN,
    CONF_RADAR_INTERVAL,
    CONF_RADAR_LOCATION,
    CONF_SLOW_MS,
    CONF_STATUS_COMPONENTS,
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
    DEFAULT_STATUS_COMPONENTS,
    DEFAULT_STATUS_INTERVAL,
    DEFAULT_TIMEOUT,
    DEFAULT_ZONE_INTERVAL,
    DOMAIN,
    SUBENTRY_SITE,
)
from .coordinator import parse_expected

CONF_NAME = "name"

TOKEN_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_API_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


def _number(low: float, high: float, step: float = 1, unit: str | None = None) -> Any:
    config = NumberSelectorConfig(
        min=low, max=high, step=step, mode=NumberSelectorMode.BOX
    )
    if unit:
        config["unit_of_measurement"] = unit
    return NumberSelector(config)


async def _async_validate(
    flow: ConfigFlow, token: str
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, str]]:
    """Check the token; return (token info, zones, errors)."""
    client = CloudflareClient(
        async_get_clientsession(flow.hass), token, await async_user_agent(flow.hass)
    )
    try:
        info = await client.async_verify_token()
        zones = await client.async_list_zones()
    except CloudflareAuthError:
        return None, [], {"base": "invalid_auth"}
    except CloudflareError:
        return None, [], {"base": "cannot_connect"}
    if not zones:
        return None, [], {"base": "no_zones"}
    return info, zones, {}


def _title(zones: list[dict[str, Any]]) -> str:
    names = sorted(z["name"] for z in zones)
    if len(names) <= 2:
        return ", ".join(names)
    return f"{names[0]} +{len(names) - 1}"


class MonitorConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for an API token; zones are discovered automatically."""

    VERSION = 1

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Websites can be added as subentries."""
        return {SUBENTRY_SITE: SiteSubentryFlow}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> MonitorOptionsFlow:
        """Return the options flow."""
        return MonitorOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_API_TOKEN].strip()
            info, zones, errors = await _async_validate(self, token)
            if info is not None:
                await self.async_set_unique_id(str(info["id"]))
                self._abort_if_unique_id_configured()
                subentries: list[ConfigSubentryData] = []
                if user_input.get(CONF_MONITOR_ZONES, True):
                    subentries = [
                        ConfigSubentryData(
                            subentry_type=SUBENTRY_SITE,
                            title=zone["name"],
                            unique_id=f"https://{zone['name']}/",
                            data=_site_defaults(f"https://{zone['name']}/"),
                        )
                        for zone in zones
                        if zone.get("status") == "active"
                    ]
                # The status page and Radar are only added to the first entry.
                taken = global_sensors_taken(
                    self.hass.config_entries.async_entries(
                        DOMAIN, include_ignore=False
                    ),
                    None,
                )
                return self.async_create_entry(
                    title=_title(zones),
                    data={CONF_API_TOKEN: token},
                    options={CONF_GLOBAL_SENSORS: not taken},
                    subentries=subentries,
                )
        return self.async_show_form(
            step_id="user",
            data_schema=TOKEN_SCHEMA.extend(
                {probatio.Optional(CONF_MONITOR_ZONES, default=True): BooleanSelector()}
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start re-authentication when the token stopped working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new token."""
        return await self._async_new_token("reauth_confirm", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Replace the token (for example one with more permissions)."""
        return await self._async_new_token("reconfigure", user_input)

    async def _async_new_token(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = (
            self._get_reauth_entry()
            if step_id == "reauth_confirm"
            else self._get_reconfigure_entry()
        )
        if user_input is not None:
            token = user_input[CONF_API_TOKEN].strip()
            info, _zones, errors = await _async_validate(self, token)
            if info is not None:
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=str(info["id"]),
                    data_updates={CONF_API_TOKEN: token},
                )
        return self.async_show_form(
            step_id=step_id,
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"title": entry.title},
        )


class MonitorOptionsFlow(OptionsFlow):
    """Polling intervals, status page components and speed thresholds."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_FAST_MS] >= user_input[CONF_SLOW_MS]:
                errors[CONF_SLOW_MS] = "slow_below_fast"
            else:
                location = str(user_input.get(CONF_RADAR_LOCATION) or "").strip()
                user_input[CONF_RADAR_LOCATION] = location.upper()
                user_input[CONF_RADAR_ASN] = int(user_input.get(CONF_RADAR_ASN) or 0)
                return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        components = list(DEFAULT_STATUS_COMPONENTS)
        try:
            summary = await async_status_summary(
                async_get_clientsession(self.hass), await async_user_agent(self.hass)
            )
            components = sorted(
                {str(c["name"]) for c in summary.get("components") or []}
                | set(options.get(CONF_STATUS_COMPONENTS, DEFAULT_STATUS_COMPONENTS))
            )
        except StatusPageError:
            pass
        schema = probatio.Schema(
            {
                probatio.Required(
                    CONF_ZONE_INTERVAL,
                    default=options.get(CONF_ZONE_INTERVAL, DEFAULT_ZONE_INTERVAL),
                ): _number(5, 120, unit="min"),
                probatio.Required(
                    CONF_ANALYTICS_INTERVAL,
                    default=options.get(
                        CONF_ANALYTICS_INTERVAL, DEFAULT_ANALYTICS_INTERVAL
                    ),
                ): _number(5, 120, unit="min"),
                probatio.Required(
                    CONF_GLOBAL_SENSORS,
                    default=bool(options.get(CONF_GLOBAL_SENSORS, False)),
                ): BooleanSelector(),
                probatio.Required(
                    CONF_STATUS_INTERVAL,
                    default=options.get(CONF_STATUS_INTERVAL, DEFAULT_STATUS_INTERVAL),
                ): _number(1, 60, unit="min"),
                probatio.Required(
                    CONF_STATUS_COMPONENTS,
                    default=options.get(
                        CONF_STATUS_COMPONENTS, DEFAULT_STATUS_COMPONENTS
                    ),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=components,
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                        custom_value=True,
                    )
                ),
                probatio.Required(
                    CONF_RADAR_INTERVAL,
                    default=options.get(CONF_RADAR_INTERVAL, DEFAULT_RADAR_INTERVAL),
                ): _number(15, 240, unit="min"),
                probatio.Optional(
                    CONF_RADAR_LOCATION,
                    description={
                        "suggested_value": options.get(CONF_RADAR_LOCATION, "")
                    },
                ): TextSelector(),
                probatio.Required(
                    CONF_RADAR_ASN, default=options.get(CONF_RADAR_ASN, 0)
                ): _number(0, 4294967295),
                probatio.Required(
                    CONF_FAST_MS, default=options.get(CONF_FAST_MS, DEFAULT_FAST_MS)
                ): _number(50, 10000, 50, "ms"),
                probatio.Required(
                    CONF_SLOW_MS, default=options.get(CONF_SLOW_MS, DEFAULT_SLOW_MS)
                ): _number(100, 30000, 50, "ms"),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)


def _site_defaults(url: str) -> dict[str, Any]:
    return {
        CONF_URL: url,
        CONF_KEYWORD: "",
        CONF_EXPECTED_STATUS: DEFAULT_EXPECTED_STATUS,
        CONF_TIMEOUT: DEFAULT_TIMEOUT,
        CONF_FAILURE_THRESHOLD: DEFAULT_FAILURE_THRESHOLD,
        CONF_CHECK_INTERVAL: DEFAULT_CHECK_INTERVAL,
        CONF_FOLLOW_REDIRECTS: True,
    }


def _site_schema(values: Mapping[str, Any], with_name: bool) -> probatio.Schema:
    fields: dict[Any, Any] = {}
    if with_name:
        fields[probatio.Optional(CONF_NAME, default=values.get(CONF_NAME, ""))] = (
            TextSelector()
        )
    fields.update(
        {
            probatio.Required(CONF_URL, default=values.get(CONF_URL, "https://")): (
                TextSelector(TextSelectorConfig(type=TextSelectorType.URL))
            ),
            probatio.Optional(
                CONF_KEYWORD, default=values.get(CONF_KEYWORD, "")
            ): TextSelector(),
            probatio.Required(
                CONF_EXPECTED_STATUS,
                default=values.get(CONF_EXPECTED_STATUS, DEFAULT_EXPECTED_STATUS),
            ): TextSelector(),
            probatio.Required(
                CONF_TIMEOUT, default=values.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)
            ): _number(1, 60, unit="s"),
            probatio.Required(
                CONF_FAILURE_THRESHOLD,
                default=values.get(CONF_FAILURE_THRESHOLD, DEFAULT_FAILURE_THRESHOLD),
            ): _number(1, 20),
            probatio.Required(
                CONF_CHECK_INTERVAL,
                default=values.get(CONF_CHECK_INTERVAL, DEFAULT_CHECK_INTERVAL),
            ): _number(30, 3600, unit="s"),
            probatio.Required(
                CONF_FOLLOW_REDIRECTS,
                default=values.get(CONF_FOLLOW_REDIRECTS, True),
            ): BooleanSelector(),
        }
    )
    return probatio.Schema(fields)


def _check_site(user_input: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    errors: dict[str, str] = {}
    url = str(user_input[CONF_URL]).strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        errors[CONF_URL] = "invalid_url"
    try:
        parse_expected(user_input[CONF_EXPECTED_STATUS])
    except ValueError:
        errors[CONF_EXPECTED_STATUS] = "invalid_status"
    data = {
        CONF_URL: url,
        CONF_KEYWORD: str(user_input.get(CONF_KEYWORD) or "").strip(),
        CONF_EXPECTED_STATUS: str(user_input[CONF_EXPECTED_STATUS]).strip(),
        CONF_TIMEOUT: int(user_input[CONF_TIMEOUT]),
        CONF_FAILURE_THRESHOLD: int(user_input[CONF_FAILURE_THRESHOLD]),
        CONF_CHECK_INTERVAL: int(user_input[CONF_CHECK_INTERVAL]),
        CONF_FOLLOW_REDIRECTS: bool(user_input[CONF_FOLLOW_REDIRECTS]),
    }
    return data, errors


class SiteSubentryFlow(ConfigSubentryFlow):
    """Add or change a monitored website."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a website."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = _check_site(user_input)
            entry = self._get_entry()
            if any(s.unique_id == data[CONF_URL] for s in entry.subentries.values()):
                return self.async_abort(reason="already_configured")
            if not errors:
                title = str(user_input.get(CONF_NAME) or "").strip() or (
                    urlparse(data[CONF_URL]).hostname or data[CONF_URL]
                )
                return self.async_create_entry(
                    title=title, data=data, unique_id=data[CONF_URL]
                )
        return self.async_show_form(
            step_id="user",
            data_schema=_site_schema(user_input or {}, with_name=True),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a website."""
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = _check_site(user_input)
            if not errors:
                return self.async_update_and_abort(
                    self._get_entry(),
                    subentry,
                    data=data,
                    unique_id=data[CONF_URL],
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_site_schema(user_input or subentry.data, with_name=False),
            errors=errors,
        )
