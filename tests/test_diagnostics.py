"""Tests for diagnostics."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.monitor_for_cloudflare.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import ACCOUNT_ID, TOKEN, TOKEN_ID, CloudflareMock, setup


async def test_diagnostics(
    hass: HomeAssistant, cf: CloudflareMock, entry: MockConfigEntry
) -> None:
    """Token, ids and record contents are redacted."""
    await setup(hass, entry)
    data = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(data, default=str)
    for secret in (TOKEN, TOKEN_ID, ACCOUNT_ID, "192.0.2.1", "/.env"):
        assert secret not in text
    assert data["entry"]["data"]["api_token"] == "**REDACTED**"
    zone = data["zones"]["zone_0"]
    assert zone["dns_record_count"] == 5
    assert zone["certificate_source"] == "tls"
    assert zone["firewall_counts"]["blocked"] == 2
    assert "tunnels" not in data["account_features_allowed"]
    assert data["sites"][0]["online"] is True
