"""Tests for the config, options and website flows."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.monitor_for_cloudflare.const import (
    CONF_API_TOKEN,
    CONF_MONITOR_ZONES,
    DEFAULT_STATUS_COMPONENTS,
    DOMAIN,
    SUBENTRY_SITE,
)

from .conftest import SITE_URL, TOKEN, TOKEN_ID, CloudflareMock, setup, zone

SITE_INPUT = {
    "name": "",
    "url": "https://www.example.com/",
    "keyword": "Example",
    "expected_status": "200, 301-302",
    "timeout": 10,
    "failure_threshold": 2,
    "check_interval": 60,
    "follow_redirects": True,
}


async def test_user_flow(hass: HomeAssistant, cf: CloudflareMock) -> None:
    """A valid token creates an entry with a website per active zone."""
    cf.zones = [zone(), zone(id="z2", name="pending.example", status="pending")]
    cf.register()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: f" {TOKEN} ", CONF_MONITOR_ZONES: True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "example.com, pending.example"
    assert result["data"] == {CONF_API_TOKEN: TOKEN}
    entry = result["result"]
    assert entry.unique_id == TOKEN_ID
    sites = list(entry.subentries.values())
    assert [s.unique_id for s in sites] == [SITE_URL]


async def test_user_flow_without_sites(hass: HomeAssistant, cf: CloudflareMock) -> None:
    """The website checks are optional; many zones get a short title."""
    cf.zones = [zone(id=f"z{i}", name=f"site{i}.example") for i in range(3)]
    cf.register()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN, CONF_MONITOR_ZONES: False}
    )
    assert result["title"] == "site0.example +2"
    assert not result["result"].subentries


async def test_user_flow_errors(hass: HomeAssistant, cf: CloudflareMock) -> None:
    """Invalid token, no zones and connection errors are shown."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    cf.verify = {
        "success": False,
        "errors": [{"code": 1000, "message": "Invalid API Token"}],
    }
    cf.verify_status = 401
    cf.register()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: "bad"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    # A malformed token is answered with HTTP 400 and code 6003/6111.
    cf.verify = {
        "success": False,
        "errors": [
            {
                "code": 6003,
                "message": "Invalid request headers",
                "error_chain": [
                    {"code": 6111, "message": "Invalid format for Authorization header"}
                ],
            }
        ],
    }
    cf.verify_status = 400
    cf.register()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: "not a token"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    cf.verify_status = 500
    cf.register()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: "x"}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    cf.verify = {"success": True, "result": {"id": TOKEN_ID, "status": "active"}}
    cf.verify_status = 200
    cf.zones = []
    cf.register()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["errors"] == {"base": "no_zones"}

    cf.verify = {"success": True, "result": {"id": TOKEN_ID, "status": "disabled"}}
    cf.register()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["errors"] == {"base": "invalid_auth"}


async def test_already_configured(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """The same token cannot be added twice."""
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """A new token replaces the old one."""
    await setup(hass, entry)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    cf.verify_status = 401
    cf.verify = {"success": False, "errors": []}
    cf.register()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: "wrong"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    cf.verify_status = 200
    cf.verify = {"success": True, "result": {"id": "newid", "status": "active"}}
    cf.register()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: "new-token"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_TOKEN] == "new-token"
    assert entry.unique_id == "newid"
    # The entry reloads; let its first refresh (in the background) finish.
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_reconfigure(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Reconfigure swaps the token."""
    await setup(hass, entry)
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: "other-token"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_API_TOKEN] == "other-token"
    # The entry reloads; let its first refresh (in the background) finish.
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_options(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Options are validated and stored; the component list comes live."""
    await setup(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    schema = result["data_schema"].schema
    key = next(k for k in schema if k == "status_components")
    names = schema[key].config["options"]
    assert "Frankfurt, Germany - (FRA)" in names
    values = {
        "zone_interval": 10,
        "analytics_interval": 15,
        "status_interval": 5,
        "status_components": ["Europe"],
        "fast_threshold": 800,
        "slow_threshold": 500,
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], values
    )
    assert result["errors"] == {"slow_threshold": "slow_below_fast"}
    values["slow_threshold"] = 2000
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], values
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options["fast_threshold"] == 800
    assert hass.states.get("sensor.cloudflare_status_europe") is not None


async def test_options_without_status_page(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """The options still open when the status page is down."""
    await setup(hass, entry)
    cf.status_code = 500
    cf.register()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    schema = result["data_schema"].schema
    key = next(k for k in schema if k == "status_components")
    assert schema[key].config["options"] == DEFAULT_STATUS_COMPONENTS


async def test_site_subentry(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Websites are added, validated, deduplicated and changed."""
    await setup(hass, entry)
    cf.mock.get("https://www.example.com/", text="Example")
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_SITE), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    bad = {**SITE_INPUT, "url": "ftp://x", "expected_status": "abc"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], bad
    )
    assert result["errors"] == {
        "url": "invalid_url",
        "expected_status": "invalid_status",
    }
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], SITE_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "www.example.com"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(entry.subentries) == 2

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_SITE), context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {**SITE_INPUT, "name": "Duplicate"}
    )
    assert result["reason"] == "already_configured"

    site = next(s for s in entry.subentries.values() if s.unique_id == SITE_URL)
    result = await entry.start_subentry_reconfigure_flow(hass, site.subentry_id)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {k: v for k, v in SITE_INPUT.items() if k != "name"} | {"url": "nonsense"},
    )
    assert result["errors"] == {"url": "invalid_url"}
    changed = {k: v for k, v in SITE_INPUT.items() if k != "name"}
    changed["url"] = SITE_URL
    changed["keyword"] = "Domain"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], changed
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.subentries[site.subentry_id].data["keyword"] == "Domain"
