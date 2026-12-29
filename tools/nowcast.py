#!/usr/bin/env python3
"""nowcast.py: a provisional same-day GPS interference reading from adsb.lol's live API (ODbL 1.0).

The daily files wait for adsb.lol's archive of the whole UTC day, posted the next morning. This reads the live API
instead, for the areas where GPS interference has been seen lately, and gives the same measure as the daily: the
share of aircraft with severe GPS error (NACp below 8: the aircraft reports its position could be off by 93 m or
more) in an H3 res-2 region, against that region's usual level. Every file it writes is provisional: the daily
file for the same UTC day replaces it once published. Method and its limits: docs/validation/nowcast.md.

Steps:
  1. Usual level: each region's severe share in each UTC hour on the published days before (the daily's
     region_hourly table, pnt-data-YYYY-MM, distinct aircraft per region-hour, live measure). The usual level for a
     window is the median of the region's share in the same UTC hour over up to 30 days, from 7 or more days with
     MIN_AIRCRAFT or more aircraft in that hour (tools/board.py usual()).
  2. Where to look: regions with interference hours on those days (an hour with MIN_AIRCRAFT+ aircraft and a severe
     share of INTERFERENCE_PCT or more), most interference hours first, covered greedily by circles of up to
     250 NM (the API's limit) until --circles is reached. The choice comes from published data only.
  3. Snapshots: --passes reads of every circle, --gap seconds apart. Each aircraft is kept as the daily keeps a
     report (ADS-B version 2, type adsb_icao, ICAO address, barometric altitude 1,000 ft or more, NACp and NIC
     present) when its position is at most MAX_POS_AGE_S seconds old. An aircraft is severe in a region when half
     or more of its kept reports there have NACp below 8 (pnt_daily.is_bad).
  4. Post-exposure, as near the daily's rule as one snapshot allows: a severe aircraft whose readsb GNSS-loss
     marker (gpsOkLat/gpsOkLon, where its GNSS position was last good) lies POST_MIN_KM or more away, in a region
     where its peers are mostly good (2+ other aircraft, under 25% of them severe), is counted apart as
     post-exposure and left out of the live share, as the daily leaves such aircraft out of bad_nacp_live.
  5. Level: "above" or "below" its usual level when the share differs from it by 5 points or more, else "near";
     regions under 5% both now and usually get no level (tools/board.py brief()).

The window is named by its first and last snapshot in UTC; the usual level uses the UTC hour holding the window's
midpoint. Requests: circles x passes, --pace seconds apart; the keyless API allows 500 requests a day per IP address
and limits short bursts, so a 429 is waited out once (Retry-After up to MAX_WAIT_S) and the run stops at a second
one or at --max-requests. With ADSBLOL_API_KEY set the key is sent as x-api-key.

  python tools/nowcast.py run --out data/nowcast [--circles 30] [--passes 2] [--gap 300]
  python tools/nowcast.py run --snapshots FILE --out DIR    # rebuild from saved snapshots, no API calls
  python tools/nowcast.py summary DIR                        # Markdown table of the newest reading in DIR
  python tools/nowcast.py check NOWCAST.json [CACHE_DIR]    # once the day is published: nowcast against the daily
Needs h3 and pyarrow.
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import h3  # noqa: E402

CONTRACT = "nf-nowcast/0.1"
METHOD = "docs/validation/nowcast.md"
API = "https://api.adsb.lol"
RELEASE = "https://github.com/metacog-osint/noise-floor/releases/download/pnt-data-{month}/{day}.region_hourly.parquet"
USER_AGENT = "noisefloor-nowcast/0.1 (+https://noisefloor.theintelligence.company/methods)"
ATTRIBUTION = "Contains data from adsb.lol (live API), ODbL 1.0"

RES = 2
RADIUS_NM = 250                 # the API's largest circle
RADIUS_KM = RADIUS_NM * 1.852
REGION_SPAN_KM = 160            # a res-2 region reaches about this far from its centre
USUAL_DAYS, USUAL_MIN = 30, 7   # tools/board.py usual()
MIN_AIRCRAFT = 10               # aircraft in a region-hour (daily) or a region-window (nowcast) before a share counts
INTERFERENCE_PCT = 10.0         # a region-hour with this severe share or more is an interference hour (circle choice)
LEVEL_PTS = 5.0                 # above / below its usual level (tools/board.py brief())
SMALL_PCT = 5.0                 # under this both now and usually: no level
NACP_BAD = 8                    # pnt_daily.NACP_BAD
MIN_ALT_FT = 1000               # pnt_daily.MIN_ALT_FT
MAX_POS_AGE_S = 30              # pnt_daily.SAMPLE_S: a report the daily could have sampled
POST_MIN_KM = 300.0             # pnt_daily.POST_MIN_KM
PEER_MIN, PEER_BAD_MAX = 2, 0.25  # pnt_daily.PEER_MIN, PEER_BAD_MAX
DEFAULT_CIRCLES, DEFAULT_PASSES, DEFAULT_GAP_S = 30, 2, 300
DEFAULT_MAX_REQUESTS = 120
DEFAULT_PACE_S = 5.0            # seconds between requests: 12 a minute
MAX_WAIT_S = 120                # longest Retry-After waited out


def km(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 12742 * math.asin(min(1.0, math.sqrt(x)))


def iso(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def hhmm(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%H:%M")


def long_day(day):
    d = dt.date.fromisoformat(day)
    return f"{d.day} {d.strftime('%b %Y')}"


# ---------------------------------------------------------------- usual level from the published days


def baseline_days(day, n=USUAL_DAYS):
    d = dt.date.fromisoformat(day)
    return [(d - dt.timedelta(days=i)).isoformat() for i in range(n, 0, -1)]


def fetch(url, timeout=60, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def region_hourly(day, cache=None):
    """[(region, hour, aircraft, bad_live_aircraft)] for one published day, or None when the day isn't published."""
    path = os.path.join(cache, f"{day}.region_hourly.parquet") if cache else None
    if path and os.path.exists(path):
        raw = open(path, "rb").read()
    else:
        try:
            raw = fetch(RELEASE.format(month=day[:7], day=day))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        if path:
            os.makedirs(cache, exist_ok=True)
            with open(path, "wb") as f:
                f.write(raw)
    import pyarrow.parquet as pq
    t = pq.read_table(io.BytesIO(raw), columns=["h3", "hour", "aircraft", "bad_live_aircraft"]).to_pydict()
    return list(zip(t["h3"], t["hour"], t["aircraft"], t["bad_live_aircraft"]))


def load_usual(day, cache=None):
    """({(region, hour): [share % per day with MIN_AIRCRAFT+]}, {region: interference hours}, [days read])."""
    shares, hot, read = {}, {}, []
    for d in baseline_days(day):
        rows = region_hourly(d, cache)
        if rows is None:
            continue
        read.append(d)
        for r, hour, n, bad in rows:
            if n < MIN_AIRCRAFT:
                continue
            s = 100.0 * bad / n
            shares.setdefault((r, int(hour)), []).append(s)
            if s >= INTERFERENCE_PCT:
                hot[r] = hot.get(r, 0) + 1
    return shares, hot, read


def usual(values):
    """Median of the region-hour's shares, or None from fewer than USUAL_MIN days."""
    v = values[-USUAL_DAYS:]
    return round(statistics.median(v), 1) if len(v) >= USUAL_MIN else None


def pick_circles(hot, max_circles=DEFAULT_CIRCLES):
    """Circles (lat, lon) over the regions with the most interference hours: each new circle is centred on the
    busiest region not yet inside one (its centre within RADIUS_KM - REGION_SPAN_KM of a circle)."""
    reach = RADIUS_KM - REGION_SPAN_KM
    circles = []
    for r, _ in sorted(hot.items(), key=lambda kv: (-kv[1], kv[0])):
        if len(circles) >= max_circles:
            break
        c = h3.cell_to_latlng(r)
        if any(km(c, x) <= reach for x in circles):
            continue
        circles.append((round(c[0], 3), round(c[1], 3)))
    return circles


def covered(region, circles):
    """A region counts when it lies wholly inside a circle (its centre within RADIUS_KM - REGION_SPAN_KM)."""
    c = h3.cell_to_latlng(region)
    return any(km(c, x) <= RADIUS_KM - REGION_SPAN_KM for x in circles)


# ---------------------------------------------------------------- live snapshots


class QuotaStop(Exception):
    def __init__(self, msg, retry_after=None):
        super().__init__(msg)
        self.retry_after = retry_after


def read_circle(lat, lon, key=None, timeout=30):
    """One /v2/point read: {"now": ms, "ac": [...]}. A 429 stops the run (QuotaStop), with the Retry-After header.
    A refused key ends the run with an error, so an expired key is not mistaken for quiet circles."""
    url = f"{API}/v2/point/{lat}/{lon}/{RADIUS_NM}"
    try:
        raw = fetch(url, timeout=timeout, headers={"x-api-key": key} if key else None)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            ra = e.headers.get("Retry-After")
            raise QuotaStop(f"429 from the API; Retry-After {ra}", float(ra) if ra and ra.isdigit() else None)
        if key and e.code in (401, 403):
            raise SystemExit(f"nowcast: the API refused ADSBLOL_API_KEY ({e.code}). The key may have expired: an anonymous key lasts "
                             "30 days. Get a new one at https://www.adsb.lol/mmb and set the secret again.")
        raise
    d = json.loads(raw)
    return {"now": d.get("now"), "ac": d.get("ac") or []}


def take_snapshots(circles, passes, gap, max_requests, key=None, log=print, pace=DEFAULT_PACE_S, sleep=time.sleep):
    """[{"t": unix seconds, "circle": [lat, lon], "now": ms, "ac": [...]}]. Requests go out `pace` seconds apart (the
    API also limits short bursts). A 429 with a Retry-After of MAX_WAIT_S or less is waited out once; a second 429
    in a row, or a longer wait, stops the run, as does max_requests."""
    out, used, stop = [], 0, None
    salt = os.urandom(16)
    for p in range(passes):
        if p:
            sleep(gap)
        for la, lo in circles:
            if used >= max_requests:
                stop = f"stopped at --max-requests {max_requests}"
                break
            if used:
                sleep(pace)
            r, waited = None, False
            while True:
                used += 1
                try:
                    r = read_circle(la, lo, key)
                    break
                except QuotaStop as e:
                    if waited or e.retry_after is None or e.retry_after > MAX_WAIT_S or used >= max_requests:
                        stop = str(e)
                        break
                    log(f"  {e}: waiting")
                    sleep(e.retry_after + 1)
                    waited = True
                except (urllib.error.URLError, TimeoutError, ValueError) as e:
                    log(f"  circle {la},{lo}: {e}")
                    break
            if stop:
                break
            if r is not None:
                out.append({"t": time.time(), "pass": p, "circle": [la, lo], "now": r["now"],
                            "ac": [slim(x, salt) for x in r["ac"]]})
        if stop:
            break
    return out, used, stop


KEEP_FIELDS = ("type", "version", "alt_baro", "nac_p", "nic", "lat", "lon", "seen_pos", "gpsOkLat", "gpsOkLon")


def slim(a, salt):
    """The fields this tool reads, with the ICAO address replaced by a hash salted per run: snapshots kept on disk
    carry no aircraft identifiers (no address, callsign or registration), and one run's hashes don't match
    another's. A non-ICAO address keeps its "~" mark, which kept() needs."""
    hexid = a.get("hex") or "~"
    tag = hashlib.sha256(salt + hexid.encode()).hexdigest()[:12]
    return {"hex": ("~" if hexid.startswith("~") else "") + tag, **{k: a[k] for k in KEEP_FIELDS if k in a}}


def kept(a):
    """The daily's report filter, for one live aircraft: (lat, lon, severe, gps_ok_at) or None."""
    hexid = a.get("hex") or "~"
    if hexid.startswith("~") or a.get("type") != "adsb_icao" or a.get("version") != 2:
        return None
    alt = a.get("alt_baro")
    if not isinstance(alt, (int, float)) or alt < MIN_ALT_FT:
        return None
    if a.get("nac_p") is None or a.get("nic") is None or a.get("lat") is None or a.get("lon") is None:
        return None
    if (a.get("seen_pos") if a.get("seen_pos") is not None else 1e9) > MAX_POS_AGE_S:
        return None
    ok = (a["gpsOkLat"], a["gpsOkLon"]) if a.get("gpsOkLat") is not None and a.get("gpsOkLon") is not None else None
    return a["lat"], a["lon"], a["nac_p"] < NACP_BAD, ok


def tally(snaps):
    """{region: {"aircraft", "severe", "post_exposure"}} over every snapshot, each aircraft counted once per region.

    Reports: one per aircraft per pass (overlapping circles in one pass give the same aircraft twice; the first is
    kept). An aircraft is severe in a region when half or more of its reports there are severe. Post-exposure: see
    the module docstring, step 4."""
    reports = {}                 # (hex, region) -> [reports, severe, far from its last good GNSS position]
    seen = set()
    for s in snaps:
        for a in s["ac"]:
            k = kept(a)
            if k is None or (a["hex"], s["pass"]) in seen:
                continue
            seen.add((a["hex"], s["pass"]))
            la, lo, bad, ok = k
            r = h3.latlng_to_cell(la, lo, RES)
            x = reports.setdefault((a["hex"], r), [0, 0, False])
            x[0] += 1
            x[1] += bad
            x[2] = x[2] or (bad and ok is not None and km((la, lo), ok) >= POST_MIN_KM)
    per = {}
    for (hexid, r), (n, bad, far) in reports.items():
        per.setdefault(r, []).append((bad * 2 >= n, far))
    out = {}
    for r, acs in per.items():
        severe = sum(b for b, _ in acs)
        post = 0
        for b, far in acs:
            if not (b and far):
                continue
            peers = len(acs) - 1
            peers_bad = severe - 1
            if peers >= PEER_MIN and peers_bad < PEER_BAD_MAX * peers:
                post += 1
        out[r] = {"aircraft": len(acs), "severe": severe - post, "post_exposure": post}
    return out


# ---------------------------------------------------------------- the reading


def level(share, usual_pct):
    if share is None or usual_pct is None or max(share, usual_pct) < SMALL_PCT:
        return None
    d = share - usual_pct
    return "above" if d >= LEVEL_PTS else "below" if d <= -LEVEL_PTS else "near"


def namer(site):
    """Region -> {"label", "label_where"} from the site's places (tools/board.py Places), or a plain fallback."""
    try:
        from board import Places
        pl = Places(site)

        def name(r):
            la, lo = h3.cell_to_latlng(r)
            return pl.label(la, lo, [r])
        return name
    except Exception:
        return lambda r: {"label": None, "label_where": None}


def build(snaps, circles, shares, read, day, used, stop, site=None):
    if not snaps:
        raise SystemExit("no snapshots: nothing to build")
    t0, t1 = min(s["t"] for s in snaps), max(s["t"] for s in snaps)
    mid = (t0 + t1) / 2
    hour = dt.datetime.fromtimestamp(mid, dt.timezone.utc).hour
    name = namer(site) if site else (lambda r: {"label": None, "label_where": None})
    rows = []
    for r, c in tally(snaps).items():
        if not covered(r, circles):
            continue
        share = round(100.0 * c["severe"] / c["aircraft"], 1) if c["aircraft"] >= MIN_AIRCRAFT else None
        vals = shares.get((r, hour), [])
        u = usual(vals)
        la, lo = h3.cell_to_latlng(r)
        lv = level(share, u)
        rows.append({"region": r, "lat": round(la, 2), "lon": round(lo, 2), **name(r), **c, "share_pct": share,
                     "usual_pct": u, "usual_days": len(vals[-USUAL_DAYS:]),
                     "change_pts": None if share is None or u is None else round(share - u, 1), "level": lv})
    rows.sort(key=lambda x: (-(x["share_pct"] or -1), x["region"]))
    window = f"{hhmm(t0)}–{hhmm(t1)} UTC" if hhmm(t0) != hhmm(t1) else f"{hhmm(t0)} UTC"
    return {
        "contract": CONTRACT, "method": METHOD, "provisional": True,
        "day": day, "made_at": iso(time.time()),
        "window": {"start": iso(t0), "end": iso(t1), "usual_hour_utc": hour, "label": window, "passes": 1 + max(s["pass"] for s in snaps)},
        "measure": ("share of aircraft with severe GPS error (NACp below 8: position could be off by 93 m or more) "
                    "in the window, against the region's median share in the same UTC hour over the published days "
                    "before (up to 30, from 7 or more)"),
        "label": (f"Provisional: live snapshots {window} on {long_day(day)}. The daily file for {long_day(day)} "
                  "replaces this reading once it is published."),
        "replaced_by": f"pnt-data-{day[:7]}/{day}.map.json",
        "usual_days": {"first": read[0] if read else None, "last": read[-1] if read else None, "count": len(read)},
        "source": {"name": "adsb.lol live API", "endpoint": "/v2/point", "licence": "ODbL 1.0",
                   "attribution": ATTRIBUTION, "requests": used, "stopped": stop},
        "circles": [{"lat": la, "lon": lo, "radius_nm": RADIUS_NM} for la, lo in circles],
        "counts": {"regions": len(rows), "with_share": sum(r["share_pct"] is not None for r in rows),
                   "above": sum(r["level"] == "above" for r in rows), "near": sum(r["level"] == "near" for r in rows),
                   "below": sum(r["level"] == "below" for r in rows)},
        "regions": rows,
    }


def run(a):
    day = a.day or dt.datetime.now(dt.timezone.utc).date().isoformat()
    shares, hot, read = load_usual(day, a.cache)
    if a.snapshots:
        saved = json.load(open(a.snapshots, encoding="utf-8"))
        snaps, circles, used, stop = saved["snapshots"], [tuple(c) for c in saved["circles"]], saved.get("requests", 0), saved.get("stopped")
        day = saved.get("day", day)
    else:
        circles = pick_circles(hot, a.circles)
        print(f"{len(read)} published days read ({read[0] if read else '-'} to {read[-1] if read else '-'}); "
              f"{len(hot)} regions with interference hours; {len(circles)} circles")
        snaps, used, stop = take_snapshots(circles, a.passes, a.gap, a.max_requests, os.environ.get("ADSBLOL_API_KEY") or None,
                                           pace=a.pace)
        print(f"{used} requests, {len(snaps)} snapshots{'; ' + stop if stop else ''}")
    os.makedirs(a.out, exist_ok=True)
    if not a.snapshots:
        with open(os.path.join(a.out, f"{day}.nowcast-snapshots.json"), "w", encoding="utf-8") as f:
            json.dump({"day": day, "circles": circles, "requests": used, "stopped": stop, "snapshots": snaps,
                       "attribution": ATTRIBUTION}, f, separators=(",", ":"))
    nc = build(snaps, circles, shares, read, day, used, stop, a.site)
    path = os.path.join(a.out, f"{day}.nowcast.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(nc, f, ensure_ascii=False, indent=1)
    print(f"{path}: {nc['counts']}")
    return nc


def check(path, cache=None):
    """Once the day is published: each region's nowcast share against the daily's share in the same UTC hour."""
    nc = json.load(open(path, encoding="utf-8"))
    rows = region_hourly(nc["day"], cache)
    if rows is None:
        raise SystemExit(f"{nc['day']} is not published yet")
    hour = nc["window"]["usual_hour_utc"]
    daily = {r: (n, bad) for r, h, n, bad in rows if h == hour}
    out = []
    for x in nc["regions"]:
        n, bad = daily.get(x["region"], (0, 0))
        d = round(100.0 * bad / n, 1) if n >= MIN_AIRCRAFT else None
        out.append({"region": x["region"], "label": x.get("label"), "nowcast_pct": x["share_pct"], "daily_pct": d,
                    "daily_aircraft": n, "nowcast_aircraft": x["aircraft"],
                    "level_nowcast": x["level"], "level_daily": level(d, x["usual_pct"])})
    both = [o for o in out if o["nowcast_pct"] is not None and o["daily_pct"] is not None]
    agree = sum(o["level_nowcast"] == o["level_daily"] for o in both)
    diffs = sorted(abs(o["nowcast_pct"] - o["daily_pct"]) for o in both)
    return {"day": nc["day"], "hour_utc": hour, "regions_compared": len(both), "same_level": agree,
            "median_abs_diff_pts": round(statistics.median(diffs), 1) if diffs else None, "rows": out}


def summary(folder):
    """Markdown for the run's job summary: the newest reading in the folder."""
    files = sorted(f for f in os.listdir(folder) if f.endswith(".nowcast.json")) if os.path.isdir(folder) else []
    if not files:
        return "No nowcast was written.\n"
    nc = json.load(open(os.path.join(folder, files[-1]), encoding="utf-8"))
    src, u = nc["source"], nc["usual_days"]
    out = [f"### Nowcast, {long_day(nc['day'])} (provisional)", "", nc["label"], "",
           f"{src['requests']} requests to the {src['name']}, {len(nc['circles'])} circles"
           + (f"; {src['stopped']}" if src.get("stopped") else "") + f". Usual level from {u['count']} published days"
           + (f" ({u['first']} to {u['last']})" if u["count"] else "") + f", hour {nc['window']['usual_hour_utc']:02d} UTC.",
           "", "| Region | Aircraft | Severe | Share % | Usual % | Level |", "|---|---:|---:|---:|---:|---|"]
    for r in [x for x in nc["regions"] if x["share_pct"] is not None][:40]:
        fmt = lambda v: "" if v is None else v  # noqa: E731
        out.append(f"| {r.get('label') or r['region']} | {r['aircraft']} | {r['severe']} | {r['share_pct']} | "
                   f"{fmt(r['usual_pct'])} | {fmt(r['level'])} |")
    out += ["", src["attribution"] + "."]
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out", default="data/nowcast")
    r.add_argument("--day", help="UTC day the snapshots belong to (default: today UTC)")
    r.add_argument("--circles", type=int, default=DEFAULT_CIRCLES)
    r.add_argument("--passes", type=int, default=DEFAULT_PASSES)
    r.add_argument("--gap", type=float, default=DEFAULT_GAP_S, help="seconds between passes")
    r.add_argument("--max-requests", type=int, default=DEFAULT_MAX_REQUESTS)
    r.add_argument("--pace", type=float, default=DEFAULT_PACE_S, help="seconds between requests")
    r.add_argument("--cache", default="data/nowcast/cache", help="published region_hourly files")
    r.add_argument("--site", default=os.path.join(os.path.dirname(HERE), "site"), help="site folder (place names)")
    r.add_argument("--snapshots", help="build from a saved <day>.nowcast-snapshots.json, with no API calls")
    m = sub.add_parser("summary")
    m.add_argument("folder")
    c = sub.add_parser("check")
    c.add_argument("nowcast")
    c.add_argument("cache", nargs="?", default="data/nowcast/cache")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        run(a)
    elif a.cmd == "summary":
        sys.stdout.write(summary(a.folder))
    else:
        print(json.dumps(check(a.nowcast, a.cache), indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
