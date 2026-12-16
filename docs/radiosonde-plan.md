# Weather balloons (radiosondes) as a GNSS interference sensor: plan

Written 16 Dec 2026 on request ("what can we do to build this focus and clearly present it in Noisefloor, and other
TIC programs?"). Nothing here is built yet. The only radiosonde row in the registry today is `uwyo-soundings` (lane
`context`, for ducting). Downstream products should get their radiosonde content from this lane's release files, the
same way they read `cygnss-data`, `cosmic2-data` and `sea-data` today, and not collect sondes themselves.

## Why

- **A sonde is a GNSS receiver on a known schedule, on a path that physics fixes.** About 800 upper-air stations launch
  at 00Z and 12Z, and some at 06Z and 18Z. Each sonde climbs at about 5 m/s from the surface to 25–35 km and drifts with
  the wind. Its own telemetry reports a GNSS fix, often with a satellite count. A fix that drops out while the telemetry
  is still heard, or a position that jumps further than the wind allows, needs very little interpretation. That's the
  point of the pitch: when this sensor shows an error, there's little doubt that it is real.
- **It gives the vertical profile that aircraft can't.** ADS-B gives a cruise-altitude picture where aircraft fly. A
  sonde samples every altitude above the same point twice a day. The altitude at which a sonde loses or regains its fix
  bounds the distance to the jammer by radio line of sight. At 10 km the radio horizon is about 400 km, and at 30 km
  about 700 km.
- **It reaches where aircraft are thin or gone.** That includes closed airspace, the days when aircraft *lose* their
  positions (README, the 9 May 2026 southern Baltic), and the night hours when traffic is light.
- **It isn't an aircraft or a ship.** That makes it independent in the sense the two-source rule wants, and its
  lineage is separate from adsb.lol and from AIS.

## What each source can hear

| Source | What it gives | Coverage | Access and terms | Verdict |
|---|---|---|---|---|
| **SondeHub** (amateur receiver network; open API and an archive on AWS) | Every decoded frame: serial, type, time, position, altitude, velocities, satellite count for most types, battery, and per-receiver SNR/RSSI and frequency | Dense in Europe including the Baltic, Australia/NZ, the US and Japan. Thin to absent in most of the Middle East and Africa (to measure, step S0) | To verify: licence, and whether the archive allows anonymous listing (anonymous S3 listing was refused from the cloud session on 16 Dec; the API host isn't on that session's allowlist, while GitHub Actions has open internet) | **Main source for the fix-loss and jump tests** where it has coverage |
| **WMO high-resolution BUFR soundings** (via an open redistributor, to find; UWyo shows some) | One point per second or two: pressure, temperature, humidity, wind and, for GNSS sondes, the position of every level | All reporting stations, Middle East included | To find an open, licensed route (step S3) | **Main source for the Middle East**, the area the EMSO deck covers |
| **Standard TEMP / IGRA2** | Mandatory and significant levels, with winds | Global, decades of history | NOAA open data; host to check from Actions | **Wind-loss proxy:** a GNSS sonde that can't fix can't measure wind, so missing winds mark lost fixes. Good for baselines and for history |
| **RS41 raw GNSS blocks** (per-satellite PRN and signal quality, raw pseudorange and Doppler) | Per-satellite C/N0, close to a direct jamming measure; raw observables for spoofing checks | Only where we or a partner decode the RF ourselves; SondeHub doesn't carry these fields | Own receiver (radiosonde_auto_rx or the rs1729 decoders); local collector like `collectors/ism_local.py` | **Later (step S5):** the strongest signal, but it needs receivers near the areas of interest |
| **Radar-tracked stations** (Russian AVK/Vektor-type, some legacy Chinese) | Positions from ground radar, independent of GNSS | Russia, parts of Central Asia and China | Only through BUFR or TEMP, if the position is carried | **Context only:** a GNSS-free reference where it overlaps |

## Build steps

### S0: Coverage and a known-answer case (decide before building the lane)

- Count the SondeHub flights per day in each pntsa region box (`pntsa/config/pntsa.yaml` regions) and in the Baltic,
  over 30 days. Write it to `docs/validation/radiosonde-coverage.md`.
- Replay the cases the aircraft map already knows, the same way as `docs/validation/`:
  - southern Baltic days with high position loss (Łeba, Legionowo, Kaunas, Harku, Visby and Jokioinen are the
    nearest stations; to confirm which are on SondeHub)
  - the 22 Sep 2026 Bay Area loss (Oakland 12Z)
  - an FAA-announced White Sands test day
  - quiet controls on the same stations
- Passing means that fix loss with telemetry still heard is more common on the case days than on the controls, and
  that the onset altitude is consistent with the hotspot's distance.

### S1: Daily lane (`tools/sonde_daily.py`, `tools/sonde_job.py`, `.github/workflows/sonde.yml`)

The lane runs like the COSMIC-2 lane: a daily job on GitHub, gated so a day is made once, started by tic-dispatch, and
publishing to a new release `sonde-data`. For each day it writes:

- `<day>.sonde.json`: one record per flight, with serial, type, launch site, launch time, frames, maximum altitude
  and these segments:
  - **fix lost**: the satellite count falls below 4 or the position freezes while frames keep arriving with good SNR
  - **jump**: an implied horizontal speed over a physical limit, or a vertical rate inconsistent with ascent or descent
  - **regained**: altitude and time
  - plus a class for the flight: clean, lost, jump or unusable
- `<day>.sonde-cells.json`: the same per H3 res-2 cell, in the shape of the `cygnss-data` and `cosmic2-data` day
  files, so readers of those can read this with little change (cell, flights, flights with loss, lowest onset
  altitude, hours)

**Screens to build in from the start (known failure modes):**

- cold start at launch: no fix for the first minutes is normal
- burst and fast descent: the sonde tumbles, so loss above burst is weak evidence
- telemetry gaps (the receiver lost the sonde, not the sonde lost GNSS)
- long-range reception at low elevation
- faulty units
- test and maritime launches

Every class keeps its reason, so the site can show why a flight counts.

### S2: Site

- **Map layer "Weather balloons"** (`site_src/map.js`, `tools/site_layers.py`): each flight's track, coloured by GNSS
  state, with the loss segments drawn heavier and a popup giving the onset altitude and the line-of-sight radius it
  implies. It is off by default until the S0 checks pass and the owner says yes, as the space-sensors plan sets for
  every lane.
- **Charts:** flights with loss per day by region, beside the aircraft series.
- **Methods and validation pages:** a section in `site_src/methods.html` and the S0 write-up linked from
  `validation.html`.
- **Registry and doctrine:**
  - rows in `registry/sources.csv` (`sondehub`, the BUFR route, and `igra2` if used), and `uwyo-soundings` moved from
    `context` if it becomes a sensor
  - `doctrine/sources.json`
  - new indicators in `doctrine/indicators.json`, for example "a GNSS sonde loses its fix while its telemetry is still
    heard" and "a station's wind loss rises over its 30-day baseline"
  - each indicator with its Gentry test filled in honestly (the fix-loss test is close to diagnostic; wind loss isn't)

### S3: Middle East route

Find and register an open source of high-resolution BUFR soundings with per-level positions, or fall back to TEMP or
IGRA2 wind loss. Without this the lane covers mostly Europe, and not the Middle East, where most readers want it.

### S4: Feed and other TIC programs (tic-doctrine)

- Sonde findings go on Noisefloor's feed as items under feed contract v2, so COP draws them and Verdict can score
  them. Other programs then get them as tips instead of collecting sondes themselves.
- In tic-doctrine:
  - `vocab/programs.json`: add the sonde dataset to Noisefloor's `owns` and the licence to `terms`
  - `catalog/noisefloor.json`: the new release
  - `cards/noisefloor.json`: the failure modes from S1, and what the layer shows when SondeHub or the BUFR route fails
- Convergence: a hex where aircraft, a sonde and COSMIC-2 or CYGNSS all show loss in the same hours counts three
  independent sources. That is the reading downstream products most want to show.

### S5: Own receivers (optional)

- Run radiosonde_auto_rx, with the RS41 raw-GNSS decode, on a receiver near a station of interest. That collects
  per-satellite C/N0 and raw pseudoranges.
- These go to a local collector and private products first, like the Sentinel receivers.
- A partner with a receiver in the Gulf or the Levant would matter more than one more in Europe.

## Open decisions

| # | Decision | Recommendation |
|---|---|---|
| D1 | Where the existing prototype lives, and whether it becomes S1 | Move it into this repo as `tools/sonde_daily.py` with tests (`tests/test_sonde_daily.py`), so every reader has one source |
| D2 | Order | S0, then S1 and S2 behind the off-by-default flag, then S3, then S4. S5 when a receiver site is available |
| D3 | SondeHub terms | Read and record the licence and the archive terms before the first publish; ask the maintainers if production use needs it, as for adsb.lol live |
| D4 | Public layer | Only after S0 passes and the owner says yes |
| D5 | Cloud sessions | Add the SondeHub API host to the environment allowlist only if lane work moves into cloud sessions; the daily job runs on GitHub |

## Not pursued now

| Source | Why |
|---|---|
| **The sonde's own RF band** (400.15–406 MHz, a few systems near 1.68 GHz) as an interference measure | It's the telemetry band, not GNSS, so interference there says nothing about GPS. Per-receiver SNR is used only to tell a receiver dropout from a GNSS loss |
| **Dropsondes** (hurricane-hunter and research flights) | Same radios and fields, but rare and clustered on storms; the S1 lane takes them only if SondeHub tags them |

## Sources

To be filled as each is read: SondeHub API and archive documentation and licence; WMO radiosonde coding (BUFR
3 09 052 high-resolution template); NOAA IGRA2; the radiosonde_auto_rx and rs1729 RS41 decoder sources (GPS info and
raw blocks); ITU-R SA.1165 and SA.2162 (meteorological aids bands).
