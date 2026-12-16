#!/usr/bin/env python3
"""Generate strings.json, translations/en.json and translations/nl.json.

Usage: python3 scripts/build_translations.py
One table keeps English and Dutch side by side, so they never drift apart.
"""

from __future__ import annotations

import json
from pathlib import Path

COMP = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "monitor_for_cloudflare"
)

ZONE_STATES = {
    "active": ("Active", "Actief"),
    "pending": ("Pending", "In afwachting"),
    "initializing": ("Initializing", "Wordt ingesteld"),
    "moved": ("Moved", "Verhuisd"),
    "deleted": ("Deleted", "Verwijderd"),
    "deactivated": ("Deactivated", "Gedeactiveerd"),
    "read_only": ("Read only", "Alleen lezen"),
}
DNSSEC_STATES = {
    "active": ("Active", "Actief"),
    "pending": ("Pending", "In afwachting"),
    "disabled": ("Disabled", "Uit"),
    "pending_disabled": ("Being disabled", "Wordt uitgezet"),
    "error": ("Error", "Fout"),
}
SSL_STATES = {
    "off": ("Off", "Uit"),
    "flexible": ("Flexible", "Flexibel"),
    "full": ("Full", "Volledig"),
    "strict": ("Full (strict)", "Volledig (strikt)"),
    "origin_pull": ("Strict (SSL-only origin pull)", "Strikt (alleen SSL naar origin)"),
}
SECURITY_STATES = {
    "off": ("Off", "Uit"),
    "essentially_off": ("Essentially off", "Vrijwel uit"),
    "low": ("Low", "Laag"),
    "medium": ("Medium", "Gemiddeld"),
    "high": ("High", "Hoog"),
    "under_attack": ("I'm under attack", "Onder aanval"),
}
INDICATOR_STATES = {
    "none": ("All systems operational", "Alles werkt"),
    "minor": ("Minor issues", "Kleine storing"),
    "major": ("Major outage", "Grote storing"),
    "critical": ("Critical outage", "Kritieke storing"),
    "maintenance": ("Maintenance", "Onderhoud"),
}
COMPONENT_STATES = {
    "operational": ("Operational", "Werkt"),
    "degraded_performance": ("Degraded performance", "Verminderde prestaties"),
    "partial_outage": ("Partial outage", "Gedeeltelijke storing"),
    "major_outage": ("Major outage", "Grote storing"),
    "under_maintenance": ("Under maintenance", "Onderhoud"),
}
SPEED_STATES = {
    "fast": ("Fast", "Snel"),
    "moderate": ("Moderate", "Redelijk"),
    "slow": ("Slow", "Traag"),
}

# key: (en name, nl name, states, attribute names)
SENSORS = {
    "zone_status": ("Zone status", "Zonestatus", ZONE_STATES),
    "plan": ("Plan", "Abonnement", None),
    "dnssec": ("DNSSEC", "DNSSEC", DNSSEC_STATES),
    "ssl_mode": ("SSL mode", "SSL-modus", SSL_STATES),
    "min_tls_version": ("Minimum TLS version", "Minimale TLS-versie", None),
    "security_level": ("Security level", "Beveiligingsniveau", SECURITY_STATES),
    "dns_records": ("DNS records", "DNS-records", None),
    "dns_records_proxied": ("Proxied DNS records", "DNS-records via proxy", None),
    "dns_records_dns_only": ("DNS-only records", "DNS-records zonder proxy", None),
    "certificate_expiry": ("Edge certificate expiry", "Certificaat verloopt", None),
    "requests_24h": ("Requests (24h)", "Verzoeken (24 u)", None),
    "requests_last_hour": ("Requests (last hour)", "Verzoeken (laatste uur)", None),
    "cached_requests_24h": ("Cached requests (24h)", "Uit cache (24 u)", None),
    "bandwidth_24h": ("Bandwidth (24h)", "Dataverkeer (24 u)", None),
    "cached_bandwidth_24h": (
        "Cached bandwidth (24h)",
        "Dataverkeer uit cache (24 u)",
        None,
    ),
    "threats_24h": ("Threats (24h)", "Bedreigingen (24 u)", None),
    "page_views_24h": ("Page views (24h)", "Paginaweergaven (24 u)", None),
    "unique_visitors_today": (
        "Unique visitors today",
        "Unieke bezoekers vandaag",
        None,
    ),
    "client_errors_24h": ("Client errors 4xx (24h)", "Clientfouten 4xx (24 u)", None),
    "server_errors_24h": ("Server errors 5xx (24h)", "Serverfouten 5xx (24 u)", None),
    "encrypted_requests_24h": (
        "Encrypted requests (24h)",
        "Versleutelde verzoeken (24 u)",
        None,
    ),
    "firewall_blocked_24h": (
        "Firewall blocked (24h)",
        "Firewall geblokkeerd (24 u)",
        None,
    ),
    "firewall_challenged_24h": (
        "Firewall challenged (24h)",
        "Firewall uitgedaagd (24 u)",
        None,
    ),
    "last_firewall_event": ("Last firewall event", "Laatste firewallmelding", None),
    "token_expiry": ("Token expiry", "Token verloopt", None),
    "tunnels": ("Tunnels", "Tunnels", None),
    "turnstile": ("Turnstile widgets", "Turnstile-widgets", None),
    "workers": ("Workers", "Workers", None),
    "pages": ("Pages projects", "Pages-projecten", None),
    "platform_status": ("Platform status", "Platformstatus", INDICATOR_STATES),
    "component": ("{component}", "{component}", COMPONENT_STATES),
    "radar_country_outages": (
        "Internet outages nationwide",
        "Internetstoringen landelijk",
        None,
    ),
    "radar_provider_outages": (
        "Internet outages at provider",
        "Internetstoringen bij provider",
        None,
    ),
    "radar_country_traffic_change": (
        "HTTP traffic vs last week",
        "HTTP-verkeer t.o.v. vorige week",
        None,
    ),
    "radar_provider_traffic_change": (
        "Provider traffic vs last week",
        "Providerverkeer t.o.v. vorige week",
        None,
    ),
    "response_time": ("Response time", "Responstijd", None),
    "status_code": ("Status code", "Statuscode", None),
    "cache_status": ("Cache status", "Cachestatus", None),
    "data_center": ("Data center", "Datacenter", None),
    "uptime_24h": ("Uptime (24h)", "Uptime (24 u)", None),
    "uptime_7d": ("Uptime (7d)", "Uptime (7 d)", None),
    "uptime_30d": ("Uptime (30d)", "Uptime (30 d)", None),
    "response_time_average": (
        "Average response time (24h)",
        "Gemiddelde responstijd (24 u)",
        None,
    ),
    "response_time_p95": ("Response time p95 (24h)", "Responstijd p95 (24 u)", None),
    "response_time_fastest": (
        "Fastest response (24h)",
        "Snelste respons (24 u)",
        None,
    ),
    "response_time_slowest": (
        "Slowest response (24h)",
        "Traagste respons (24 u)",
        None,
    ),
    "speed": ("Speed", "Snelheid", SPEED_STATES),
    "last_outage": ("Last outage", "Laatste storing", None),
}
BINARY = {
    "zone_problem": ("Zone problem", "Zoneprobleem"),
    "always_use_https": ("Always use HTTPS", "Altijd HTTPS"),
    "development_mode": ("Development mode", "Ontwikkelmodus"),
    "tunnel_problem": ("Tunnel problem", "Tunnelprobleem"),
    "incident": ("Incident", "Storing"),
    "maintenance": ("Maintenance in progress", "Onderhoud bezig"),
    "online": ("Online", "Online"),
}
SWITCH = {
    "development_mode": ("Development mode", "Ontwikkelmodus"),
    "monitoring": ("Monitoring", "Bewaking"),
}
EVENT_TYPES = {
    "record_added": ("Record added", "Record toegevoegd"),
    "record_changed": ("Record changed", "Record gewijzigd"),
    "record_removed": ("Record removed", "Record verwijderd"),
    "block": ("Blocked", "Geblokkeerd"),
    "challenge": ("Challenged", "Uitgedaagd"),
    "outage_started": ("Outage started", "Storing begonnen"),
    "outage_ended": ("Outage ended", "Storing voorbij"),
}
EVENTS = {
    "dns_change": (
        "DNS change",
        "DNS-wijziging",
        ["record_added", "record_changed", "record_removed"],
    ),
    "firewall": ("Firewall", "Firewall", ["block", "challenge"]),
    "outage": ("Outage", "Storing", ["outage_started", "outage_ended"]),
}

SITE_FIELDS = {
    "name": (
        "Name",
        "Naam",
        "Shown as the device name. Empty: the host name.",
        "Wordt de apparaatnaam. Leeg: de hostnaam.",
    ),
    "url": (
        "Address",
        "Adres",
        "The full address including http or https.",
        "Het volledige adres inclusief http of https.",
    ),
    "keyword": (
        "Keyword",
        "Trefwoord",
        "Optional text that must appear in the page.",
        "Optionele tekst die in de pagina moet staan.",
    ),
    "expected_status": (
        "Expected status codes",
        "Verwachte statuscodes",
        "Comma separated, ranges allowed: 200, 301-302.",
        "Met komma's, reeksen mogen: 200, 301-302.",
    ),
    "timeout": (
        "Timeout",
        "Time-out",
        "A check slower than this fails.",
        "Een check die langer duurt, mislukt.",
    ),
    "failure_threshold": (
        "Outage after failed checks",
        "Storing na mislukte checks",
        "Number of failed checks in a row before the site counts as offline.",
        "Aantal mislukte checks op rij voordat de site als offline telt.",
    ),
    "check_interval": (
        "Check interval",
        "Controle-interval",
        "Seconds between two checks.",
        "Seconden tussen twee checks.",
    ),
    "follow_redirects": (
        "Follow redirects",
        "Doorverwijzingen volgen",
        "Judge the final page after redirects.",
        "Beoordeel de eindpagina na doorverwijzingen.",
    ),
}


def build(lang: int) -> dict:
    """Build the translation tree for one language (0 = en, 1 = nl)."""
    en = lang == 0

    def pick(pair):
        return pair[lang]

    token_desc = (
        "Create an API token in the Cloudflare dashboard (My Profile → API Tokens) with at least Zone → Zone → Read, Zone → Zone Settings → Read, Zone → DNS → Read and Zone → Analytics → Read. Optional: Zone Settings → Edit (development mode, security level), Cache Purge (purge button), SSL and Certificates → Read, and the account permissions Cloudflare Tunnel, Turnstile, Workers Scripts and Cloudflare Pages → Read."
        if en
        else "Maak in het Cloudflare-dashboard (My Profile → API Tokens) een API-token met minimaal Zone → Zone → Read, Zone → Zone Settings → Read, Zone → DNS → Read en Zone → Analytics → Read. Optioneel: Zone Settings → Edit (ontwikkelmodus, beveiligingsniveau), Cache Purge (knop cache legen), SSL and Certificates → Read en de accountrechten Cloudflare Tunnel, Turnstile, Workers Scripts en Cloudflare Pages → Read."
    )
    token_field = {
        "data": {"api_token": "API token" if en else "API-token"},
        "data_description": {
            "api_token": "Stored in Home Assistant only; never shown again."
            if en
            else "Wordt alleen in Home Assistant bewaard en niet meer getoond."
        },
    }
    site_data = {k: pick((v[0], v[1])) for k, v in SITE_FIELDS.items()}
    site_desc = {k: pick((v[2], v[3])) for k, v in SITE_FIELDS.items()}

    def entity_states(states):
        return {k: pick(v) for k, v in states.items()}

    sensor = {}
    for key, (n_en, n_nl, states) in SENSORS.items():
        item = {"name": n_en if en else n_nl}
        if states:
            item["state"] = entity_states(states)
        sensor[key] = item
    return {
        "config": {
            "step": {
                "user": {
                    "title": "Monitor for Cloudflare",
                    "description": token_desc,
                    "data": {
                        **token_field["data"],
                        "monitor_zone_sites": "Also check the websites of the zones"
                        if en
                        else "Ook de websites van de zones controleren",
                    },
                    "data_description": {
                        **token_field["data_description"],
                        "monitor_zone_sites": "Adds a website check for the home page of every active zone. More sites can be added later."
                        if en
                        else "Voegt per actieve zone een websitecheck toe voor de homepage. Later kun je meer sites toevoegen.",
                    },
                },
                "reauth_confirm": {
                    "title": "New API token" if en else "Nieuwe API-token",
                    "description": (
                        "The API token of {title} no longer works. Enter a new one."
                        if en
                        else "De API-token van {title} werkt niet meer. Vul een nieuwe in."
                    ),
                    **token_field,
                },
                "reconfigure": {
                    "title": "Replace API token" if en else "API-token vervangen",
                    "description": (
                        "Enter a new API token for {title}, for example one with more permissions."
                        if en
                        else "Vul een nieuwe API-token in voor {title}, bijvoorbeeld een met meer rechten."
                    ),
                    **token_field,
                },
            },
            "error": {
                "invalid_auth": "The API token is not valid or not active."
                if en
                else "De API-token is ongeldig of niet actief.",
                "cannot_connect": "Could not reach the Cloudflare API."
                if en
                else "De Cloudflare-API is niet bereikbaar.",
                "no_zones": "The token cannot read any zone (needs Zone → Zone → Read)."
                if en
                else "De token kan geen enkele zone lezen (nodig: Zone → Zone → Read).",
            },
            "abort": {
                "already_configured": "This API token is already configured."
                if en
                else "Deze API-token is al ingesteld.",
                "reauth_successful": "The API token was updated."
                if en
                else "De API-token is bijgewerkt.",
                "reconfigure_successful": "The API token was replaced."
                if en
                else "De API-token is vervangen.",
            },
        },
        "config_subentries": {
            "site": {
                "entry_type": "Website",
                "initiate_flow": {"user": "Add website" if en else "Website toevoegen"},
                "step": {
                    "user": {
                        "title": "Add website" if en else "Website toevoegen",
                        "description": "Checks the address from Home Assistant: online state, response time, status code and Cloudflare cache headers."
                        if en
                        else "Controleert het adres vanuit Home Assistant: online, responstijd, statuscode en de cacheheaders van Cloudflare.",
                        "data": site_data,
                        "data_description": site_desc,
                    },
                    "reconfigure": {
                        "title": "Change website" if en else "Website wijzigen",
                        "data": {k: v for k, v in site_data.items() if k != "name"},
                        "data_description": {
                            k: v for k, v in site_desc.items() if k != "name"
                        },
                    },
                },
                "error": {
                    "invalid_url": "Enter a full address starting with http or https."
                    if en
                    else "Vul een volledig adres in dat met http of https begint.",
                    "invalid_status": "Use numbers separated by commas, or ranges such as 200-299."
                    if en
                    else "Gebruik getallen met komma's, of reeksen zoals 200-299.",
                },
                "abort": {
                    "already_configured": "This address is already monitored."
                    if en
                    else "Dit adres wordt al bewaakt.",
                    "reconfigure_successful": "The website was changed."
                    if en
                    else "De website is gewijzigd.",
                },
            }
        },
        "options": {
            "step": {
                "init": {
                    "title": "Options" if en else "Opties",
                    "data": {
                        "zone_interval": "Zone check interval"
                        if en
                        else "Interval zonecontrole",
                        "analytics_interval": "Analytics interval"
                        if en
                        else "Interval statistieken",
                        "status_interval": "Status page interval"
                        if en
                        else "Interval statuspagina",
                        "status_components": "Status page components"
                        if en
                        else "Onderdelen van de statuspagina",
                        "radar_interval": "Radar interval" if en else "Interval Radar",
                        "radar_location": "Radar country" if en else "Land voor Radar",
                        "radar_asn": "Provider network (ASN)"
                        if en
                        else "Netwerk van de provider (ASN)",
                        "fast_threshold": "Fast below" if en else "Snel onder",
                        "slow_threshold": "Slow from" if en else "Traag vanaf",
                    },
                    "data_description": {
                        "zone_interval": "Token, zones, settings, DNS and certificates. About 5 API requests per zone."
                        if en
                        else "Token, zones, instellingen, DNS en certificaten. Ongeveer 5 API-verzoeken per zone.",
                        "analytics_interval": "Traffic and firewall events (2 GraphQL queries per zone)."
                        if en
                        else "Verkeer en firewallmeldingen (2 GraphQL-query's per zone).",
                        "status_interval": "The public status page; no token needed."
                        if en
                        else "De openbare statuspagina; geen token nodig.",
                        "status_components": "One sensor per component, for example the Amsterdam data center."
                        if en
                        else "Eén sensor per onderdeel, bijvoorbeeld het datacenter in Amsterdam.",
                        "radar_interval": "Internet outages and traffic trends from Cloudflare Radar (about 7 API requests). Needs Account → Radar → Read on the token."
                        if en
                        else "Internetstoringen en verkeerstrends van Cloudflare Radar (ongeveer 7 API-verzoeken). De token heeft Account → Radar → Lezen nodig.",
                        "radar_location": "Two-letter country code, for example NL. Empty: the country of Home Assistant."
                        if en
                        else "Landcode van twee letters, bijvoorbeeld NL. Leeg: het land van Home Assistant.",
                        "radar_asn": "0 finds the provider from the public IP address of this network once a day."
                        if en
                        else "Bij 0 wordt de provider één keer per dag bepaald via het publieke IP-adres van dit netwerk.",
                        "fast_threshold": "Average response time that counts as fast."
                        if en
                        else "Gemiddelde responstijd die als snel telt.",
                        "slow_threshold": "Average response time that counts as slow."
                        if en
                        else "Gemiddelde responstijd die als traag telt.",
                    },
                }
            },
            "error": {
                "slow_below_fast": "'Slow from' must be higher than 'Fast below'."
                if en
                else "'Traag vanaf' moet hoger zijn dan 'Snel onder'."
            },
        },
        "device": {
            "account": {"name": "{title} account"},
            "platform": {"name": "Cloudflare status" if en else "Cloudflare-status"},
            "radar": {"name": "Cloudflare Radar"},
            "site": {"name": "{name} website"},
        },
        "entity": {
            "sensor": sensor,
            "binary_sensor": {k: {"name": pick(v)} for k, v in BINARY.items()},
            "switch": {k: {"name": pick(v)} for k, v in SWITCH.items()},
            "select": {
                "security_level": {
                    "name": "Security level" if en else "Beveiligingsniveau",
                    "state": entity_states(SECURITY_STATES),
                }
            },
            "button": {"purge_cache": {"name": "Purge cache" if en else "Cache legen"}},
            "event": {
                key: {
                    "name": pick((n_en, n_nl)),
                    "state_attributes": {
                        "event_type": {
                            "state": {t: pick(EVENT_TYPES[t]) for t in types}
                        }
                    },
                }
                for key, (n_en, n_nl, types) in EVENTS.items()
            },
        },
        "issues": {
            "missing_permissions": {
                "title": "API token of {title} lacks permissions"
                if en
                else "API-token van {title} mist rechten",
                "description": (
                    "Some sensors cannot be created. Missing: {permissions}. Edit the token in the Cloudflare dashboard (permissions can be added to an existing token), then reload the integration."
                    if en
                    else "Sommige sensoren kunnen niet worden gemaakt. Ontbreekt: {permissions}. Pas de token aan in het Cloudflare-dashboard (je kunt rechten aan een bestaande token toevoegen) en herlaad daarna de integratie."
                ),
            },
            "token_expiring": {
                "title": "API token of {title} expires soon"
                if en
                else "API-token van {title} verloopt binnenkort",
                "description": (
                    "The token expires on {date}. Extend it in the Cloudflare dashboard or create a new one and use Reconfigure."
                    if en
                    else "De token verloopt op {date}. Verleng hem in het Cloudflare-dashboard of maak een nieuwe en kies Opnieuw configureren."
                ),
            },
        },
        "exceptions": {
            "permission_denied": {
                "message": "The API token may not do this: {error}"
                if en
                else "De API-token mag dit niet: {error}"
            },
            "api_error": {
                "message": "Cloudflare API error: {error}"
                if en
                else "Fout van de Cloudflare-API: {error}"
            },
        },
    }


def main() -> None:
    """Write the files."""
    en = build(0)
    (COMP / "translations").mkdir(exist_ok=True)
    for path, data in (
        (COMP / "strings.json", en),
        (COMP / "translations" / "en.json", en),
        (COMP / "translations" / "nl.json", build(1)),
    ):
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
