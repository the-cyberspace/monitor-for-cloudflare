# Changelog

## 0.2.1 (2026-12-17)

- A malformed API token (HTTP 400, code 6003/6111) is now reported as an invalid token instead of a
  connection error in the setup, reauthentication and reconfigure steps.

## 0.2.0 (2026-12-16)

- Cloudflare Radar: internet outages nationwide and at the own provider (ASN from the options or found from the
  public IP), traffic anomalies, HTTP traffic of the country and traffic of the provider compared with a week
  earlier. New options: Radar interval (default 30 min), country and provider ASN. Needs Account → Radar → Read.

## 0.1.0 (2026-12-16)

- First version: zones, DNS, DNSSEC, settings, certificate, token, GraphQL traffic and firewall analytics,
  status page, website uptime checks with statistics and outage events, development mode switch, security
  level select, purge cache button, diagnostics, repairs, English and Dutch translations.
