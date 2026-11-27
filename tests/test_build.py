"""Offline test against saved copies of the real AEW and WWE pages (27 Nov 2026)."""
import gzip, json, sys
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import build

AEW_HTML = gzip.decompress((HERE / "fixtures/aew-events.html.gz").read_bytes()).decode()
WWE_HTML = gzip.decompress((HERE / "fixtures/wwe-events.html.gz").read_bytes()).decode()
import re as _re
def _snake(d):
    return {_re.sub(r"([A-Z])", lambda m: "_" + m.group(1).lower(), k): v for k, v in d.items() if k != "location"}
API = {"data": [_snake(r) for r in build.parse_aew_page(AEW_HTML)], "meta": {"lastPage": 1}}


def fake_fetch(url, api_ok=True):
    if _re.search(r"api/events/\d+", url):
        raise RuntimeError("no detail endpoint in test")
    if "allelitewrestling.com/api/events" in url:
        if not api_ok:
            raise RuntimeError("api down")
        return json.dumps(API)
    if "allelitewrestling.com/aew-events" in url:
        return AEW_HTML
    if "wwe.com/events" in url:
        return WWE_HTML
    raise AssertionError(url)


class FrozenDT(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc).astimezone(tz)


def run(tmp, api_ok=True):
    build.CACHE_PATH = tmp / "events.json"
    build.OUT_DIR = tmp
    with mock.patch.object(build, "fetch", lambda u: fake_fetch(u, api_ok)), mock.patch.object(build, "datetime", FrozenDT):
        assert build.main() == 0
    return (tmp / "wrestling.ics").read_bytes().decode()


def event(ics, summary):
    for block in ics.split("BEGIN:VEVENT")[1:]:
        if f"SUMMARY:{summary}\r\n" in block:
            return block
    raise AssertionError(f"missing {summary!r}")


tmp = Path("/tmp/wc_test"); tmp.mkdir(exist_ok=True)
for f in tmp.glob("*"): f.unlink()
ics = run(tmp)

# House shows, AAA and ROH are left out by default
for gone in ("Holiday Live Tour", "Road to Royal Rumble", "AAA Live", "Lucha Libre", "ROH"):
    assert gone not in ics, gone
# Weekly TV in the US uses the 8pm ET slot (1am UK)
assert "DTSTART:20261201T010000Z" in event(ics, "WWE Monday Night RAW")
# AEW Dynamite in Laredo: Wed 2 Dec, 8pm ET = 01:00Z Thu
assert "DTSTART:20261203T010000Z" in ics
# Perth PLE: 7:30pm in Perth on 12 Dec = 11:30Z
assert "DTSTART:20261212T113000Z" in event(ics, "WWE Wrestlepalooza: Perth")
# Survivor Series: 4:30pm in Houston (CT) = 22:30Z
assert "DTSTART:20261128T223000Z" in event(ics, "WWE Survivor Series: WarGames")
# RAW in Glasgow: 7:30pm UK on 18 Jan
assert "DTSTART:20270118T193000Z" in ics
# AEW PPV with real UTC time from AEW: Worlds End 6pm CT = 00:00Z
assert "DTSTART:20261220T000000Z" in event(ics, "AEW: Worlds End")
# AEW venues come through even though the API leaves them out
assert "Sames Auto Arena" in ics
# TBA time -> all-day
assert "DTSTART;VALUE=DATE:20270113" in ics
# One-off Friday Dynamite keeps its listed time (3:30pm ET)
assert "DTSTART:20270101T203000Z" in ics
assert "SmackDown x AAA Road to Rey de Reyes" in ics
# Royal Rumble is in
assert "Royal Rumble" in ics
# Generated NXT every Tuesday 8pm ET
assert "DTSTART:20261202T010000Z" in event(ics, "WWE NXT")
assert all(len(l.encode()) <= 75 for l in ics.split("\r\n"))
n = ics.count("BEGIN:VEVENT")
assert 30 < n < 120, n
assert (tmp / "aew.ics").read_bytes().decode().count("BEGIN:VEVENT") >= 8

# Second run is stable (no changes -> no daily commit noise)
before = ics
assert run(tmp) == before
# AEW API down -> falls back to the events page
assert "AEW: Worlds End" in run(tmp, api_ok=False)
print(f"ALL TESTS PASSED ({n} events)")
