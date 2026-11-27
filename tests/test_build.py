"""Offline test: fake Cagematch pages -> check the generated calendar."""
import sys, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build

LIST = {
 1: [("22.12.2026","WWE Monday Night RAW #1753","Boston, Massachusetts, USA","1001"),
     ("19.12.2026","WWE Road To Royal Rumble 2027","Hershey, Pennsylvania, USA","1002"),
     ("12.12.2026","WWE Wrestlepalooza: Perth","Perth, Western Australia, Australien","1003"),
     ("09.12.2026","WWE NXT #820","Orlando, Florida, USA","1004")],
 2287: [("09.12.2026","AEW Dynamite #300","Toronto, Ontario, Canada","2001"),
        ("27.12.2026","AEW Worlds End 2026","Atlanta, Georgia, USA","2002")],
}
TYPES = {"1001":"TV-Show","1002":"House Show","1003":"Premium Live Event","1004":"TV-Show","2001":"TV-Show","2002":"Pay Per View"}

def list_html(rows):
    trs = "".join(f'<tr class="TRow1"><td class="TCol">{i}</td><td class="TCol">{d}</td>'
                  f'<td class="TCol"><a href="?id=8&amp;nr=1"><img src="x.gif"></a></td>'
                  f'<td class="TCol"><a href="?id=1&amp;nr={nr}">{n}</a></td><td class="TCol">{loc}</td><td></td><td></td></tr>'
                  for i,(d,n,loc,nr) in enumerate(rows,1))
    return f'<table class="TBase"><tr class="THeaderRow"><td>#</td><td>Date</td><td>Promotion</td><td>Event Name</td><td>Location</td><td>Rating</td><td>Votes</td></tr>{trs}</table>'

def detail_html(nr):
    return (f'<div class="InformationBoxTable"><div class="InformationBoxRow"><div class="InformationBoxTitle">Type:</div>'
            f'<div class="InformationBoxContents">{TYPES[nr]}</div></div><div class="InformationBoxRow">'
            f'<div class="InformationBoxTitle">Arena:</div><div class="InformationBoxContents">Test Arena {nr}</div></div></div>')

def fake_fetch(params):
    m = re.match(r"\?id=8&nr=(\d+)&page=4&s=(\d+)", params)
    if m:
        return list_html(LIST[int(m.group(1))]) if m.group(2) == "0" else "<table></table>"
    return detail_html(re.search(r"nr=(\d+)", params).group(1))

build.fetch = fake_fetch
build.CACHE_PATH = Path("/tmp/wc_test/events.json"); build.OUT_DIR = Path("/tmp/wc_test")
build.CACHE_PATH.unlink(missing_ok=True)
assert build.main() == 0
ics = (build.OUT_DIR / "wrestling.ics").read_bytes().decode()
assert "Road To" not in ics, "house show should be filtered"
assert "SUMMARY:WWE Monday Night RAW\r\n" in ics
assert "DTSTART:20261223T010000Z" in ics, "Raw 8pm ET = 1am UTC next day"
assert "DTSTART;VALUE=DATE:20261212" in ics, "international PLE = all day"
assert "DTSTART:20261210T010000Z" in ics, "Dynamite in Canada timed"
assert "DTSTART;VALUE=DATE:20261227" in ics, "PPV all day"
assert ics.count("BEGIN:VEVENT") == 5
assert all(len(l.encode()) <= 75 for l in ics.split("\r\n"))
assert (build.OUT_DIR / "aew.ics").read_text().count("BEGIN:VEVENT") == 2
# Second run uses the cache: no detail fetches
calls = []
build.fetch = lambda p: (calls.append(p), fake_fetch(p))[1]
assert build.main() == 0
assert not any("id=1&" in c for c in calls), calls
print("ALL TESTS PASSED")
