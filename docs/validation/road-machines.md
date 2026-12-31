# Road maintenance machines in Lithuania and Latvia: false positions on the ground

**What it measures.** Lithuania's and Latvia's state road operators show the machines working on their roads on public
maps. Both countries border Russia and Belarus, and Lithuania borders Kaliningrad. This record counts, in ten-minute
windows, the machines reported at one shared place outside their own country. Neither layer gives a GPS quality value,
so the record can show false positions and cannot show jamming.

**Tool:** `tools/road_machines.py`, with tests on invented machines in `tests/test_road_machines.py`. It is started by
hand. Its `watch` command looks at both layers every 30 minutes and takes a full window when machines are out.

**Sources:** `lt-road-machines` and `lv-road-machines` in `registry/sources.csv`.

**State on 31 December 2026:** both layers were empty at every read, so no machine has been seen and the data is
unjudged. The layers fill only when machines are out, which means winter weather. It is not confirmed that the Latvian
layer is still fed.

**Files:** windows stay private while the rule is tested. Nothing from this record is on the site or in the feed.

## Rule 0.1

The rule was fixed before any machine was seen.

1. A window has ten reads, one minute apart. A read fails when the layer does not answer, cannot be read, or was cut
   short by the service. Fewer than six good reads make the window `no_data`.
2. A window in which no read has 10 or more machines is `no_data`. An empty layer means that no machine is out, which
   says nothing about GPS.
3. A machine is `outside` when its position is not in its own country, with 5 km allowed at the border.
4. A false point is 3 or more outside machines within 2 km of one place. The window is `spoofed` when a false point is
   seen in 2 or more reads within 2 km of the same place.
5. Any other window is `not_seen`, which says only that no shared false place was found.

The share of positions that did not change from one read to the next is stored for study and decides nothing.

## The first snow sample

The first daytime window with machines out answers these questions before the rule is scored:

1. How many machines does each layer hold, and how often do their positions change?
2. Which fields do the Latvian tiles carry? The window file lists the field names and no values.
3. Do the layers filter bad positions? A layer that never shows a machine away from a road cannot show spoofing.
4. Do depots or border crossings put machines outside the country outline? If so, point 3 needs a wider margin.

A 28-day trial follows only if the sample shows machines that move and positions that are not snapped to roads.

## Privacy and care

- The Lithuanian layer also holds a name and a machine number for each machine. The tool asks for the machine type and
  the position only. Its request is fixed in the code, and a test checks that no other field can be named.
- That layer lists create, update and delete among its public functions. The tool sends read queries only. Because
  anyone could change the layer, its contents are treated with care.
- Latvian tiles carry an id for each machine, which is dropped as the tile is read.
- A window file holds counts, the names of the fields a tile carried, and the centre of any false point. It holds no
  machine's own position, number or name.
