# Monitor for Cloudflare®

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/monitor_for_cloudflare/brand/dark_icon.png">
  <img src="custom_components/monitor_for_cloudflare/brand/icon.png" alt="Monitor for Cloudflare icon: a globe above a pulse line" width="96">
</picture>

<!-- Marketplace badge: change it to [![Marketplace: available](https://img.shields.io/badge/Marketplace-available-41BDF5)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=the-cyberspace&repository=monitor-for-cloudflare&category=integration) once hacs/default pull request 16839 is merged. -->
[![Marketplace: pending approval](https://img.shields.io/badge/Marketplace-pending%20approval-orange)](https://github.com/hacs/default/pull/16839)
[![Latest release](https://img.shields.io/github/v/release/the-cyberspace/monitor-for-cloudflare?label=release)](https://github.com/the-cyberspace/monitor-for-cloudflare/releases/latest)
[![Minimum Home Assistant version (from hacs.json)](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fthe-cyberspace%2Fmonitor-for-cloudflare%2Fmain%2Fhacs.json&query=%24.homeassistant&label=Home%20Assistant&prefix=%E2%89%A5%20&color=41BDF5&logo=homeassistant&logoColor=white)](https://github.com/the-cyberspace/monitor-for-cloudflare/blob/main/hacs.json)
[![Validate workflow status](https://img.shields.io/github/actions/workflow/status/the-cyberspace/monitor-for-cloudflare/validate.yml?branch=main&label=validate)](https://github.com/the-cyberspace/monitor-for-cloudflare/actions/workflows/validate.yml)
[![Licence](https://img.shields.io/github/license/the-cyberspace/monitor-for-cloudflare?label=licence)](https://github.com/the-cyberspace/monitor-for-cloudflare/blob/main/LICENSE)

[![GitHub stars](https://img.shields.io/github/stars/the-cyberspace/monitor-for-cloudflare?style=flat&label=stars)](https://github.com/the-cyberspace/monitor-for-cloudflare/stargazers)
[![Downloads of all releases](https://img.shields.io/github/downloads/the-cyberspace/monitor-for-cloudflare/total?label=downloads)](https://github.com/the-cyberspace/monitor-for-cloudflare/releases)
[![Last commit](https://img.shields.io/github/last-commit/the-cyberspace/monitor-for-cloudflare?label=last%20commit)](https://github.com/the-cyberspace/monitor-for-cloudflare/commits/main)
[![Open issues](https://img.shields.io/github/issues/the-cyberspace/monitor-for-cloudflare?label=open%20issues)](https://github.com/the-cyberspace/monitor-for-cloudflare/issues)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/zone-traffic-website-dark.png">
  <img alt="Home Assistant dashboard with built-in cards for one Cloudflare zone (example.com): zone status, plan, SSL mode, minimum TLS version, Always use HTTPS, DNSSEC, DNS records, edge certificate expiry, security level and zone problem; traffic of the last 24 hours with a bar chart of requests per hour; and a monitored website (online, response time, uptime, speed, p95, status code) above the Cloudflare status page and Radar sensors" src="docs/images/zone-traffic-website-light.png">
</picture>

*Example dashboard: one zone, its traffic and one monitored website, shown with the built-in entities, tile,
heading and statistics graph cards. Live data of a test zone with a read-only token; the domain names are replaced
with example.com and the bar chart uses the imported hourly request counts of that zone.*

**See it in action.** Screenshots from a clean Home Assistant 2026.12 test instance. Setup asks for an API token
only; websites are added later with **Add website**, and **Configure** sets the intervals, the status page and
Radar sensors and the response time thresholds.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/setup-token-dark.png">
  <img alt="Setup dialog: the API token with the permissions it needs, and the option to also check the websites of the zones" src="docs/images/setup-token-light.png" width="270">
</picture>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/add-website-dark.png">
  <img alt="Add website dialog: name, address, keyword, expected status codes, timeout, outage after failed checks, check interval and follow redirects" src="docs/images/add-website-light.png" width="270">
</picture>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/options-dark.png">
  <img alt="Options dialog: zone and analytics intervals, Cloudflare status page and Radar on or off, status page interval and components, Radar interval, country and provider network, and the fast and slow response time thresholds" src="docs/images/options-light.png" width="270">
</picture>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/integration-page-dark.png">
  <img alt="The Monitor for Cloudflare integration page in Home Assistant with its icon, one entry for the zone example.com (zone, account, status page and Radar devices) and one website entry" src="docs/images/integration-page-light.png" width="560">
</picture>

A Home Assistant integration that **monitors your own Cloudflare zones**: zone and DNS configuration, traffic and
firewall analytics, the edge certificate, the API token, the public Cloudflare status page and, optionally, an
uptime check of your websites from your own network.

The built-in Cloudflare integration of Home Assistant only updates DNS records. This integration adds the
monitoring side and works with a **zone-scoped API token on the Free plan**. Features that need more permissions
are switched on automatically when the token allows them; missing permissions are reported, never fatal.

This project is not affiliated with, endorsed by or sponsored by Cloudflare, Inc.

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

When Home Assistant starts, only the token is checked (one request): a revoked token still asks for a new one and an
unreachable API still means *retry later*. The first full refresh then runs in the background, so the start of Home
Assistant does not wait for it; until it is done the entities show as unavailable. If it fails, it is tried again
after 30 seconds, then after twice as long each time, up to 15 minutes.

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

## Contributing

Bug reports, ideas, translations and pull requests are welcome. Please read the short
[contributing guide](https://github.com/the-cyberspace/.github/blob/main/CONTRIBUTING.md) first.

New ideas and extensions are always welcome. Open a
[feature request](https://github.com/the-cyberspace/monitor-for-cloudflare/issues/new?template=feature_request.yml) and describe what you would like to see.

This project builds on other open source projects and open data. You can find them in
[Why open source](https://the-cyberspace.github.io/open-koppelingen/en/open-source/).

## Licence

MIT, see [LICENSE](LICENSE).
