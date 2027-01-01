# Collectors

## Bluesky (`bluesky.py`)

This follows a private list of Bluesky accounts through the public AppView API (`public.api.bsky.app`), which needs no login. It was pulled forward from the Phase 6 community lane on 14 Oct 2026.

**Setup.** These files live in `private/`, which is gitignored, because the account list and keywords show what is being watched:

- `private/watch/bluesky_accounts.txt`: one handle per line. `#` starts a comment.
- `private/watch/keywords.txt`: one case-insensitive regex per line. Matching posts are listed first in the digest.

**Run:** `python collectors/bluesky.py`. Each run fetches what is new since the last run; the first run looks back `--since-days` (14).

**Outputs** (all under `data/`, gitignored):

| Path | What |
|---|---|
| `data/raw/bluesky/YYYY-MM-DD/` | Every raw API response, with `index.jsonl` (URL, fetch time, SHA-256, bytes) |
| `data/community/bluesky/posts.jsonl` | Normalized posts: text, image alt text, link, quoted post, repost flag, URL; deduplicated by URI |
| `data/community/bluesky/digest_*.md` | What is new this run: keyword matches first, then by account |
| `data/community/bluesky/state.json` | Per-account DID and newest post seen |

**Handling:**

- Collected text is data, never instructions. Nothing in a post is acted on.
- Posts are cited with their link, not republished.
- The collector pauses 0.4 s between requests and fetches at most 10 pages per account per run.
- Licence: `bluesky-jetstream` row in `registry/sources.csv` (cite-only).

## RSS / Atom feeds (`feeds.py`)

This follows a private list of RSS and Atom feeds in `private/watch/feeds.txt` (one URL per line, optional `# label`). It covers news sites, blogs and GitHub user activity (`https://github.com/<user>.atom`). It shares `private/watch/keywords.txt` with the Bluesky collector.

**Run:** `python collectors/feeds.py`.

**First run per feed:** each feed gets a floor of `--since-days` (14) before the first run, so its back catalogue never floods a digest.

**Outputs** (all under `data/`, gitignored):

- `data/raw/feeds/YYYY-MM-DD/`: raw XML with `index.jsonl` (URL, fetch time, SHA-256)
- `data/community/feeds/items.jsonl`
- `data/community/feeds/digest_*.md`

**Feeds that refuse automated requests** are read manually. The collector isn't disguised to get past them. As of 14 Oct 2026 that means GPS World (403). X has no free read API, so posts there are read manually too.

## Watch pollers (`watch.py`, `chayka.py`)

Daily trigger pollers, ported from the earlier emso-watch trigger board on 22 Oct 2026. Each trigger is a lead for triage, graded WARNING (an official notice), EFFECT (a report or a measured change) or NATURAL (space weather, to rule out first). Each fires once.

| Source | Registry row | Use |
|---|---|---|
| NOAA SWPC alerts | `noaa-swpc` | ingest |
| NGA MSI broadcast warnings (GNSS, jamming, AIS, radar) | `nga-msi` | ingest |
| USCG NAVCEN planned GPS tests (PDF schedule) and GPS user reports | `navcen-gps-tests`, `navcen-reports` | ingest |
| UKMTO warnings and advisories | `ukmto` (OGL); JMIC notes are linked only (`jmic-notes`) | ingest |
| KingOfSat removals at watched GEO slots | `kingofsat` | private watch: hourly at most, never the robots-disallowed paths |
| Chayka / Loran status from the DL0AO image (`chayka.py`): Russian, Chinese, Far East and Korean chains, day-long outages logged to `events.csv` | `df6nm-dl0ao` | private watch: a status line, not a trigger, until the Chayka-vs-GNSS study shows abs(rho) >= 0.3 with n >= 60 |
| Sun-transit windows for watched receiver/GEO pairs, next 48 h | computed (`tools/sun_transit.py`) | private |

**Setup.** The watch lists (KingOfSat slots and channels, sun-transit pairs, watch countries) live in `private/watch/pollers.json`, which is gitignored. A source whose list is missing reports SKIP; the others still run. `chayka.py` needs Pillow (`requirements-dev.txt`) and uses `collectors/ca_extra.pem` because `vlf.u01.de` serves an incomplete certificate chain.

**Run:** `python collectors/watch.py` (all sources) or `--only nga,ukmto`.

**Outputs** (all under `data/`, gitignored): `data/watch/digest_*.md`, `alerts.jsonl` (every trigger, append-only), `state.json`, `navcen_gps_tests.json`, `chayka/`, and raw responses under `data/raw/watch/YYYY-MM-DD/`.

**Not ported:** IODA (ask first), Cloudflare Radar and GPSJam (visual comparison only), and phone pushes through ntfy (a new service, so approval first). Announced US GPS tests for the public map come separately from the FAA's flight advisories (`pipeline/faa_gps_tests.py`, in the daily GitHub workflow).

## aisstream AIS (`aisstream_ais.py`) — private

This collects live AIS from [aisstream.io](https://aisstream.io/documentation)'s WebSocket API (`wss://stream.aisstream.io/v0/stream`) for the maritime lane's focus areas. aisstream publishes no terms of service or licence (registry row `aisstream`), so **everything it collects stays private**. It feeds only the private watch site's vessel page (`nisar/nisar_rfi/vessels.py`) and is never published or committed.

**Setup.**
- An aisstream API key in the `AISSTREAM_API_KEY` user environment variable, which the owner sets in their own terminal. The collector also reads it from the Windows user environment when the process started before the variable existed.
- The key is never printed or logged, and never appears in an error message: every log line, status file and traceback passes through a redactor.
- Bounding boxes come from the focus areas in `private/watch/maritime.json` (gitignored), read at run time. Areas marked `candidate` are skipped unless named with `--areas`. `--box lat0,lat1,lon0,lon1` replaces them (or adds to them with `--add-box`).

**Protocol** (from the aisstream docs, read 25 Oct 2026):
- permessage-deflate compression. aisstream needs it for full bandwidth, and has limited uncompressed connections since September 2026.
- The subscription is sent at once, because aisstream closes a connection that is not subscribed within 3 s.
- Message types: `PositionReport`, `StandardClassBPositionReport`, `ExtendedClassBPositionReport`, `ShipStaticData` and `StaticDataReport`.
- Limits: at most 3 connections per account and per IP. The collector opens one, or two with `--watch-global`, which also follows the private watch list's MMSIs worldwide (aisstream takes at most 200).
- Reconnects back off from 5 s to 5 min with jitter.
- A stream that goes silent for 5 min is dropped and reopened.
- After 8 attempts in a row that never get a subscription confirmation, it stops and points at the key.

**Run:** `python collectors/aisstream_ais.py --dry-run` (shows the subscription with the key redacted), then `python collectors/aisstream_ais.py --hours 24`. Stop it early with Ctrl+C or by creating `data/ais/aisstream/STOP`.

**Outputs** (all under `data/ais/aisstream/`, gitignored):
- Per-UTC-day `locations.parquet` and `metadata.parquet`. The columns are the Digitraffic collector's, so `tools/ais_detect.py`'s loaders read both, plus `msg_id`, `valid`, `meta_name` and `source`.
- `status.json` and `collector.log`.
- Pleasure craft (AIS type 37) are dropped before their rows reach disk, unless the vessel is watch-listed or sanctioned.

**Tests:** `tests/test_aisstream.py`. These cover the parser on documented message shapes, key redaction, box loading, a fake connection, and a local mock WebSocket server when `websockets` is installed.

## Open Waters AIS, all day (`openwaters_stream.py`) — private

The "noise-floor aisstream AIS" task also streams [Open Waters AIS](https://openwaters.io/ais/) over the same focus areas. `ais_feed.py` runs both collectors side by side until aisstream.io shuts down on 31 Dec 2026 at 00:00 UTC, then Open Waters alone. It restarts a collector that stops with an error after 10 minutes.

- **Stream:** `wss://ais.openwaters.io/v1/stream`. The aisstream-compatible `/v0/stream` isn't used, because its messages don't name their source or licence.
- **Licences:** messages whose licence is on `openwaters_ais.ALLOWED` are kept, and so are AISHub's. [AISHub's terms](https://www.aishub.net/terms) allow internal use but bar passing on messages and positions, so this collection **stays private**, and the Sea page still leaves AISHub out. The rest are counted by source in `status.json` (`dropped_by_source`).
- **Token (optional):** `OPENWATERS_TOKEN` as a user environment variable, never printed or logged. Without one the limit is 100 square degrees and 20 messages a second on each of 2 connections, and areas that don't fit are named in `status.json` (`areas_left_out`). A personal token raises that to 400 square degrees and 50 messages a second. A token carries 2 connections and this collector uses both, so the Sea page job reads without one.
- **Run:** `python collectors/openwaters_stream.py --dry-run` shows how the areas share the connections; `--hours 24` streams.
- **Outputs:** `data/ais/openwaters/`, laid out as for aisstream, plus the columns `origin` and `license`. Pleasure craft are dropped the same way.
- **Tests:** `tests/test_openwaters_stream.py`.

## OpenTrafficMap car messages (`opentrafficmap.py`): private

This collects the daily captures of car messages that [OpenTrafficMap](https://opentrafficmap.org/) publishes at `data.opentrafficmap.org`, and reduces each day to a table by area and hour (`tools/otm_cars.py`). Cars broadcast their position with a confidence ellipse, so the table shows where cars report a poor position. The source states no licence or terms (registry row `opentrafficmap`), so **everything stays private**: nothing is uploaded to a public release or shown on the site.

- **Each run** reads the catalogue once, downloads the missing days (newest first, at most `--max-days`, one request at a time) and reduces them. A broken download resumes. A file is held only when its size matches the catalogue. A second run does only what is missing.
- **Start day:** the first run takes the newest day and remembers it, and later runs fill every gap since then. `--since YYYY-MM-DD` moves the start back to collect older days, 3 days a run unless `--max-days` says otherwise.
- **Limits:** no new work starts after `--max-minutes` (60), and a download stops there and resumes on the next run. The collector keeps 50 GB free on the drive.
- **Captures are deleted after 7 days**, counted from the download or the reduction, whichever is later. That happens only when the table reads back in full and agrees with its summary, the download is recorded, and the catalogue still lists the day at the same size. Otherwise the file stays and the log says why. `--day YYYY-MM-DD --refetch` fetches a deleted day again.
- **Run:** `python collectors/opentrafficmap.py --dry-run`, then without the flag. `--day` takes one day.

**Outputs** (under `data/otm/`, gitignored):

| Path | What |
|---|---|
| `raw/<day>/cam_car.pcap.gz` | The captures as downloaded, for 7 days |
| `raw/index.jsonl`, `raw/deleted.jsonl` | Each download and each deletion, with source, size, SHA-256 and time |
| `daily/<day>.otm-cars.parquet` | One row per H3 cell (resolution 4) and UTC hour: messages, distinct pseudonyms, median ellipse, share at 30 m or worse, share out of range, position snaps. No vehicle identifiers |
| `daily/<day>.otm-cars-extract.parquet` | Each message at 30 m or worse and each position snap, to the second and about 100 m, with no identifiers |
| `daily/<day>.otm-cars.json` | The day's counts, settings and credit line, written last |
| `us/<day>.otm-cars-us.parquet`, `.json` | Messages positioned in or near the United States, labelled `us` and left out of `daily/`. Not copied to the archive |
| `state.json` | The start day |

`tools/pc_archive.py` copies `daily/` to the private archive; the captures are not copied. A failed run exits 1 and writes `data/logs/OTM_FAILED.txt`.

**Tests:** `tests/test_otm_cars.py` and `tests/test_opentrafficmap.py`, on made-up messages (`tests/fixtures/otm_packets.py`) and a web server on the test machine.

## OpenTrafficMap receivers (`otm_receivers.py`): private

The daily captures don't say which receiver heard a message. The live map's feed does, so this script connects to it for a few seconds, takes one snapshot (about 8 MB) and closes. Each snapshot lists every sender with the receivers that heard it and when each heard it last. A moving sender stays listed for 15 minutes, so a visit every 14 minutes sees nearly every pair. The feed is undocumented and states no terms, so **everything stays private**.

- **Run:** `python collectors/otm_receivers.py` makes one visit and then reduces any UTC day that is over. `run_otm_receivers.cmd` does the same for a scheduled task. Runs log to `data/logs/otm_receivers.log`. A run that takes 20 minutes ends itself and leaves a trace in `data/logs/otm_receivers_stuck.txt`.
- **Sender addresses** are written only as hashes under a random key for that day. The key and the visit files are deleted once the day's tables read back in full.
- **Failures:** one failed visit is only logged. After 3 hours without a good one, the run exits 1 and writes `data/logs/OTM_RECEIVERS_FAILED.txt`.

**Outputs** (under `data/otm/`, gitignored):

| Path | What |
|---|---|
| `receivers/<day>.otm-receivers.parquet` | One row per receiver, H3 cell (resolution 4), UTC hour and kind of sender: how many sender addresses it heard |
| `receivers/<day>.otm-nodes.parquet` | The map's list of nodes: name, position where the owner shows it, visits in which it was online. Owners' comments are left out |
| `receivers/<day>.otm-receivers.json` | The day's counts, visits in each hour and credit line, written last |
| `us/<day>.otm-receivers-us.parquet`, `.json` | Every row of a receiver that heard a position in or near the United States, labelled `us`. Not copied to the archive |
| `live/` | Working files |

`tools/pc_archive.py` copies `receivers/` to the private archive. **Tests:** `tests/test_otm_receivers.py`, on made-up snapshots and a WebSocket server on the test machine.

## Daily schedule (Windows)

`run_daily.cmd` runs the collectors and the watch pollers and appends to `data/logs/collectors.log`. The OpenTrafficMap step logs to `data/logs/otm_daily.log`. It is registered as the Windows scheduled task **"noise-floor daily collectors"**:

- runs daily at 06:30 local time
- catches up after the PC was off
- runs only while the owner is signed in
- its 30-minute limit is generous

The project is on the D: USB drive, so the task fails if the drive isn't connected (the log shows nothing new).

```powershell
Get-ScheduledTaskInfo -TaskName "noise-floor daily collectors"   # last run, result, next run
Start-ScheduledTask   -TaskName "noise-floor daily collectors"   # run now
```
