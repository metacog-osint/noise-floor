#!/usr/bin/env python3
"""sea_job.py: one capture window of the Sea page: about 10 minutes of every open AIS feed, the interference
detector (tools/sea_ais.py), and the window added to the day file <day>.sea.json on release sea-data-YYYY-MM.

Runs hourly from .github/workflows/sea.yml, and by hand:
    python tools/sea_job.py --minutes 10                 # capture, detect, print the summary (nothing uploaded)
    python tools/sea_job.py --minutes 10 --publish       # ... and add the window to the release (needs gh)
    python tools/sea_job.py --cap data/sea/cap/X --publish   # detect on an earlier capture folder

Feeds run side by side as separate processes, each skipped when its credentials are missing:
  digitraffic   collectors/digitraffic_ais.py (MQTT, no account)
  barentswatch  collectors/barentswatch_ais.py stream --full (BARENTSWATCH_CLIENT_ID / _SECRET)
  kystverket    collectors/kystverket_ais.py (TCP, no account)
  openwaters    collectors/openwaters_ais.py (WebSocket, no token)
  aisstream     collectors/aisstream_ais.py --global (AISSTREAM_API_KEY; the service shuts down 31 Dec 2026 UTC,
                and from sea_ais.CLOSED's time the job no longer runs it: its status reads "closed 31 Dec 2026")
Each window keeps every feed's status, so a feed that did not answer shows as such, not as a quiet hour.

Day file: {"day", "version", "windows": [window, ...]} where a window is sea_ais.run()'s record plus start, end,
minutes and nofix. nofix counts the ships whose position reports in Digitraffic's REST polls carry UTC second 62 (dead
reckoning) or 63 (positioning system inoperative), i.e. no GNSS fix, by area (counts only). No vessel identities
anywhere. A window whose start is already in the day file replaces it.
"""
import argparse
import glob
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sea_ais  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.environ.get("GITHUB_REPOSITORY", "metacog-osint/noise-floor")
PY = sys.executable
VERSION = "sea-day/1"
UA = "noisefloor-sea/1.0 (+https://noisefloor.theintelligence.company/sea)"


def iso(t):
    return datetime.fromtimestamp(int(t), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def env(name):
    v = os.environ.get(name)
    if v:
        return v
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return winreg.QueryValueEx(k, name)[0]
    except Exception:
        return None


def commands(cap, minutes, feeds):
    h = f"{minutes / 60:.4f}"
    c = os.path.join(ROOT, "collectors")
    out = {}
    if "digitraffic" in feeds:
        out["digitraffic"] = [PY, os.path.join(c, "digitraffic_ais.py"), "--hours", h, "--flush-min", "2",
                              "--no-snapshot", "--rest-min", "10", "--out", os.path.join(cap, "digitraffic"), "--log", ""]
    if "barentswatch" in feeds:
        if env("BARENTSWATCH_CLIENT_ID") and env("BARENTSWATCH_CLIENT_SECRET"):
            out["barentswatch"] = [PY, os.path.join(c, "barentswatch_ais.py"), "stream", "--hours", h, "--full",
                                   "--out", os.path.join(cap, "barentswatch")]
    if "kystverket" in feeds:
        out["kystverket"] = [PY, os.path.join(c, "kystverket_ais.py"), "--minutes", str(minutes),
                             "--out", os.path.join(cap, "kystverket")]
    if "openwaters" in feeds:
        out["openwaters"] = [PY, os.path.join(c, "openwaters_ais.py"), "--minutes", str(minutes),
                             "--out", os.path.join(cap, "openwaters")]
    if "aisstream" in feeds and env("AISSTREAM_API_KEY"):
        out["aisstream"] = [PY, os.path.join(c, "aisstream_ais.py"), "--hours", h, "--global", "--flush-min", "2",
                            "--out", os.path.join(cap, "aisstream"), "--log", ""]
    return out


NOFIX_AREAS = (                       # docs/validation/sea-baseline.md, "Digitraffic fix-failure flags as an S3 sign"
    ("gulf_of_finland", lambda la, lo: 59 <= la < 61 and lo > 22),   # the Gulf of Finland (not the Gulf of Riga), Russian shore inland
    ("eastern_gulf", lambda la, lo: 59 <= la < 61 and lo >= 26),  # its eastern part, toward St Petersburg
    ("elsewhere", lambda la, lo: not (59 <= la < 61 and lo > 22)),
)


def nofix(cap):
    """Ships whose latest position (any age) carried no GNSS fix (UTC second 62 or 63) in the window's Digitraffic REST
    polls, by area. Counts only: rows, flagged rows (by second), ships and flagged ships, plus the collector's poll attempts and failures
    (rest_tried, rest_failures) so a failed poll can be told from a quiet window. None when the window has no
    polls and no poll was attempted."""
    files = sorted(glob.glob(os.path.join(cap, "digitraffic", "????-??-??", "fixflags*.parquet")))
    tries = {}
    try:
        c = json.load(open(os.path.join(cap, "digitraffic", "status.json"), encoding="utf-8")).get("counts") or {}
        tries = {"rest_tried": c.get("rest_polls", 0) + c.get("rest_failures", 0), "rest_failures": c.get("rest_failures", 0)}
    except (OSError, ValueError, AttributeError):
        pass
    if not files:
        return {"polls": 0, **tries, "areas": {}} if tries.get("rest_failures") else None
    import pyarrow.parquet as pq
    rows = []
    for f in files:
        t = pq.read_table(f, columns=["mmsi", "utc_second", "lat", "lon", "rx_ms"]).to_pydict()
        rows += zip(t["mmsi"], t["utc_second"], t["lat"], t["lon"], t["rx_ms"])
    seen, uniq = set(), []                      # a compacted file and its parts can both be on disk: count a row once
    for r in rows:
        if (r[0], r[4]) not in seen:
            seen.add((r[0], r[4]))
            uniq.append(r)
    rows = uniq
    out = {"polls": len({r[4] for r in rows}), **tries, "areas": {}}
    for name, inside in NOFIX_AREAS:
        sel = [r for r in rows if r[2] is not None and r[3] is not None and inside(r[2], r[3])]
        bad = [r for r in sel if r[1] in (62, 63)]
        out["areas"][name] = {"rows": len(sel), "flagged": len(bad), "s62": sum(r[1] == 62 for r in bad),
                              "s63": sum(r[1] == 63 for r in bad), "ships": len({r[0] for r in sel}),
                              "ships_flagged": len({r[0] for r in bad})}
    return out


def open_feeds(feeds, at):
    """(feeds still running at epoch `at`, {closed feed: {status}})."""
    shut = {f: {"status": sea_ais.CLOSED_LABEL.get(f, "closed")} for f in feeds if sea_ais.is_closed(f, at)}
    return [f for f in feeds if f not in shut], shut


def capture(cap, minutes, feeds, at=None):
    """Run the collectors side by side. Returns {feed: {status}} for the window record."""
    os.makedirs(cap, exist_ok=True)
    feeds, shut = open_feeds(feeds, time.time() if at is None else at)
    cmds = commands(cap, minutes, feeds)
    status = {f: {"status": "not configured (no credentials)"} for f in feeds if f not in cmds} | shut
    procs = {}
    for f, cmd in cmds.items():
        log = open(os.path.join(cap, f"{f}.log"), "w", encoding="utf-8")
        procs[f] = (subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=ROOT), log)
    deadline = time.time() + minutes * 60 + 240
    for f, (p, log) in procs.items():
        try:
            rc = p.wait(timeout=max(5, deadline - time.time()))
        except subprocess.TimeoutExpired:
            p.kill()
            rc = "timeout"
        log.close()
        st = {}
        sp = os.path.join(cap, f, "status.json")
        if os.path.exists(sp):
            try:
                st = json.load(open(sp, encoding="utf-8"))
            except ValueError:
                st = {}
        status[f] = {"status": st.get("status") or ("collector failed" if rc not in (0, None) else ""),
                     "exit": rc}
        if f == "openwaters":
            status[f]["by_source"] = st.get("by_source")
            status[f]["dropped_by_source"] = st.get("dropped_by_source")
            status[f]["areas"] = st.get("areas")
    return status


def asset_url(tag, name):
    return f"https://github.com/{REPO}/releases/download/{tag}/{name}"


class DayUnreadable(RuntimeError):
    """The release's day file exists but couldn't be read, so publishing would overwrite its earlier windows."""


def listed(tag, name):
    """True if the release lists the asset, False if not (or the release doesn't exist), None if gh fails."""
    r = gh("release", "view", tag, "-R", REPO, "--json", "assets", check=False)
    if r.returncode:
        return False if "not found" in (r.stderr or "").lower() else None
    try:
        return any(a.get("name") == name for a in json.loads(r.stdout).get("assets", []))
    except ValueError:
        return None


def get_day(tag, name, tries=3, wait=10, opener=None, lister=None):
    """The release's day file, or None only when it doesn't exist yet (a 404 and the release doesn't list it).
    Any other failure (timeout, 5xx, bad JSON) raises DayUnreadable after `tries` attempts, so publish() never
    starts an empty day over one that holds earlier windows."""
    opener = opener or (lambda: urllib.request.urlopen(
        urllib.request.Request(asset_url(tag, name), headers={"User-Agent": UA}), timeout=60))
    lister = lister or listed
    err = None
    for i in range(tries):
        try:
            with opener() as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                if lister(tag, name) is False:
                    return None
                err = f"404 but the release lists {name} (or the listing failed)"
            else:
                err = f"HTTP {e.code}"
        except Exception as e:                               # timeout, connection reset, truncated or bad JSON
            err = f"{type(e).__name__}: {e}"
        if i + 1 < tries:
            time.sleep(wait)
    raise DayUnreadable(f"{tag}/{name}: {err}; not uploading, so the day's earlier windows stay as they are")


def gh(*args, check=True):
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"gh {' '.join(args[:2])}: {r.stderr.strip()[:300]}")
    return r


def publish(window, folder, upload=True):
    """Add the window to its day file: the release's copy when uploading, else the local copy in `folder`."""
    day = window["start"][:10]
    tag, name = f"sea-data-{day[:7]}", f"{day}.sea.json"
    path = os.path.join(folder, name)
    if upload:
        doc = get_day(tag, name)
    else:
        doc = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None
    doc = doc or {"day": day, "version": VERSION, "windows": []}
    doc["windows"] = sorted([w for w in doc.get("windows", []) if w.get("start") != window["start"]] + [window],
                            key=lambda w: w["start"])
    doc["updated"] = iso(time.time())
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"))
    if not upload:
        return None, path, len(doc["windows"])
    if gh("release", "view", tag, "-R", REPO, "--json", "tagName", check=False).returncode:
        gh("release", "create", tag, "-R", REPO, "--title", f"Sea data {day[:7]}", "--latest=false", "--notes",
           "GNSS interference at sea from open AIS feeds, one file per UTC day (tools/sea_job.py). No vessel "
           "identities. Derived from Digitraffic (CC BY 4.0, Source: Fintraffic / digitraffic.fi), BarentsWatch and "
           "Kystverket (NLOD 2.0, Data delivered by BarentsWatch), Open Waters AIS (ODbL; these derived files are "
           "offered under ODbL 1.0) and aisstream.io. See registry/sources.csv.")
    gh("release", "upload", tag, "-R", REPO, "--clobber", path)
    return tag, name, len(doc["windows"])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--feeds", default=",".join(sea_ais.FEEDS))
    ap.add_argument("--cap", help="detect on this capture folder instead of capturing")
    ap.add_argument("--start", help="with --cap: window start (UTC ISO); default the first position")
    ap.add_argument("--publish", action="store_true", help="add the window to the release")
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "sea"))
    a = ap.parse_args()
    feeds = [f for f in a.feeds.split(",") if f]
    if a.cap:
        cap, status, t0 = a.cap, {}, None
        if a.start:
            t0 = int(datetime.fromisoformat(a.start.replace("Z", "+00:00")).timestamp())
        minutes = a.minutes
    else:
        t0 = int(time.time())
        cap = os.path.join(a.out, "cap", datetime.fromtimestamp(t0, timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        status = capture(cap, a.minutes, feeds, at=t0)
        minutes = round((time.time() - t0) / 60, 1)
    land = sea_ais.Inland()
    rec = sea_ais.run(cap, feeds=feeds, land=land, status=status)
    firsts = [v["first"] for v in rec["sources"].values() if v.get("first")]
    lasts = [v["last"] for v in rec["sources"].values() if v.get("last")]
    start = iso(t0) if t0 else (min(firsts) if firsts else iso(time.time()))
    for f, st in status.items():                               # keep the collectors' own words for feeds with no data
        if f in rec["sources"] and rec["sources"][f].get("status") != "ok":
            rec["sources"][f]["status"] = st.get("status") or rec["sources"][f]["status"]
        for k in ("by_source", "dropped_by_source", "areas"):
            if st.get(k) and f in rec["sources"]:
                rec["sources"][f][k] = st[k]
    window = {"start": start, "end": max(lasts) if lasts else start, "minutes": minutes, **rec}
    if "digitraffic" in feeds:
        try:                                                   # a bad fixflags part loses this field, not the window
            window["nofix"] = nofix(cap)
        except Exception as e:
            window["nofix"], window["nofix_error"] = None, f"{type(e).__name__}: {e}"[:300]
    os.makedirs(os.path.join(a.out, "days"), exist_ok=True)
    print(json.dumps({"start": window["start"], "end": window["end"], "ships": window["ships"],
                      "affected": window["affected"], "position_lost": len(window["position_lost"]),
                      "sources": {k: {x: v.get(x) for x in ("status", "ships", "affected")} for k, v in window["sources"].items()}},
                     indent=1))
    tag, name, n = publish(window, os.path.join(a.out, "days"), upload=a.publish)
    print(f"published {name} on {tag} ({n} windows)" if a.publish else f"day file {name} ({n} windows); not uploaded")


if __name__ == "__main__":
    main()
