"""Tests for the switch, select and button that change Cloudflare settings."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from .conftest import ZONE_URL, CloudflareMock, setup


def calls(aioclient_mock: AiohttpClientMocker, method: str, suffix: str) -> list:
    """Return the mocked calls to one endpoint."""
    return [
        c
        for c in aioclient_mock.mock_calls
        if c[0].lower() == method and str(c[1]).endswith(suffix)
    ]


async def test_development_mode(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """The switch patches the setting."""
    await setup(hass, entry)
    entity = "switch.example_com_development_mode"
    assert hass.states.get(entity).attributes["time_remaining_s"] == 0
    for service, value in (("turn_on", "on"), ("turn_off", "off")):
        await hass.services.async_call(
            "switch", service, {"entity_id": entity}, blocking=True
        )
        assert calls(aioclient_mock, "patch", "development_mode")[-1][2] == {
            "value": value
        }


async def test_security_level(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """The select patches the security level."""
    await setup(hass, entry)
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.example_com_security_level", "option": "under_attack"},
        blocking=True,
    )
    assert calls(aioclient_mock, "patch", "security_level")[-1][2] == {
        "value": "under_attack"
    }


async def test_purge_cache(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """The button purges everything."""
    await setup(hass, entry)
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.example_com_purge_cache"},
        blocking=True,
    )
    assert calls(aioclient_mock, "post", "purge_cache")[-1][2] == {
        "purge_everything": True
    }


async def test_errors_are_translated(
    hass: HomeAssistant,
    cf: CloudflareMock,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """A 403 or a server error becomes a HomeAssistantError."""
    await setup(hass, entry)
    aioclient_mock.clear_requests()
    aioclient_mock.post(
        f"{ZONE_URL}/purge_cache",
        status=403,
        json={"success": False, "errors": [{"code": 9109, "message": "no"}]},
    )
    aioclient_mock.patch(f"{ZONE_URL}/settings/security_level", status=502)
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "button",
            "press",
            {"entity_id": "button.example_com_purge_cache"},
            blocking=True,
        )
    assert err.value.translation_key == "permission_denied"
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": "select.example_com_security_level", "option": "high"},
            blocking=True,
        )
    assert err.value.translation_key == "api_error"
