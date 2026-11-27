#!/usr/bin/env python3
"""Build WWE + AEW calendar feeds (.ics) from Cagematch's upcoming-events lists.

Runs daily in GitHub Actions. Writes:
  docs/wrestling.ics  (everything)
  docs/wwe.ics
  docs/aew.ics
and keeps a cache of event details in data/events.json so Cagematch is only
asked about new events.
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

BASE = "https://www.cagematch.net/"
HEADERS = {
    "User-Agent": "wrestling-calendar/1.0 (personal calendar feed; github.com/Frxsty97/wrestling-calendar)",
    "Accept-Language": "en-GB,en;q=0.8",
}
EASTERN = ZoneInfo("America/New_York")
LONDON = ZoneInfo("Europe/London")
NORTH_AMERICA = {"usa", "canada", "kanada", "united states"}
HOUSE_SHOW_HINTS = ("house show", "road to", "holiday tour", "supershow", " live ", "live event")
DATE_RE = re.compile(r"\b(\d{2})\.(\d{2})\.(\d{4})\b")
EVENT_HREF_RE = re.compile(r"[?&]id=1&(?:amp;)?nr=(\d+)")

_session = requests.Session()
_session.headers.update(HEADERS)
_last_request = 0.0


def fetch(params: str) -> str:
    """Polite GET: at most one request every 2 seconds, 3 attempts."""
    global _last_request
    url = BASE + params
    for attempt in range(3):
        wait = 2.0 - (time.time() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.time()
        try:
            r = _session.get(url, timeout=30)
            if r.status_code == 200:
                r.encoding = r.encoding or "utf-8"
                return r.text
            print(f"  HTTP {r.status_code} for {url}", file=sys.stderr)
            print(f"    headers: {dict(r.headers)}", file=sys.stderr)
            print(f"    history: {[(h.status_code, h.headers.get('Location')) for h in r.history]}", file=sys.stderr)
            print(f"    cookies: {_session.cookies.get_dict()}", file=sys.stderr)
            print(f"    body: {r.text[:600]!r}", file=sys.stderr)
        except requests.RequestException as e:
            print(f"  error for {url}: {e}", file=sys.stderr)
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Could not fetch {url}")


# ---------------------------------------------------------------- parsing

def parse_upcoming(html: str) -> list[dict]:
    """Rows of the promotion 'upcoming events' table: nr, date, name, location."""
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for tr in soup.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) < 3:
            continue
        link = None
        link_idx = None
        for i, td in enumerate(cells):
            a = td.find("a", href=EVENT_HREF_RE)
            if a and a.get_text(strip=True):
                link, link_idx = a, i
                break
        if link is None:
            continue
        m = None
        for td in cells:
            m = DATE_RE.search(td.get_text(" ", strip=True))
            if m:
                break
        if not m:
            continue
        d, mo, y = (int(x) for x in m.groups())
        location = ""
        if link_idx + 1 < len(cells):
            location = cells[link_idx + 1].get_text(" ", strip=True)
        rows.append({
            "nr": EVENT_HREF_RE.search(link["href"]).group(1),
            "date": date(y, mo, d).isoformat(),
            "name": link.get_text(" ", strip=True),
            "location": location,
        })
    return rows


def parse_details(html: str) -> dict:
    """Information box of an event page -> {'Type': ..., 'Arena': ..., ...}."""
    soup = BeautifulSoup(html, "html.parser")
    info = {}
    for row in soup.select(".InformationBoxRow"):
        title = row.select_one(".InformationBoxTitle")
        contents = row.select_one(".InformationBoxContents")
        if title and contents:
            key = title.get_text(" ", strip=True).rstrip(":").strip()
            info[key] = contents.get_text(" ", strip=True)
    if not info:  # fallback if the markup changes
        text = soup.get_text("\n", strip=True)
        for key in ("Type", "Arena", "Location", "TV station/network", "Broadcast type"):
            m = re.search(rf"^{re.escape(key)}:\s*\n?(.+)$", text, re.M)
            if m:
                info[key] = m.group(1).strip()
    return {
        "type": info.get("Type", ""),
        "arena": info.get("Arena", ""),
        "location": info.get("Location", ""),
        "network": info.get("TV station/network", ""),
        "broadcast": info.get("Broadcast type", ""),
    }


# ---------------------------------------------------------------- scraping

def list_promotion(nr: int) -> list[dict]:
    seen, out = set(), []
    for start in range(0, 1000, 100):
        page = parse_upcoming(fetch(f"?id=8&nr={nr}&page=4&s={start}"))
        new = [r for r in page if r["nr"] not in seen]
        if not new:
            break
        for r in new:
            seen.add(r["nr"])
            out.append(r)
        if len(page) < 100:
            break
    return out


def needs_refresh(cached: dict | None, event_date: str, today: date) -> bool:
    if not cached or "details" not in cached:
        return True
    fetched = date.fromisoformat(cached.get("fetched", "2000-01-01"))
    days_until = (date.fromisoformat(event_date) - today).days
    # Re-check events in the next month weekly (arenas/types get confirmed late)
    return 0 <= days_until <= 30 and (today - fetched).days >= 7


# ---------------------------------------------------------------- calendar

def is_house_show(ev: dict) -> bool:
    t = ev["details"].get("type", "")
    if t:
        return t.lower() == "house show"
    name = f" {ev['name'].lower()} "
    return any(h in name for h in HOUSE_SHOW_HINTS)


def wanted(ev: dict) -> bool:
    t = ev["details"].get("type", "")
    if t:
        return t in CONFIG["include_types"]
    return not is_house_show(ev)


def timing(ev: dict):
    """Return (start_utc, end_utc) or None for an all-day event."""
    name = ev["name"]
    for key, o in CONFIG.get("overrides", {}).items():
        if key.startswith("_"):
            continue
        if key.lower() in name.lower():
            start = datetime.strptime(o["start_uk"], "%Y-%m-%d %H:%M").replace(tzinfo=LONDON)
            return start.astimezone(timezone.utc), (start + timedelta(hours=o.get("hours", 3))).astimezone(timezone.utc)

    country = (ev.get("location") or ev["details"].get("location", "")).split(",")[-1].strip().lower()
    if country not in NORTH_AMERICA:
        return None
    etype = ev["details"].get("type", "")
    for rule in CONFIG["default_times"]["rules"]:
        if rule["match"].lower() in name.lower() and etype in ("", rule.get("type", "TV-Show")):
            hh, mm = map(int, rule["start"].split(":"))
            d = date.fromisoformat(ev["date"])
            start = datetime(d.year, d.month, d.day, hh, mm, tzinfo=EASTERN)
            return start.astimezone(timezone.utc), (start + timedelta(hours=rule["hours"])).astimezone(timezone.utc)
    return None


def esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line: str) -> str:
    """Fold to 75 octets per RFC 5545."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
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


def clean_name(name: str) -> str:
    return re.sub(r"\s*#\d+\s*$", "", name).strip()


def vevent(ev: dict) -> list[str]:
    d = ev["details"]
    when = timing(ev)
    episode = re.search(r"#(\d+)\s*$", ev["name"])
    desc = []
    if d.get("type"):
        desc.append(d["type"] + (f" (episode {episode.group(1)})" if episode else ""))
    if d.get("network"):
        desc.append(f"TV: {d['network']}")
    if when is None:
        desc.append("Start time not confirmed - check closer to the date.")
    else:
        desc.append("Start time is the usual slot for this show and may change.")
    desc.append(f"https://www.cagematch.net/?id=1&nr={ev['nr']}")
    location = ", ".join(x for x in (d.get("arena"), ev.get("location") or d.get("location")) if x)

    lines = [
        "BEGIN:VEVENT",
        f"UID:cagematch-{ev['nr']}@wrestling-calendar",
        f"DTSTAMP:{ev['fetched'].replace('-', '')}T000000Z",
        f"SUMMARY:{esc(clean_name(ev['name']))}",
    ]
    if when:
        lines += [f"DTSTART:{when[0]:%Y%m%dT%H%M%SZ}", f"DTEND:{when[1]:%Y%m%dT%H%M%SZ}"]
    else:
        day = date.fromisoformat(ev["date"])
        lines += [f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}",
                  "TRANSP:TRANSPARENT"]
    if location:
        lines.append(f"LOCATION:{esc(location)}")
    lines += [
        f"DESCRIPTION:{esc(chr(10).join(desc))}",
        f"URL:https://www.cagematch.net/?id=1&nr={ev['nr']}",
        f"CATEGORIES:{ev['promotion']}",
        "END:VEVENT",
    ]
    return lines


def write_ics(path: Path, title: str, events: list[dict]) -> None:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Frxsty97//wrestling-calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{esc(title)}",
        "X-WR-TIMEZONE:Europe/London",
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
        "X-PUBLISHED-TTL:PT12H",
    ]
    for ev in sorted(events, key=lambda e: (e["date"], e["name"])):
        lines += vevent(ev)
    lines.append("END:VCALENDAR")
    path.write_text("\r\n".join(fold(l) for l in lines) + "\r\n", encoding="utf-8", newline="")


# ---------------------------------------------------------------- main

def main() -> int:
    today = datetime.now(LONDON).date()
    cache = json.loads(CACHE_PATH.read_text()) if CACHE_PATH.exists() else {}

    listed: dict[str, dict] = {}
    for promo, nr in CONFIG["promotions"].items():
        print(f"Listing {promo}...")
        rows = list_promotion(nr)
        print(f"  {len(rows)} upcoming events")
        if not rows:
            print(f"ERROR: nothing found for {promo}; keeping the old calendar.", file=sys.stderr)
            return 1
        for r in rows:
            r["promotion"] = promo
            listed[r["nr"]] = r

    fetched = 0
    for nr, r in listed.items():
        cached = cache.get(nr)
        if needs_refresh(cached, r["date"], today):
            try:
                r["details"] = parse_details(fetch(f"?id=1&nr={nr}"))
                r["fetched"] = today.isoformat()
                fetched += 1
            except RuntimeError as e:
                print(f"  {e}", file=sys.stderr)
                r["details"] = (cached or {}).get("details", {})
                r["fetched"] = (cached or {}).get("fetched", "2000-01-01")
        else:
            r["details"] = cached["details"]
            r["fetched"] = cached["fetched"]
        cache[nr] = r
    print(f"Fetched details for {fetched} events")

    # Listed events, plus recent past ones kept so they don't vanish from calendars.
    # Future events no longer listed are treated as cancelled and dropped.
    cutoff = today - timedelta(days=CONFIG["keep_past_days"])
    keep = {}
    for nr, ev in cache.items():
        d = date.fromisoformat(ev["date"])
        if nr in listed or (cutoff <= d < today):
            keep[nr] = ev
    cache = keep

    events = [e for e in cache.values() if wanted(e)]
    OUT_DIR.mkdir(exist_ok=True)
    write_ics(OUT_DIR / "wrestling.ics", "Wrestling: WWE + AEW", events)
    for promo in CONFIG["promotions"]:
        write_ics(OUT_DIR / f"{promo.lower()}.ics", promo, [e for e in events if e["promotion"] == promo])

    CACHE_PATH.parent.mkdir(exist_ok=True)
    CACHE_PATH.write_text(json.dumps(dict(sorted(cache.items())), indent=1, ensure_ascii=False) + "\n")
    print(f"Wrote {len(events)} events")
    return 0


if __name__ == "__main__":
    sys.exit(main())
