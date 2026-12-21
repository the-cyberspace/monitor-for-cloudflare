# Changelog

## 0.2.5 (2026-12-21)

- Faster start of Home Assistant: during setup only the token is checked (one request). The first full refresh of
  zones, analytics, status page, Radar and websites runs in the background, and the entities are added when it is
  done. A revoked token still starts reauthentication and an unreachable API still makes the setup retry; a failure
  in the background refresh is retried after 30 seconds, doubling up to 15 minutes.
- Diagnostics work before the first refresh has finished.

## 0.2.4 (2026-12-18)

- README in the same layout as the other projects: a second badge row, one example dashboard at the top and
  "See it in action" with the setup, Add website and options dialogs and the integration page (light and dark,
  default Home Assistant theme, clean test instance). The images are made with `scripts/screenshots.py`
  (see `docs/screenshots/README.md`). No code changes.

## 0.2.3 (2026-12-18)

- README: screenshots of the entities on a Home Assistant dashboard (light and dark). No code changes.

## 0.2.2 (2026-12-17)

- With more than one entry the status page and Radar sensors were created again by every entry (entity ids with
  `_2`). New option *Cloudflare status page and Radar*: only one entry has them. Existing entries keep them in the
  oldest entry only; the status page and Radar devices of the other entries are removed. A new entry gets them only
  when no other entry has them.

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
