"""fetch_internet_outage_events: recent country-level internet disruptions detected by IODA (Georgia Tech's Internet Outage Detection and Analysis), a measured security and access signal.

Why (2026-12-05 source inspection, accepted the same day): connectivity loss is one of the few security-relevant signals that is measured, not reported by media: it hides what other data cannot
show (a shutdown, a cut cable, damage to infrastructure) and it limits what aid agencies can do. IODA answered with real detected events and needs no key.

What it returns: events from IODA's outage feed for the last days, for one country or the world, each with its start, duration, the detection source (routing announcements, active probing or darknet
traffic) and method, and IODA's own score. What it does not do, and the reply says so: it gives no cause (a power cut, a storm, a shutdown and damage look alike to it); no event does not prove
normal service (IODA detects drops against a country's recent pattern, and small or already-poor networks can fall below its threshold); the score is a relative anomaly strength, not a percentage of lost
connectivity. The service's own copyright line is carried in every reply: it reads 'All Rights Reserved', so check IODA's terms before publishing or redistributing its data.
Honest status: the entity lookup and the events feed were read live on 2026-12-05; parsing is tested offline on those shapes. No layer is built: the events have no geometry."""
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

from ...net import build_request as _net_build_request
from ...net import read_capped as _read_capped
from ._urllib_retry import urlopen_with_retry
from .registry import register_tool

IODA = "https://api.ioda.inetintel.cc.gatech.edu/v2/"
SOURCES = {"bgp": "routing announcements (BGP)", "ping-slash24": "active probing", "ucsd-nt": "darknet traffic", "gtr": "Google transparency report traffic", "merit-nt": "darknet traffic (Merit)"}
CAUTION = ("IODA detects drops in connectivity signals against a country's recent pattern. An event does not say why it happened (a shutdown, a power cut, a storm and damage can look the same), and no "
           "event does not prove normal service: small or already-poor networks can fall below its detection threshold. The score is a relative anomaly strength, not a percentage of connectivity lost.")


class IodaError(Exception):
    pass


def _get_json(url, timeout=90):
    try:
        with urlopen_with_retry(_net_build_request(url, headers={"User-Agent": "QGIS-AI-Assistant", "Accept": "application/json"}), timeout=timeout) as response:
            return json.loads(_read_capped(response, 8 * 1024 * 1024).decode("utf-8"))
    except (OSError, ValueError) as e:
        raise IodaError(f"IODA could not be reached or answered something unreadable ({type(e).__name__}); it can be slow, try again in a minute.") from e


def _iso(epoch):
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def parse_events(payload, now):
    """[{'country', 'code', 'start', 'duration_hours', 'ongoing', 'source', 'method', 'score'}] newest first, from an IODA outage-events answer in 'codf' format; rows that are not in that shape are dropped. Pure."""
    rows = payload.get("data") if isinstance(payload, dict) else None
    out = []
    for e in rows if isinstance(rows, list) else []:
        if not isinstance(e, dict) or not isinstance(e.get("start"), (int, float)) or not isinstance(e.get("duration"), (int, float)):
            continue
        location = str(e.get("location") or "")
        end = e["start"] + e["duration"]
        out.append({"country": e.get("location_name"), "code": location.split("/")[-1] if "/" in location else None, "start": _iso(e["start"]), "start_epoch": int(e["start"]), "duration_hours": round(e["duration"] / 3600.0, 1),
                    "ongoing": bool(end >= now - 3600), "source": SOURCES.get(str(e.get("datasource")), e.get("datasource")), "method": e.get("method"),
                    "score": round(float(e["score"]), 1) if isinstance(e.get("score"), (int, float)) else None})
    out.sort(key=lambda r: r["start_epoch"], reverse=True)
    return out


def resolve_country(fetch, text):
    """('CODE', 'Name') for a two-letter IODA country code or a country name, else (None, why). Pure given `fetch`."""
    text = str(text or "").strip()
    if not text:
        return None, "country is empty."
    query = {"entityType": "country", ("entityCode" if re.fullmatch(r"[A-Za-z]{2}", text) else "search"): text.upper() if len(text) == 2 else text}
    data = fetch(IODA + "entities/query?" + urlencode(query, quote_via=quote))
    rows = data.get("data") if isinstance(data, dict) else None
    rows = [r for r in rows if isinstance(r, dict) and r.get("code")] if isinstance(rows, list) else []
    exact = [r for r in rows if str(r.get("name") or "").lower() == text.lower() or str(r.get("code")).lower() == text.lower()]
    if len(exact) == 1 or len(rows) == 1:
        r = (exact or rows)[0]
        return r["code"], r.get("name")
    if not rows:
        return None, f"IODA knows no country '{text}'. Use the two-letter code (for example 'SD') or the English country name."
    return None, "More than one country matches: " + ", ".join(f"{r.get('name')} ({r.get('code')})" for r in rows[:8]) + ". Use the two-letter code."


def events_with(fetch, country=None, days=14, limit=25, now=None, min_hours=0.5):
    """The tool with the HTTP call injected. Pure given `fetch`."""
    now = int(now or time.time())
    try:
        days, limit, min_hours = min(max(int(days), 1), 90), min(max(int(limit), 1), 100), max(float(min_hours), 0.0)
    except (TypeError, ValueError):
        return {"error": "days, limit and min_hours must be numbers."}
    try:
        code = name = None
        if country:
            code, name = resolve_country(fetch, country)
            if code is None:
                return {"error": name}
        query = {"from": now - days * 86400, "until": now, "entityType": "country", "limit": 200, "format": "codf"}
        if code:
            query["entityCode"] = code
        data = fetch(IODA + "outages/events?" + urlencode(query))
        copyright_line = data.get("copyright") if isinstance(data, dict) else None
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise IodaError("IODA answered in a shape this tool does not know (no list of events); the tool needs updating.")
    except IodaError as e:
        return {"error": str(e)}
    every = parse_events(data, now)
    events = [e for e in every if e["duration_hours"] >= min_hours]
    short = len(every) - len(events)
    base = {"success": True, "scope": name or "all countries", "days": days, "caution": CAUTION, "service_copyright": copyright_line,
            "min_hours": min_hours, "hidden_shorter_than_min_hours": short,
            "terms_note": "IODA's own notice reads 'All Rights Reserved': check its terms of use before publishing or redistributing these figures. Name IODA (Georgia Tech) as the source."}
    if not events:
        return dict(base, no_events=True, events=[], message=f"IODA detected no connectivity disruption of at least {min_hours:g} h for {name or 'any country'} in the last {days} days"
                    + (f" ({short} shorter one(s) were left out)" if short else "") + ". " + CAUTION)
    capped = " The service returned its limit of 200 events, so older ones may be missing: narrow to one country or fewer days." if len(every) >= 200 else ""
    hidden = f" {short} event(s) shorter than {min_hours:g} h were left out." if short else ""
    return dict(base, events=events[:limit], matched=len(events), message=f"IODA detected {len(events)} disruption event(s) of at least {min_hours:g} h for {name or 'all countries'} in the last {days} days (newest {min(limit, len(events))} shown)." + hidden + capped + " " + CAUTION)


@register_tool(
    "fetch_internet_outage_events",
    "List recent internet disruptions detected by IODA (Georgia Tech's Internet Outage Detection and Analysis) for one country or the world: start, duration, whether it is ongoing, the detection source "
    "(routing, active probing, darknet traffic) and IODA's score. Free, no key. country is a two-letter code ('SD') or an English country name; days up to 90. It gives NO cause, 'no event' does not prove "
    "normal service, and the score is a relative anomaly strength, not a percentage: say all three. Quote IODA's copyright line and say to check its terms before republishing. Adds no layer: the "
    "events have no geometry.",
    {"type": "object", "properties": {"country": {"type": "string", "description": "Two-letter code or English name. Omit for all countries."}, "days": {"type": "integer", "description": "Look-back in days (default 14, at most 90)."},
                                      "limit": {"type": "integer", "description": "Most events to list (default 25, at most 100)."},
                                      "min_hours": {"type": "number", "description": "Leave out events shorter than this many hours (default 0.5; many are minutes-long noise)."}}, "required": []},
    keywords=["internet outage", "internet shutdown", "connectivity", "network disruption", "ioda", "blackout internet", "telecom outage", "internet down", "connectivity loss"],
)
def fetch_internet_outage_events(country: str | None = None, days: int = 14, limit: int = 25, min_hours: float = 0.5):
    return events_with(_get_json, country, days, limit, min_hours=min_hours)
