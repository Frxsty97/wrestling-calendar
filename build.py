#!/usr/bin/env python3
"""Build WWE + AEW calendar feeds (.ics) from the promotions' official sites.

Runs daily in GitHub Actions. Writes:
  docs/wrestling.ics  (everything)
  docs/wwe.ics
  docs/aew.ics
and keeps data/events.json so recent past events stay in the calendar.

Sources
  AEW  https://www.allelitewrestling.com/api/events  (the JSON behind aew-events)
  WWE  https://www.wwe.com/events                    (event list + featured events)
  NXT  weekly TV isn't on wwe.com/events, so it is generated from its usual slot.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "config.json").read_text())
CACHE_PATH = ROOT / "data" / "events.json"
OUT_DIR = ROOT / "docs"

HEADERS = {
    "User-Agent": "wrestling-calendar/1.0 (personal calendar feed; github.com/Frxsty97/wrestling-calendar)",
    "Accept-Language": "en-GB,en;q=0.8",
}
UTC = timezone.utc
ET = ZoneInfo("America/New_York")
LONDON = ZoneInfo("Europe/London")

_session = requests.Session()
_session.headers.update(HEADERS)


def fetch(url: str) -> str:
    for attempt in range(3):
        try:
            r = _session.get(url, timeout=30)
            if r.status_code == 200:
                return r.text
            print(f"  HTTP {r.status_code} for {url}", file=sys.stderr)
        except requests.RequestException as e:
            print(f"  error for {url}: {e}", file=sys.stderr)
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Could not fetch {url}")


# ------------------------------------------------------------ time zones

US_TZ = {
    **dict.fromkeys("CT DE DC FL GA IN KY ME MD MA MI NH NJ NY NC OH PA RI SC VT VA WV".split(), "America/New_York"),
    **dict.fromkeys("AL AR IL IA KS LA MN MS MO NE ND OK SD TN TX WI".split(), "America/Chicago"),
    **dict.fromkeys("CO MT NM UT WY ID".split(), "America/Denver"),
    "AZ": "America/Phoenix", "NV": "America/Los_Angeles", "CA": "America/Los_Angeles",
    "OR": "America/Los_Angeles", "WA": "America/Los_Angeles", "AK": "America/Anchorage", "HI": "Pacific/Honolulu",
    # Canada
    "ON": "America/Toronto", "QC": "America/Toronto", "BC": "America/Vancouver", "AB": "America/Edmonton",
    "MB": "America/Winnipeg", "SK": "America/Regina", "NS": "America/Halifax", "NB": "America/Halifax",
    "NL": "America/St_Johns", "PE": "America/Halifax",
}
COUNTRY_TZ = {
    "england": "Europe/London", "scotland": "Europe/London", "wales": "Europe/London",
    "northern ireland": "Europe/London", "uk": "Europe/London", "united kingdom": "Europe/London",
    "ireland": "Europe/Dublin", "france": "Europe/Paris", "germany": "Europe/Berlin", "belgium": "Europe/Brussels",
    "netherlands": "Europe/Amsterdam", "spain": "Europe/Madrid", "italy": "Europe/Rome", "poland": "Europe/Warsaw",
    "sweden": "Europe/Stockholm", "hungary": "Europe/Budapest", "austria": "Europe/Vienna",
    "switzerland": "Europe/Zurich", "denmark": "Europe/Copenhagen", "norway": "Europe/Oslo",
    "finland": "Europe/Helsinki", "czech republic": "Europe/Prague", "portugal": "Europe/Lisbon",
    "saudi arabia": "Asia/Riyadh", "uae": "Asia/Dubai", "japan": "Asia/Tokyo", "india": "Asia/Kolkata",
    "new zealand": "Pacific/Auckland", "mexico": "America/Mexico_City", "canada": "America/Toronto",
}
AU_TZ = {"VIC": "Australia/Melbourne", "NSW": "Australia/Sydney", "QLD": "Australia/Brisbane",
         "SA": "Australia/Adelaide", "TAS": "Australia/Hobart", "ACT": "Australia/Sydney", "WA": "Australia/Perth"}
AU_CITIES = {"perth": "WA", "melbourne": "VIC", "sydney": "NSW", "brisbane": "QLD", "adelaide": "SA"}
MX_CODES = {"JAL", "PUE", "MEX", "GRO", "CDMX", "QRO", "COA", "CHH", "SON", "YUC", "ROO", "AGS", "SLP", "GTO", "MOR", "VER"}
MX_CITIES = {"monterrey", "tijuana", "guadalajara", "mexico city", "puebla", "acapulco"}


def venue_tz(location: str) -> ZoneInfo:
    """Guess a venue's time zone from WWE's 'City, ST' / 'City, Country,' text."""
    parts = [p.strip() for p in location.split(",") if p.strip()]
    city = parts[0].lower() if parts else ""
    rest = [p.lower() for p in parts[1:]]
    if "australia" in rest or city in AU_CITIES:
        state = next((p.upper() for p in rest if p.upper() in AU_TZ and p.upper() != "WA"), None)
        return ZoneInfo(AU_TZ[state or AU_CITIES.get(city, "NSW")])
    for p in rest:
        if p in COUNTRY_TZ:
            return ZoneInfo(COUNTRY_TZ[p])
    if city in MX_CITIES or (rest and rest[-1].upper() in MX_CODES):
        return ZoneInfo("America/Mexico_City")
    if rest and rest[-1].upper() in US_TZ:
        return ZoneInfo(US_TZ[rest[-1].upper()])
    return ET


def wwe_wall_clock(iso: str, location: str) -> datetime:
    """wwe.com stores the venue's local clock time as if it were US Eastern
    (7:30pm in Perth is written as 00:30Z, which is 7:30pm ET). Undo that."""
    as_et = datetime.fromisoformat(iso).astimezone(ET)
    return as_et.replace(tzinfo=venue_tz(location))


# ------------------------------------------------------------ sources

def classify(name: str) -> str:
    n = name.lower()
    for kind, words in CONFIG["classify"].items():
        if not kind.startswith("_") and any(w.lower() in n for w in words):
            return kind
    return "special"


def camel(d: dict) -> dict:
    """AEW's API uses snake_case; the page payload uses camelCase. Accept both."""
    return {re.sub(r"_([a-z])", lambda m: m.group(1).upper(), k): v for k, v in d.items()}


def aew_events() -> list[dict]:
    rows, page, last = [], 1, 1
    try:
        while page <= last and page <= 10:
            body = fetch(f"https://www.allelitewrestling.com/api/events?page={page}")
            data = json.loads(body)
            if not data.get("data"):
                raise ValueError(f"no events in API response: {body[:300]!r}")
            rows += data["data"]
            last = data.get("meta", {}).get("lastPage", 1)
            page += 1
    except (RuntimeError, ValueError, KeyError, AttributeError) as e:
        print(f"  AEW API failed ({e}); falling back to the events page", file=sys.stderr)
        rows = parse_aew_page(fetch("https://www.allelitewrestling.com/aew-events"))
    rows = [camel(r) for r in rows]
    venues = {}
    try:
        for r in parse_aew_page(fetch("https://www.allelitewrestling.com/aew-events")):
            if r.get("location"):
                venues[str(r["id"])] = r["location"]
    except (RuntimeError, ValueError, KeyError, AttributeError, StopIteration) as e:
        print(f"  couldn't read venues from the events page ({e})", file=sys.stderr)
    for r in rows:
        if not r.get("location") and str(r["id"]) not in venues:
            try:
                detail = json.loads(fetch(f"https://www.allelitewrestling.com/api/events/{r['id']}"))
                detail = camel(detail.get("data", detail))
                if isinstance(detail.get("location"), dict):
                    venues[str(r["id"])] = detail["location"]
            except (RuntimeError, ValueError, KeyError, AttributeError):
                pass
        r.setdefault("location", venues.get(str(r["id"])))
    out = []
    for r in rows:
        loc = camel(r.get("location") or {})
        if not r.get("eventStartAt"):
            continue
        start = datetime.fromisoformat(r["eventStartAt"].replace("Z", "+00:00")).astimezone(UTC)
        out.append({
            "uid": f"aew-{r['id']}",
            "promotion": "AEW",
            "name": r["title"],
            "kind": classify(r["title"]),
            "start": start.isoformat(),
            "time_known": r.get("tbaState", "non_tba") == "non_tba",
            "tz": r.get("timezone") or "America/New_York",
            "venue": loc.get("name", ""),
            "location": ", ".join(x for x in (loc.get("city"), loc.get("state")) if x),
            "url": f"https://www.allelitewrestling.com/events/{r['id']}",
        })
    return out


def parse_aew_page(html: str) -> list[dict]:
    """Decode Nuxt's __NUXT_DATA__ payload (first page of events only)."""
    raw = re.search(r'id="__NUXT_DATA__"[^>]*>(.*?)</script>', html, re.S).group(1)
    d = json.loads(raw)

    def res(v, depth=0):
        if depth > 8 or isinstance(v, bool) or not isinstance(v, int) or not 0 <= v < len(d):
            return v
        v = d[v]
        if isinstance(v, dict):
            return {k: res(x, depth + 1) for k, x in v.items()}
        if isinstance(v, list):
            if v and v[0] in ("ShallowReactive", "Reactive", "Ref", "ShallowRef"):
                return res(v[1], depth + 1)
            return [res(x, depth + 1) for x in v]
        return v

    data = res(0)["data"]
    key = next(k for k in data if k.startswith("events-all"))
    return data[key]["data"]


def wwe_events() -> list[dict]:
    soup = BeautifulSoup(fetch("https://www.wwe.com/events"), "html.parser")
    found: dict[str, dict] = {}

    for rail in soup.select(".events-search-results--right-rail"):
        a = rail.select_one("h2 a[href]")
        t = rail.select_one("time[datetime]")
        loc = rail.select_one(".venue-container")
        if not (a and t and loc):
            continue
        venue = ""
        for ptag in rail.select("p"):
            txt = ptag.get_text(" ", strip=True)
            if "|" in txt:
                venue = txt.split("|", 1)[1].strip()
                break
        found.setdefault(a["href"].strip(), {"name": a.get_text(" ", strip=True), "iso": t["datetime"],
                                             "location": loc.get_text(" ", strip=True).strip(", "), "venue": venue})

    for card in soup.select(".featured-event"):
        a = card.select_one('a[href^="/event/"]')
        t = card.select_one("time[datetime]")
        meta = card.select_one(".events-breaker-meta")
        if not (a and t and meta):
            continue
        href = a["href"].strip()
        loc = meta.select_one(".event-breaker--meta-location")
        tm = meta.select_one(".event-breaker--meta-time")
        venue = tm.get_text(" ", strip=True).split("|", 1)[1].strip() if tm and "|" in tm.get_text() else ""
        found.setdefault(href, {"name": "", "iso": t["datetime"],
                                "location": loc.get_text(" ", strip=True) if loc else "", "venue": venue})

    # Featured cards have no title text; the trending cards and event slugs do
    for item in soup.select(".event-item a.event-link[href]"):
        title = item.select_one(".le-card-meta-title")
        href = item["href"].strip()
        if title and href in found and not found[href]["name"]:
            found[href]["name"] = title.get_text(" ", strip=True)
    for href, e in found.items():
        if not e["name"]:
            slug = re.sub(r"-\d+$", "", href.rsplit("/", 1)[-1])
            fixes = {"aaa": "AAA", "nxt": "NXT", "smackdown": "SmackDown", "raw": "RAW", "wwe": "WWE"}
            e["name"] = " ".join(fixes.get(w, w if w in ("x", "of", "the", "to", "de") else w.capitalize())
                                 for w in slug.split("-"))

    out = []
    for href, e in found.items():
        start = wwe_wall_clock(e["iso"], e["location"]).astimezone(UTC)
        out.append({
            "uid": "wwe-" + href.rsplit("/", 1)[-1],
            "promotion": "WWE",
            "name": e["name"],
            "kind": classify(e["name"]),
            "start": start.isoformat(),
            "time_known": True,
            "tz": str(venue_tz(e["location"])),
            "venue": e["venue"],
            "location": e["location"],
            "url": "https://www.wwe.com" + href,
        })
    return out


def generated_weekly(today: date) -> list[dict]:
    out = []
    for show in CONFIG.get("generated_weekly", []):
        if show.get("_disabled"):
            continue
        hh, mm = map(int, show["start_et"].split(":"))
        d = today + timedelta(days=(show["weekday"] - today.weekday()) % 7)
        for _ in range(show.get("weeks_ahead", 10)):
            start = datetime(d.year, d.month, d.day, hh, mm, tzinfo=ET)
            out.append({
                "uid": f"gen-{show['name'].lower().replace(' ', '-')}-{d:%Y%m%d}",
                "promotion": show["promotion"], "name": show["name"], "kind": "tv",
                "start": start.astimezone(UTC).isoformat(), "time_known": True, "tz": "America/New_York",
                "venue": "", "location": "", "url": show.get("url", ""), "generated": True,
                "hours": show.get("hours", 2),
            })
            d += timedelta(days=7)
    return out


# ------------------------------------------------------------ timing

def timing(ev: dict):
    """(start_utc, end_utc, note) or None for an all-day event."""
    start = datetime.fromisoformat(ev["start"])
    for key, o in CONFIG.get("overrides", {}).items():
        if not key.startswith("_") and key.lower() in ev["name"].lower():
            s = datetime.strptime(o["start_uk"], "%Y-%m-%d %H:%M").replace(tzinfo=LONDON)
            return s.astimezone(UTC), (s + timedelta(hours=o.get("hours", 3))).astimezone(UTC), \
                "Start time set in config.json."
    if ev.get("generated"):
        return start, start + timedelta(hours=ev.get("hours", 2)), \
            "Usual weekly slot (generated, not from an official listing) - check for schedule changes."
    if not ev.get("time_known", True):
        return None
    if ev["kind"] == "tv" and ev["tz"].startswith("America/"):
        for rule in CONFIG["tv_slots"]:
            listed = start.astimezone(ET)
            if rule["match"].lower() in ev["name"].lower() and listed.weekday() == rule["weekday"]:
                hh, mm = map(int, rule["start_et"].split(":"))
                s = listed.replace(hour=hh, minute=mm, second=0)
                return s.astimezone(UTC), (s + timedelta(hours=rule["hours"])).astimezone(UTC), \
                    "Usual US broadcast slot."
    hours = CONFIG["default_hours"].get(ev["kind"], 3)
    return start, start + timedelta(hours=hours), \
        f"{ev['promotion']}'s listed time (often when doors open, so the show may start a bit later)."


# ------------------------------------------------------------ calendar

KIND_LABEL = {"tv": "Weekly TV", "ple": "Premium live event / PPV", "special": "Special event",
              "house": "House show", "other_brand": "Other brand"}


def esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line: str) -> str:
    if len(line.encode("utf-8")) <= 75:
        return line
    parts, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not parts else 74):
            parts.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    parts.append(cur.decode("utf-8"))
    return "\r\n ".join(parts)


def vevent(ev: dict) -> list[str]:
    when = timing(ev)
    name = ev["name"] if ev["name"].upper().startswith(ev["promotion"]) else f"{ev['promotion']} {ev['name']}"
    desc = [KIND_LABEL.get(ev["kind"], ev["kind"]), when[2] if when else "Start time not announced yet."]
    if ev.get("url"):
        desc.append(ev["url"])
    location = ", ".join(x for x in (ev.get("venue"), ev.get("location")) if x)
    lines = [
        "BEGIN:VEVENT",
        f"UID:{ev['uid']}@wrestling-calendar",
        f"DTSTAMP:{ev['first_seen'].replace('-', '')}T000000Z",
        f"SUMMARY:{esc(name)}",
    ]
    if when:
        lines += [f"DTSTART:{when[0]:%Y%m%dT%H%M%SZ}", f"DTEND:{when[1]:%Y%m%dT%H%M%SZ}"]
    else:
        day = datetime.fromisoformat(ev["start"]).astimezone(ZoneInfo(ev["tz"])).date()
        lines += [f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}",
                  "TRANSP:TRANSPARENT"]
    if location:
        lines.append(f"LOCATION:{esc(location)}")
    lines.append(f"DESCRIPTION:{esc(chr(10).join(desc))}")
    if ev.get("url"):
        lines.append(f"URL:{ev['url']}")
    lines += [f"CATEGORIES:{ev['promotion']}", "END:VEVENT"]
    return lines


def write_ics(path: Path, title: str, events: list[dict]) -> None:
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Frxsty97//wrestling-calendar//EN",
        "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:{esc(title)}",
        "X-WR-TIMEZONE:Europe/London", "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H",
    ]
    for ev in sorted(events, key=lambda e: (e["start"], e["name"])):
        lines += vevent(ev)
    lines.append("END:VCALENDAR")
    path.write_text("\r\n".join(fold(l) for l in lines) + "\r\n", encoding="utf-8", newline="")


# ------------------------------------------------------------ main

def main() -> int:
    now = datetime.now(UTC)
    today = now.astimezone(LONDON).date()
    cache = json.loads(CACHE_PATH.read_text()) if CACHE_PATH.exists() else {}

    current: list[dict] = []
    for label, source, minimum in (("AEW", aew_events, 3), ("WWE", wwe_events, 5)):
        print(f"Fetching {label}...")
        evs = source()
        print(f"  {len(evs)} events")
        if len(evs) < minimum:
            print(f"ERROR: only {len(evs)} {label} events found; keeping the old calendar.", file=sys.stderr)
            return 1
        current += evs
    current += generated_weekly(today)

    excluded = [w.lower() for w in CONFIG.get("exclude_names", [])]
    current = [e for e in current if e["kind"] in CONFIG["include_kinds"]
               and not any(w in e["name"].lower() for w in excluded)
               and datetime.fromisoformat(e["start"]) > now - timedelta(days=1)]

    for e in current:
        e["first_seen"] = cache.get(e["uid"], {}).get("first_seen", today.isoformat())
    listed = {e["uid"] for e in current}
    # Keep recent past events so they don't vanish; future events no longer listed count as cancelled.
    cutoff = now - timedelta(days=CONFIG["keep_past_days"])
    kept = {uid: ev for uid, ev in cache.items()
            if uid not in listed and cutoff <= datetime.fromisoformat(ev["start"]) < now}
    events = {**kept, **{e["uid"]: e for e in current}}

    OUT_DIR.mkdir(exist_ok=True)
    write_ics(OUT_DIR / "wrestling.ics", "Wrestling: WWE + AEW", list(events.values()))
    for promo in ("WWE", "AEW"):
        write_ics(OUT_DIR / f"{promo.lower()}.ics", promo, [e for e in events.values() if e["promotion"] == promo])

    CACHE_PATH.parent.mkdir(exist_ok=True)
    CACHE_PATH.write_text(json.dumps(dict(sorted(events.items())), indent=1, ensure_ascii=False) + "\n")
    print(f"Wrote {len(events)} events")
    return 0


if __name__ == "__main__":
    sys.exit(main())
