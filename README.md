# Monitor for Cloudflare®

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/monitor_for_cloudflare/brand/dark_icon.png">
  <img src="custom_components/monitor_for_cloudflare/brand/icon.png" alt="Monitor for Cloudflare icon: a globe above a pulse line" width="96">
</picture>

[![Marketplace: custom repository](https://img.shields.io/badge/Marketplace-custom%20repository-41BDF5)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=the-cyberspace&repository=monitor-for-cloudflare&category=integration)
[![Latest release](https://img.shields.io/github/v/release/the-cyberspace/monitor-for-cloudflare?label=release)](https://github.com/the-cyberspace/monitor-for-cloudflare/releases/latest)
[![Minimum Home Assistant version (from hacs.json)](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fthe-cyberspace%2Fmonitor-for-cloudflare%2Fmain%2Fhacs.json&query=%24.homeassistant&label=Home%20Assistant&prefix=%E2%89%A5%20&color=41BDF5&logo=homeassistant&logoColor=white)](https://github.com/the-cyberspace/monitor-for-cloudflare/blob/main/hacs.json)
[![Validate workflow status](https://img.shields.io/github/actions/workflow/status/the-cyberspace/monitor-for-cloudflare/validate.yml?branch=main&label=validate)](https://github.com/the-cyberspace/monitor-for-cloudflare/actions/workflows/validate.yml)
[![Licence](https://img.shields.io/github/license/the-cyberspace/monitor-for-cloudflare?label=licence)](https://github.com/the-cyberspace/monitor-for-cloudflare/blob/main/LICENSE)

A Home Assistant integration that **monitors your own Cloudflare zones**: zone and DNS configuration, traffic and
firewall analytics, the edge certificate, the API token, the public Cloudflare status page and, optionally, an
uptime check of your websites from your own network.

The built-in Cloudflare integration of Home Assistant only updates DNS records. This integration adds the
monitoring side and works with a **zone-scoped API token on the Free plan**. Features that need more permissions
are switched on automatically when the token allows them; missing permissions are reported, never fatal.

This project is not affiliated with, endorsed by or sponsored by Cloudflare, Inc.

## Screenshots

The integration only provides entities; these dashboards use the built-in entities, tile, history and
statistics cards of Home Assistant, with live data of one zone and one monitored website (the real domain names are replaced
with example.com).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/zone-traffic-firewall-dark.png">
  <img alt="Three entities cards in Home Assistant for one zone: zone status, plan, SSL mode, minimum TLS version, Always use HTTPS, DNSSEC, DNS records, edge certificate expiry, zone problem, the security level select, the development mode switch and the purge cache button; traffic of the last 24 hours (requests, cached share, bandwidth, page views, unique visitors, 4xx and 5xx share, encrypted share); and the firewall (blocked, challenged, threats, last firewall event, firewall and DNS change event entities) with a bar chart of requests per hour" src="docs/images/zone-traffic-firewall-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/website-and-status-dark.png">
  <img alt="A monitored website in Home Assistant: tile cards for online, response time, speed rating, uptime over 24 hours, 7 days and 30 days, average and p95 response time and status code, a 24-hour response time graph; next to it the Cloudflare status page sensors (platform status, incident, maintenance, Amsterdam data center, Europe, API, Dashboard) and two Cloudflare Radar sensors" src="docs/images/website-and-status-light.png">
</picture>

## Installation

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=the-cyberspace&repository=monitor-for-cloudflare&category=integration)
[![Open your Home Assistant instance and start setting up this integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=monitor_for_cloudflare)

### Home Assistant Marketplace

1. Open **Settings → Marketplace** and select **Add from link** (top right), paste
   `https://github.com/the-cyberspace/monitor-for-cloudflare` and select **Add**. The type is detected automatically. Adding from a
   link asks you to connect a GitHub account to the Marketplace first (you enter a one-time code on GitHub).
   The first time you open the Marketplace, it asks you to confirm that you understand the risks of community content.
2. Install **Monitor for Cloudflare** and restart Home Assistant.

### Manual

1. Copy `custom_components/monitor_for_cloudflare` from the [latest release](https://github.com/the-cyberspace/monitor-for-cloudflare/releases)
   to `<config>/custom_components/monitor_for_cloudflare`.
2. Restart Home Assistant.

Requires Home Assistant 2026.12 or newer.

Then go to **Settings → Devices & services → Add integration → Monitor for Cloudflare** and paste an API token.

### API token

Create a token at **My Profile → API Tokens → Create Token → Custom token**:

| Permission | Needed for |
| --- | --- |
| Zone → Zone → Read | **required**: zones, status, plan, name servers |
| Zone → Zone Settings → Read | SSL mode, minimum TLS, Always use HTTPS, development mode, security level |
| Zone → DNS → Read | DNS record counts, DNSSEC, DNS change events |
| Zone → Analytics → Read | traffic and firewall sensors, firewall events |
| Zone → Zone Settings → Edit | optional: development mode switch, security level select |
| Zone → Cache Purge → Purge | optional: purge cache button |
| Zone → SSL and Certificates → Read | optional: certificate data from the API (otherwise read with a TLS handshake) |
| Account → Cloudflare Tunnel → Read | optional: tunnel count and tunnel problem sensor |
| Account → Turnstile → Read | optional: Turnstile widget count |
| Account → Workers Scripts → Read | optional: Workers count |
| Account → Cloudflare Pages → Read | optional: Pages projects and their latest deployment |
| Account → Radar → Read | optional: Cloudflare Radar internet outages and traffic trends |

Zone resources can be limited to specific zones. The setup only stores the token; it is redacted in diagnostics.
When a required zone permission is missing a repair issue lists it; optional ones are listed in the attributes of
the *Token expiry* sensor and in diagnostics. After changing the token, use **Reconfigure** (or reload the entry).

## What you get

One device per zone, one for the token/account, one for the status page, one for Cloudflare Radar and one per
monitored website.

**Zone** (every 10 minutes): zone status, plan, zone problem (not active / paused, with name servers), DNSSEC,
SSL mode, minimum TLS version, Always use HTTPS, DNS records (total, proxied, DNS-only, per type), edge certificate
expiry, development mode (switch), security level (select, including *I'm under attack*), purge cache (button),
DNS change event entity.

**Traffic** (GraphQL, every 15 minutes, last 24 hours): requests, requests in the last full hour, cached requests %,
bandwidth, cached bandwidth %, threats, page views, unique visitors today (yesterday as attribute), 4xx and 5xx
share, encrypted share. Top countries and status classes are attributes.

**Firewall** (last 24 hours): blocked, challenged, top rule and top country, per-rule/per-country counts, last event
(time, action, rule, country, host, path; never the client IP) and an event entity that fires for every new
block or challenge (at most 25 per poll; the first poll after a start is a silent baseline).

**Token and account**: token expiry (repair issue 14 days before), tunnels, Turnstile widgets, Workers and Pages
when the token allows it.

**Cloudflare status page** (every 5 minutes, no token): overall indicator, open incident, maintenance in progress,
and one sensor per chosen component (default: Amsterdam data center, Europe, API, Dashboard).

**Cloudflare Radar** (every 30 minutes, about 7 requests): internet outages nationwide and at your provider (number
of active outages; outages and traffic anomalies of the last 7 days and the latest outage as attributes), HTTP
traffic in the country and traffic of your provider compared with the same hour a week earlier (%). The country is
the one of Home Assistant unless set in the options. The provider (ASN) is set in the options, or found once a day
from the public IP address of this network (via Cloudflare's own `cdn-cgi/trace`; the IP is not stored). Radar's
country filter skips outages of a single network, so the worldwide outage list is filtered locally.

The status page and Radar are the same for every token, so with more than one entry only one entry needs them. The
option *Cloudflare status page and Radar* decides this: a new entry gets them only when no other entry has them,
and an entry where the option is turned off removes these two devices.

**Websites** (subentries; every minute by default): online (connectivity, offline only after *n* failed checks in
a row, default 2), response time, status code, `cf-cache-status`, data center from `cf-ray`, uptime 24h/7d/30d
(daily uptime as attribute), average, p95, fastest and slowest response time over 24 hours, speed rating (fast /
moderate / slow, thresholds in the options), last outage (start, end, duration, reason) and an outage event entity.
Optional keyword check, expected status codes (`200, 301-302`), timeout and a monitoring switch to pause checks.
History is kept locally (24 hours of checks, 30 days of hourly buckets, 90 days of outages).

### Events on the event bus

| Event | When |
| --- | --- |
| `monitor_for_cloudflare_dns_changed` | a DNS record was added, changed or removed |
| `monitor_for_cloudflare_firewall_event` | a new firewall block or challenge |
| `monitor_for_cloudflare_site_outage` | a website went offline or came back |

## Rate limits and data use

Cloudflare allows 1200 API requests per 5 minutes per user. With the defaults one zone costs about 5 REST requests
every 10 minutes and 2 GraphQL queries every 15 minutes. All intervals are in the options. The status page is read
from the public Statuspage API of cloudflarestatus.com. Radar costs about 7 requests per poll. Website checks are plain GET requests from Home Assistant
with a neutral User-Agent; they count as traffic in your own analytics. Nothing is sent anywhere else.

## Free plan notes

On the Free plan the GraphQL API allows `httpRequests1hGroups`, `httpRequests1dGroups` and the raw
`firewallEventsAdaptive` list (at most 1000 events per query; the `truncated` attribute shows when that limit is
hit), but not the grouped firewall datasets. Certificate packs need the *SSL and Certificates* permission; without
it the certificate is read from a TLS handshake with the zone apex.

## Known limitations

- A new zone, or new token permissions, appear after reloading the entry.
- Unique visitors are only available per calendar day (Cloudflare does not provide a rolling 24-hour value).
- Uptime counts failed checks, including single failures below the outage threshold.

## Removal

Delete the entry in **Settings → Devices & services**. The stored website history is removed with it. Then uninstall
it in the Marketplace (or delete the `custom_components/monitor_for_cloudflare` folder) and restart Home Assistant.

## Cloudflare Radar data

Data from the Radar API is published by Cloudflare under
[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): it may be shared with attribution and not
used commercially. The Radar sensors carry the attribution *Data: Cloudflare Radar (CC BY-NC 4.0)*.

## Trademarks

Cloudflare and the Cloudflare logo are trademarks and/or registered trademarks of Cloudflare, Inc. in the United
States and other jurisdictions. This project uses the name only to say what it works with, does not use the
Cloudflare logo and is not affiliated with Cloudflare, Inc.

## Licence

MIT, see [LICENSE](LICENSE).
