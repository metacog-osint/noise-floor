#!/usr/bin/env python3
"""ais_off.py: ships that stopped reporting offshore, for the Sea page: site/data/sea/ais-off.json.

    python3 tools/ais_off.py SITE [FILE_OR_URL]      # deploy-site.yml, after tools/sea_site.py

Reads the file Wake publishes from Global Fishing Watch's API (SOURCE; no token needed) and writes the AIS-off events
with the sea each began in. An AIS-off event is a ship last heard at one place and time and heard again 12 hours or
more later. It is context for the interference on the page, not a measure of it: a transponder switched off, a ship
out of receivers' reach and a jammed receiver all leave the same gap.

No vessel identities: the source file has none, and the event ids and flags in it are left out here.
Licence: CC BY-NC 4.0, credit "Powered by Global Fishing Watch" with a link; both go in the file.
"""
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sea_areas  # noqa: E402

SOURCE = "https://wake.theintelligence.company/data/gfw-gaps.json"
KIND = "wake-gfw-gaps/1"
HEAD = ("source", "url", "attribution", "licence", "read_at", "window")
MAX_BYTES = 20_000_000


def read(src):
    if os.path.exists(src):
        with open(src, encoding="utf-8") as f:
            return json.load(f)
    req = urllib.request.Request(src, headers={"User-Agent": "noisefloor-site-build"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError(f"{src} is over {MAX_BYTES} bytes")
    return json.loads(body)


def build(doc):
    if doc.get("kind") != KIND:
        raise ValueError(f"expected {KIND}, got {doc.get('kind')!r}")
    missing = [k for k in HEAD if not doc.get(k)]
    if missing:
        raise ValueError("no " + ", ".join(missing) + " in the source file")
    events, areas = [], {}
    for g in doc["gaps"]:
        off, on = g["off"], g["on"]
        sea = sea_areas.sea_at(off["lat"], off["lon"])
        name = sea_areas.with_article(sea) if sea else None
        events.append({"t0": g["start"], "t1": g["end"], "hours": g["hours"], "km": g["km"], "type": g["type"],
                       "off": [round(off["lat"], 1), round(off["lon"], 1)],
                       "on": [round(on["lat"], 1), round(on["lon"], 1)], "area": name})
        a = areas.setdefault(name or "other waters", {"events": 0, "fishing": 0, "last_end": ""})
        a["events"] += 1
        a["fishing"] += g["type"] == "fishing"
        a["last_end"] = max(a["last_end"], g["end"])
    events.sort(key=lambda e: e["t1"], reverse=True)
    return {"kind": "nf-ais-off/1", **{k: doc[k] for k in HEAD}, "via": "Wake, The Intelligence Company: " + SOURCE,
            "changes": "Positions rounded to 0.1 degree and named by sea by Noisefloor; event ids and flags left out.",
            "note": ("An AIS-off event is not evidence of GNSS interference. Events last 12 hours or more and begin 50 "
                     "nautical miles or more from shore, so narrow seas such as the Persian Gulf and the Black Sea have "
                     "none, and a ship still silent is not listed."),
            "total": len(events), "fishing": sum(e["type"] == "fishing" for e in events),
            "areas": [{"name": k, **v} for k, v in sorted(areas.items(), key=lambda x: (-x[1]["events"], x[0]))],
            "events": events}


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    out = build(read(sys.argv[2] if len(sys.argv) > 2 else SOURCE))
    path = os.path.join(sys.argv[1], "data", "sea", "ais-off.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"ais_off: {out['total']} events, newest ended {out['window'].get('newest_event_end')}")


if __name__ == "__main__":
    main()
