"""One-off: check which schedule sources answer GitHub's servers."""
import json, re, requests
H = {"User-Agent": "wrestling-calendar/1.0 (personal calendar; github.com/Frxsty97/wrestling-calendar)"}
def get(url):
    try:
        r = requests.get(url, headers=H, timeout=30)
        return r.status_code, r.headers.get("Server", ""), r.text
    except Exception as e:
        return "ERR", "", str(e)
def show(name, url, fn=None):
    code, server, body = get(url)
    print(f"\n=== {name}: {code} server={server} len={len(body)}")
    try:
        print(fn(body) if fn else body[:400])
    except Exception as e:
        print("parse error", e, body[:300])
SDB = "https://www.thesportsdb.com/api/v1/json/3/"
show("SDB leagues", SDB + "search_all_leagues.php?s=Fighting",
     lambda b: [(l["idLeague"], l["strLeague"]) for l in json.loads(b)["countries"]])
for lid in ("4563", "4444", "4445", "4446"):
    show(f"SDB next {lid}", SDB + f"eventsnextleague.php?id={lid}",
         lambda b: [(e["strEvent"], e["dateEvent"], e.get("strTimestamp"), e.get("strVenue")) for e in (json.loads(b)["events"] or [])][:20])
show("SDB season AEW 2026", SDB + "eventsseason.php?id=4563&s=2026",
     lambda b: [(e["strEvent"], e["dateEvent"]) for e in (json.loads(b)["events"] or [])][-15:])
WP = "https://en.wikipedia.org/w/api.php?action=parse&format=json&prop=wikitext&page="
for p in ("2026_in_WWE", "2027_in_WWE", "2026_in_All_Elite_Wrestling", "2027_in_All_Elite_Wrestling",
          "List_of_WWE_pay-per-view_and_livestreaming_supercards", "List_of_All_Elite_Wrestling_pay-per-view_events"):
    show(f"WP {p}", WP + p, lambda b: (lambda w: (len(w), [m for m in re.findall(r"==+[^=\n]+==+", w)][:25], w[w.find("pcoming"):w.find("pcoming")+1500] if "pcoming" in w else "no 'upcoming'"))(json.loads(b).get("parse", {}).get("wikitext", {}).get("*", json.loads(b).get("error", ""))))
show("AEW site", "https://www.allelitewrestling.com/aew-events",
     lambda b: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", "", b)))[:1500])
show("WWE site", "https://www.wwe.com/events",
     lambda b: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", "", b)))[:1500])
show("Cagematch EN", "https://www.cagematch.net/en/?id=8&nr=1&page=4", lambda b: b[:200])
