"""Cloudflare Radar: outages and traffic trends."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.monitor_for_cloudflare.const import (
    CONF_RADAR_ASN,
    RADAR_ATTRIBUTION,
)
from custom_components.monitor_for_cloudflare.coordinator import (
    in_location,
    parse_outages,
    parse_trend,
)

from .conftest import (
    RADAR_ASN,
    CloudflareMock,
    radar_outage,
    radar_series,
    setup,
)

COUNTRY = "sensor.cloudflare_radar_internet_outages_nationwide"
PROVIDER = "sensor.cloudflare_radar_internet_outages_at_provider"
HTTP = "sensor.cloudflare_radar_http_traffic_vs_last_week"
NETFLOWS = "sensor.cloudflare_radar_provider_traffic_vs_last_week"


async def test_radar_sensors(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Outages of a network count for its country; trends compare a week."""
    hass.config.country = "NL"
    await setup(hass, entry)
    country = hass.states.get(COUNTRY)
    assert country.state == "1"
    assert country.attributes["location"] == "NL"
    assert country.attributes["outages_7d"] == 1
    assert country.attributes["latest_outage"]["cause"] == "POWER_OUTAGE"
    assert country.attributes["attribution"] == RADAR_ATTRIBUTION
    provider = hass.states.get(PROVIDER)
    assert provider.state == "1"
    assert provider.attributes["asn"] == RADAR_ASN
    assert provider.attributes["asn_name"] == "Example ISP"
    assert float(hass.states.get(HTTP).state) == -10.0
    assert float(hass.states.get(NETFLOWS).state) == 10.0


async def test_radar_without_country_and_asn_option(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """No country: country sensors unavailable; ASN from the options."""
    hass.config.country = None
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={CONF_RADAR_ASN: RADAR_ASN})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(COUNTRY).state == "unavailable"
    provider = hass.states.get(PROVIDER)
    assert provider.attributes["asn_name"] == "Example ISP (options)"


async def test_radar_forbidden_does_not_block(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """A token without Radar permission still sets up the rest."""
    cf.radar_status = 403
    cf.register()
    hass.config.country = "NL"
    await setup(hass, entry)
    assert hass.states.get(COUNTRY).state == "unavailable"
    assert hass.states.get("sensor.example_com_zone_status").state == "active"


def test_in_location() -> None:
    """Country codes come from locations and from network details."""
    assert in_location(radar_outage("NL"), "nl")
    assert not in_location(radar_outage("BE"), "NL")
    assert in_location({"locations": ["NL"]}, "NL")
    assert in_location({"asnDetails": {"location": {"code": "NL"}}}, "NL")
    assert not in_location({"locationDetails": None}, "NL")


def test_parse_outages() -> None:
    """Active outages, false positives and the latest outage."""
    now = datetime.now(UTC)
    old = radar_outage(active=False)
    old["startDate"] = (now - timedelta(days=3)).isoformat()
    result = parse_outages(
        [old, radar_outage()],
        [{"status": "FP", "endDate": None}, {"status": "VERIFIED", "endDate": None}],
        now,
    )
    assert result.active == 1
    assert result.recent == 2
    assert result.latest["end"] is None
    assert result.anomalies_active == 1
    assert result.anomalies_recent == 1


def test_parse_trend_skips_incomplete_hour() -> None:
    """The hour after lastUpdated is not used; a missing week gives None."""
    serie = radar_series()
    meta_time = datetime.fromisoformat(serie["meta"]["lastUpdated"])
    serie["serie_0"]["timestamps"].append(meta_time.isoformat())
    serie["serie_0"]["values"].append("0.1")
    assert parse_trend(serie).change == -10.0
    assert parse_trend({"serie_0": {"timestamps": [], "values": []}}) is None
