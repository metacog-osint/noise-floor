# Amateur pico balloons as a GNSS sensor: 90-day read, 17 Sep – 16 Dec 2026

Run 16 Dec 2026 with `tools/pico_check.py` (rules `pico-1.1`) over SondeHub Amateur telemetry
(amateur.sondehub.org, CC BY-SA 2.0). The ADS-B comparison uses the published `<day>.spoof-targets.json` files
(releases `pnt-data-2026-09` to `pnt-data-2026-12`).

**This is a research read, not a lane.** SondeHub asks clients not to poll its API, so the window was read once,
paced at one query every 12 s, and cached. The rules were set while looking at a few cases (below), so the counts are
in-sample.

## What it reads

- **Who flies.** Amateur pico balloons are small superpressure balloons with a solar-powered GPS tracker. They float
  at 10–15 km for days to weeks and report their own fix by APRS (packets heard by ground gateways) or WSPR (a
  6-character grid square, about 8 × 4.6 km at 30 N, every 10 minutes or more). Both are relayed to SondeHub Amateur.
- **The read.** One world summary per 3 days chose the balloons that floated (8 km or higher) inside an area; their full
  tracks were then read for those days and the 3 days before. 1,012 balloons were aloft in the window; 103 crossed the
  areas read.
- **What it cannot see.** The trackers are silent 15–19 h a day (no sun, no power). The satellite count is a fix flag,
  not a count, so the radiosonde lane's "few satellites" test has no equivalent here. A lost fix usually looks like
  silence, so this read finds **spoofing** (a position the balloon cannot have been at), not jamming.
- **Callsigns.** Payload callsigns are amateur radio callsigns. They are never written out; balloons are numbered per
  run. Points that may be a receiver's or an owner's own position are described without coordinates.

## Rules

From the module docstring: a frame is **false** when it is below 8 km and 50 km or more from both of its float
neighbours (the one before at most 24 h earlier, the one after at most 3 h later). A balloon can't come down below 8 km
and climb back within 3 h. Consecutive false frames make an **episode**: **repeated** when 2 or more frames sit within
10 km of each other (a frozen false point), **single** otherwise.

`pico-1.1` added two artefact rules after the first full run: a frame at 0, 0 is not false (a tracker with no fix),
and neither is one more than 3,000 km from the float frame before (a second transmitter using the same callsign, or a
relay error). Together they removed 49 episodes: 15 repeated and 34 single. One of them was a second transmitter on another continent that sat beside an ADS-B
spoofing cluster on several days. The match was a coincidence of place, not a spoofed balloon.

## Results

| Area | Balloon-days at float | Repeated | Single | On an ADS-B cluster |
|---|---|---|---|---|
| Control: open North Atlantic | 97 | **0** | **0** | 0 |
| Libya | 74 | 0 | 0 | 0 |
| Levant and Iraq | 70 | 3 | 4 | 3 |
| Eastern Mediterranean | 67 | 1 | 3 | 2 |
| Iran | 64 | 2 | 4 | 0 |
| Black Sea | 36 | 6 | 19 | 7 |
| Sahel | 34 | 0 | 0 | 0 |
| Caucasus | 26 | 4 | 2 | 0 |
| Gulf | 24 | 1 | 3 | 2 |
| Baltic | 22 | 5 | 7 | 7 |
| Sudan | 14 | 1 | 0 | 0 |
| Myanmar | 10 | 2 | 5 | 1 |
| Korea | 9 | 0 | 2 | 0 |
| Horn of Africa | 4 | 0 | 0 | 0 |
| Everywhere else on those balloons' tracks | 785 | 15 | 70 | 3 |

An episode counts in each area its false point or its next float frame falls in, so the rows overlap. "Balloon-days"
counts each balloon once a day it floated in the area.

- **The control is clean.** No episode in 97 balloon-days over the open North Atlantic.
- **"Everywhere else" is mostly one balloon.** 13 of the 15 repeated episodes, and 63 of the 70 single ones, come
  from one balloon over China and Central Asia in November. Its positions follow its own track; only its altitude
  reads 0–5,000 m. That is a telemetry fault, not a position error. The rules do not catch it yet (see "Limits").
  The other two are the Punjab case below and a cold start at 400 m in Russia on 14 Nov.
- **The same false points recur on different balloons.** A decoding error lands anywhere. These land on the same
  places, weeks apart, from balloons with different owners:

| False point | Balloons | Dates | Height reported | ADS-B spoofing cluster |
|---|---|---|---|---|
| Simferopol, Crimea | 4 | 28 Sep, 2, 4, 6 and 18 Oct 2026 | 540–830 m | none within 6 km |
| Near Balaklava, Sevastopol, Crimea | 3 | 23 and 28 Sep, 18 Oct, 10 Nov 2026 | 1,250–2,730 m | yes, all 6 episodes (1–13 aircraft) |
| Kaliningrad oblast | 1 | 22 Sep 2026 (3 episodes) | 450–2,820 m | yes, all 3 (5–7 aircraft) |
| Lithuania–Kaliningrad border | 1 | 25 Sep 2026 (5 episodes) | 1,000–2,690 m | yes, 3 of 5 (2–16 aircraft) |
| Amman, Jordan (3 km from Queen Alia airport) | 2 | 9 Oct and 9 Dec 2026 | 980–1,000 m | yes, both (4.1 km; 4–32 aircraft) |
| Near Tabriz, Iran | 2 | 13 and 15 Oct 2026 | 0–200 m | no aircraft data |
| UAE–Saudi border, Empty Quarter | 2 | 24 and 26 Oct 2026 | 140–190 m | yes, both (2–7 aircraft) |
| Tehran: Imam Khomeini and Mehrabad airports | 2 | 8 and 15 Dec 2026 | 120–200 m | no aircraft data |
| Sochi, Russia | 2 trackers, likely one balloon | 18 Nov 2026 | 520–540 m | none |

Single cases worth naming:

- **29 Nov 2026, Pakistani Punjab near the Indian border.** A balloon over Pakistan reported 6 frames at one point at
  840 m from 08:50 UTC. That point is **2.7 km from that day's ADS-B spoofing cluster (r90 2.5 km), 62 minutes before
  the first aircraft there**. The cluster recurs on 24 of 30 days.
- **14 Dec 2026, Andaman Sea off Dawei, Myanmar.** 7 frames at one point at 0 m over 3.5 h while the balloon drifted
  east. It is 3.2 km from an ADS-B spoofing cluster of 33 aircraft, 51 minutes after the first of them.
- **Sudan, 24 Sep 2026.** A cold start: the first frame of the day was 5 frames at 380–400 m on the Nile north of
  Khartoum, 500 km from the balloon. There is no aircraft data there.
- **Unexplained.** One town in Tula oblast, Russia, took 4 episodes from two balloons. A third balloon put a single
  frame there from over Japan, 6,900 km away, which a spoofer cannot do. That suggests a relay artefact (a ground
  station's own position) rather than spoofing. It is not counted as a finding and its coordinates are not given.
  A point in Smolensk oblast, from one balloon on two days, is left the same way.

## Reading

- **The signal is real.** Spoofed positions show up as frozen low points far from the balloon. They cluster on places
  where aircraft are also spoofed (Crimea, Kaliningrad, Amman, the Punjab border, the UAE border, off Dawei). They
  also appear on two Tehran airports and near Tabriz, where Noisefloor has no aircraft. The control area has none.
  Iran and Sudan are where the balloons add something the aircraft can't give.
- **It is rare and lumpy.** About 3 repeated episodes per 100 balloon-days in Iran and the Levant. The Black Sea, Baltic
  and Caucasus run near 15–23, but there one or two balloons carry most of the count. Libya, the Sahel and the Horn
  show none: the Horn had 4 balloon-days in 90 days.
- **Matches come only where aircraft are.** 23 of 151 episodes sit on an ADS-B cluster, all in places Noisefloor's
  aircraft already cover. Where aircraft are absent, the balloon is the only reading, and a single balloon's frozen point
  is a lead, not a finding, until a second balloon or another sensor repeats it.

**Verdict: not a daily lane.** SondeHub's terms rule out regular polling, the episodes are rare, and one faulty tracker
can swamp a quarter's count. **Worth a by-hand read about once a month** where aircraft are thin, Iran and Sudan
first. A point counts when two balloons report it.

## Limits

- **In-sample.** The rules were set while looking at the Tehran and Punjab cases, and the two artefact rules after the
  first run. A next read should freeze the rules first and score a new window.
- **The altitude-fault balloon.** A rule that drops false points lying on the balloon's own track (a position that is
  right with a wrong altitude) would remove it. It is not added here because it would also drop a spoofed point that
  happens to lie under the track.
- **WSPR grid squares** put a point anywhere within about 4–5 km, so a match within 6 km is the finest this can do.
- **Owners' positions.** Some trackers send their owner's or a gateway's position before or after a flight. The 50 km
  and 3,000 km rules keep most out; anything left is described here without coordinates.

## Reproduce

```
python tools/pico_check.py --start 2026-09-17 --end 2026-12-16 --cache <empty folder> --out <file> \
  --areas baltic,black-sea,east-med,levant-iraq,gulf,caucasus,horn,sahel,libya,myanmar,sudan,iran
```

The first run reads about 470 cached queries at 12 s each (about 1.5 h). The output lists episodes by balloon number,
with false point, heights, cold start, next float frame and the ADS-B match; it holds no callsigns.

Balloon positions: SondeHub Amateur (amateur.sondehub.org) and its contributors, CC BY-SA 2.0.
