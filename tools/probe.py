"""One-off: dump the official events pages so the parser can be built offline."""
import base64, gzip, requests
H = {"User-Agent": "wrestling-calendar/1.0 (personal calendar; github.com/Frxsty97/wrestling-calendar)"}
for name, url in [("aew", "https://www.allelitewrestling.com/aew-events"),
                  ("wwe", "https://www.wwe.com/events"),
                  ("wwe1", "https://www.wwe.com/events?page=1")]:
    r = requests.get(url, headers=H, timeout=30)
    blob = base64.b64encode(gzip.compress(r.content)).decode()
    print(f"BEGIN {name} {r.status_code} {len(r.content)}")
    for i in range(0, len(blob), 4000):
        print("B64 " + blob[i:i+4000])
    print(f"END {name}")
