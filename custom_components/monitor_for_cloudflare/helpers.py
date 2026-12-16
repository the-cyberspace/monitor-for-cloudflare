"""Shared helpers for the entities that change something at Cloudflare."""

from __future__ import annotations

from collections.abc import Awaitable

from homeassistant.exceptions import HomeAssistantError

from .api import CloudflareError, CloudflarePermissionError
from .const import DOMAIN


async def async_call_api[T](call: Awaitable[T]) -> T:
    """Await an API call; turn errors into a translated HomeAssistantError."""
    try:
        return await call
    except CloudflarePermissionError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="permission_denied",
            translation_placeholders={"error": str(err)},
        ) from err
    except CloudflareError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="api_error",
            translation_placeholders={"error": str(err)},
        ) from err
