"""Small async clients for the Cloudflare API, the status page and site checks."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
import re
import ssl
import time
from typing import Any

import aiohttp

API_URL = "https://api.cloudflare.com/client/v4"
GRAPHQL_URL = f"{API_URL}/graphql"
STATUS_URL = "https://www.cloudflarestatus.com/api/v2/summary.json"
# Cloudflare's own trace endpoint: returns the public IP of this network, used
# once a day to find the provider (ASN) for Radar. The IP is never stored.
TRACE_URL = "https://www.cloudflare.com/cdn-cgi/trace"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
# Cloudflare error codes that mean "this token may not do that".
PERMISSION_CODES = {9109, 10000, 10001, 7003}
# HTTP 400 codes for a malformed token ("Invalid request headers",
# "Invalid format for Authorization header"): a mistyped token, not an outage.
AUTH_FORMAT_CODES = {6003, 6111}


class CloudflareError(Exception):
    """Base error."""


class CloudflareConnectionError(CloudflareError):
    """The API could not be reached or answered with a server error."""


class CloudflareRateLimitError(CloudflareConnectionError):
    """HTTP 429: too many requests."""

    def __init__(self, retry_after: float | None) -> None:
        """Store the Retry-After value."""
        super().__init__("rate limited")
        self.retry_after = retry_after


class CloudflareAuthError(CloudflareError):
    """The token is invalid, expired or revoked."""


class CloudflarePermissionError(CloudflareError):
    """The token is valid but lacks the permission for this endpoint."""


class StatusPageError(Exception):
    """The status page could not be read."""


class CloudflareClient:
    """Thin wrapper around the Cloudflare v4 REST and GraphQL API."""

    def __init__(
        self, session: aiohttp.ClientSession, token: str, user_agent: str
    ) -> None:
        """Initialise the client."""
        self._session = session
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": user_agent,
        }
        self.request_count = 0

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        url: str | None = None,
    ) -> dict[str, Any]:
        self.request_count += 1
        try:
            async with self._session.request(
                method,
                url or f"{API_URL}{path}",
                headers=self._headers,
                params=params,
                json=json,
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                if resp.status == 429:
                    retry = resp.headers.get("Retry-After")
                    raise CloudflareRateLimitError(
                        float(retry) if retry and retry.isdigit() else None
                    )
                if resp.status >= 500:
                    raise CloudflareConnectionError(f"HTTP {resp.status}")
                try:
                    body: dict[str, Any] = await resp.json(content_type=None)
                except ValueError as err:
                    raise CloudflareConnectionError("invalid JSON") from err
                status = resp.status
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CloudflareConnectionError(str(err) or type(err).__name__) from err
        codes = {e.get("code") for e in body.get("errors") or []}
        if status == 401 or (status == 400 and codes & AUTH_FORMAT_CODES):
            raise CloudflareAuthError(_first_error(body))
        if status in (403, 404) or not body.get("success", True):
            if status == 403 or codes & PERMISSION_CODES:
                raise CloudflarePermissionError(_first_error(body))
            raise CloudflareError(_first_error(body))
        return body

    async def _paged(self, path: str, per_page: int) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page = 1
        while True:
            body = await self._request(
                "GET", path, params={"page": page, "per_page": per_page}
            )
            items.extend(body.get("result") or [])
            info = body.get("result_info") or {}
            if page >= int(info.get("total_pages") or 1):
                return items
            page += 1

    async def async_verify_token(self) -> dict[str, Any]:
        """Return the token id, status and expiry (works for every token)."""
        body = await self._request("GET", "/user/tokens/verify")
        result: dict[str, Any] = body.get("result") or {}
        if result.get("status") != "active":
            raise CloudflareAuthError(f"token status {result.get('status')}")
        return result

    async def async_list_zones(self) -> list[dict[str, Any]]:
        """Return every zone the token can read."""
        return await self._paged("/zones", 50)

    async def async_zone_settings(self, zone_id: str) -> dict[str, dict[str, Any]]:
        """Return all zone settings keyed by setting id."""
        body = await self._request("GET", f"/zones/{zone_id}/settings")
        return {s["id"]: s for s in body.get("result") or [] if "id" in s}

    async def async_dnssec(self, zone_id: str) -> dict[str, Any]:
        """Return the DNSSEC state of a zone."""
        body = await self._request("GET", f"/zones/{zone_id}/dnssec")
        return dict(body.get("result") or {})

    async def async_dns_records(self, zone_id: str) -> list[dict[str, Any]]:
        """Return all DNS records of a zone."""
        return await self._paged(f"/zones/{zone_id}/dns_records", 1000)

    async def async_certificate_packs(self, zone_id: str) -> list[dict[str, Any]]:
        """Return the edge certificate packs (needs SSL and Certificates read)."""
        body = await self._request(
            "GET", f"/zones/{zone_id}/ssl/certificate_packs", params={"status": "all"}
        )
        return list(body.get("result") or [])

    async def async_set_setting(self, zone_id: str, setting: str, value: Any) -> None:
        """Change one zone setting (needs Zone Settings edit)."""
        await self._request(
            "PATCH", f"/zones/{zone_id}/settings/{setting}", json={"value": value}
        )

    async def async_purge_everything(self, zone_id: str) -> None:
        """Purge the whole cache of a zone (needs Cache Purge)."""
        await self._request(
            "POST", f"/zones/{zone_id}/purge_cache", json={"purge_everything": True}
        )

    async def async_account_list(self, account_id: str, feature: str) -> list[Any]:
        """Return the items of an account-level feature."""
        path = {
            "tunnels": f"/accounts/{account_id}/cfd_tunnel?is_deleted=false",
            "turnstile": f"/accounts/{account_id}/challenges/widgets",
            "workers": f"/accounts/{account_id}/workers/scripts",
            "pages": f"/accounts/{account_id}/pages/projects",
        }[feature]
        body = await self._request("GET", path)
        return list(body.get("result") or [])

    async def async_graphql(
        self, query: str, variables: dict[str, Any]
    ) -> dict[str, Any]:
        """Run a GraphQL Analytics query."""
        body = await self._request(
            "POST",
            "",
            url=GRAPHQL_URL,
            json={"query": query, "variables": variables},
        )
        if errors := body.get("errors"):
            message = "; ".join(str(e.get("message")) for e in errors)
            if "access" in message or "authz" in message or "not authorized" in message:
                raise CloudflarePermissionError(message)
            raise CloudflareError(message)
        return dict(body.get("data") or {})

    async def async_radar(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        """Read one Cloudflare Radar endpoint (needs Account → Radar → Read)."""
        body = await self._request(
            "GET", f"/radar{path}", params={**params, "format": "json"}
        )
        return dict(body.get("result") or {})


def _first_error(body: dict[str, Any]) -> str:
    errors = body.get("errors") or []
    if errors:
        first = errors[0]
        return f"{first.get('code')}: {first.get('message')}"
    return "unknown error"


async def async_status_summary(
    session: aiohttp.ClientSession, user_agent: str
) -> dict[str, Any]:
    """Read the public Cloudflare status page (Atlassian Statuspage v2)."""
    try:
        async with session.get(
            STATUS_URL, headers={"User-Agent": user_agent}, timeout=REQUEST_TIMEOUT
        ) as resp:
            resp.raise_for_status()
            data: dict[str, Any] = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise StatusPageError(str(err) or type(err).__name__) from err
    return data


async def async_public_ip(session: aiohttp.ClientSession, user_agent: str) -> str:
    """Return the public IP address of this network via Cloudflare's trace."""
    try:
        async with session.get(
            TRACE_URL, headers={"User-Agent": user_agent}, timeout=REQUEST_TIMEOUT
        ) as resp:
            resp.raise_for_status()
            text = await resp.text()
    except (aiohttp.ClientError, TimeoutError) as err:
        raise CloudflareConnectionError(str(err) or type(err).__name__) from err
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key == "ip" and value:
            return value.strip()
    raise CloudflareError("no ip in trace")


@dataclass(slots=True)
class CheckResult:
    """One website check."""

    checked_at: datetime
    ok: bool
    response_ms: float | None
    status_code: int | None
    error: str | None
    cache_status: str | None = None
    colo: str | None = None
    server: str | None = None
    keyword_found: bool | None = None


COLO_RE = re.compile(r"-([A-Z]{3})$")


async def async_check_site(
    session: aiohttp.ClientSession,
    url: str,
    *,
    timeout: float,
    expected: set[int],
    keyword: str | None,
    follow_redirects: bool,
    user_agent: str,
) -> CheckResult:
    """Fetch a URL once and judge it.

    The response time is measured until the full body is read, as a visitor
    would experience it (without rendering).
    """
    now = datetime.now(UTC)
    start = time.monotonic()
    try:
        async with session.get(
            url,
            headers={"User-Agent": user_agent, "Cache-Control": "no-cache"},
            allow_redirects=follow_redirects,
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            text = await resp.text(errors="replace") if keyword else await resp.read()
            elapsed = (time.monotonic() - start) * 1000
            ray = resp.headers.get("cf-ray", "")
            colo = match.group(1) if (match := COLO_RE.search(ray)) else None
            found = None
            if keyword:
                found = keyword.casefold() in str(text).casefold()
            ok = resp.status in expected and found is not False
            error = None
            if resp.status not in expected:
                error = f"status {resp.status}"
            elif found is False:
                error = "keyword missing"
            return CheckResult(
                checked_at=now,
                ok=ok,
                response_ms=round(elapsed, 1),
                status_code=resp.status,
                error=error,
                cache_status=resp.headers.get("cf-cache-status"),
                colo=colo,
                server=resp.headers.get("server"),
                keyword_found=found,
            )
    except TimeoutError:
        return CheckResult(now, False, None, None, "timeout")
    except aiohttp.ClientError as err:
        return CheckResult(now, False, None, None, type(err).__name__)


@dataclass(slots=True)
class CertificateInfo:
    """Facts about the edge certificate a visitor sees."""

    expires: datetime
    issuer: str | None
    hosts: list[str]
    source: str


def _name(parts: Any) -> str | None:
    for rdn in parts or ():
        for key, value in rdn:
            if key in ("organizationName", "commonName"):
                return str(value)
    return None


async def async_tls_certificate(
    host: str, context: ssl.SSLContext, timeout: float = 10
) -> CertificateInfo:
    """Open a TLS connection to host:443 and read the served certificate."""
    async with asyncio.timeout(timeout):
        _reader, writer = await asyncio.open_connection(
            host, 443, ssl=context, server_hostname=host
        )
    try:
        cert: dict[str, Any] = writer.get_extra_info("peercert") or {}
    finally:
        writer.close()
    not_after = cert.get("notAfter")
    if not not_after:
        raise ssl.SSLError("no certificate")
    return CertificateInfo(
        expires=datetime.fromtimestamp(ssl.cert_time_to_seconds(not_after), UTC),
        issuer=_name(cert.get("issuer")),
        hosts=[v for k, v in cert.get("subjectAltName", ()) if k == "DNS"],
        source="tls",
    )


def certificate_from_packs(packs: list[dict[str, Any]]) -> CertificateInfo | None:
    """Pick the active edge certificate that expires first."""
    best: CertificateInfo | None = None
    for pack in packs:
        if pack.get("status") != "active":
            continue
        for cert in pack.get("certificates") or []:
            expires = _parse_time(cert.get("expires_on"))
            if expires is None:
                continue
            if best is None or expires < best.expires:
                best = CertificateInfo(
                    expires=expires,
                    issuer=cert.get("issuer") or pack.get("certificate_authority"),
                    hosts=list(cert.get("hosts") or pack.get("hosts") or []),
                    source="api",
                )
    return best


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


parse_time = _parse_time
