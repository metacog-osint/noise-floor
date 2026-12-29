"""source_area_test.py: window splitting, NOTAM schedules and the test-notice filter (docs/validation/source-areas.md)."""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import source_area_test as T  # noqa: E402

# windows split at midnight UTC
assert T.split_by_day("2026-03-11T22:00Z", "2026-03-12T02:30Z") == {"2026-03-11": [(1320, 1440)], "2026-03-12": [(0, 150)]}

# a schedule with day numbers and a time range keeps only those days and hours
n = {"effectiveStart": "2026-12-14T09:00:00.000Z", "effectiveEnd": "2026-12-18T16:00:00.000Z", "schedule": "14 15 18 0900-1600"}
assert T.notam_windows(n) == {"2026-12-14": [(540, 960)], "2026-12-15": [(540, 960)], "2026-12-18": [(540, 960)]}
# no schedule: the effective span, day by day
n = {"effectiveStart": "2026-11-20T08:00:00.000Z", "effectiveEnd": "2026-11-20T12:30:00.000Z"}
assert T.notam_windows(n) == {"2026-11-20": [(480, 750)]}
assert T.notam_windows({"effectiveStart": "2026-11-20T08:00:00.000Z", "effectiveEnd": "PERM"}) == {}

# a test notice names a test, exercise, trial or jammer activity; "exercise (extreme) caution" is not an exercise
R = T.TEST_RE
assert R.search("GNSS (GPS) SIGNAL AND RADIO FREQUENCY JAMMING. JAMMERS LOCATED WI 1NM RADIUS PSN 523026N 0015248W")
assert R.search("DUE TO EQPT TESTING, GNSS SIGNAL MAY BE PERIODICALLY INTERRUPTED")
assert R.search("GPS INTERFERENCE EXER RADIUS 292NM")
assert not R.search("FLIGHT CREWS ARE ADVISED TO EXERCISE EXTREME CAUTION AND TO REPORT GNSS INTERFERENCE")
assert not R.search("INTERMITTENT GNSS ANOMALIES. EXERCISE CAUTION.")
assert not R.search("THE LATEST CONTESTED AREA")

# positions written in the text
m = T.PSN_RE.search("JAMMERS LOCATED WI 1NM RADIUS PSN 560453N 0044648W (GAERLOCHHEAD)")
assert (T.dms(*m.group(1, 2, 3, 4)), T.dms(*m.group(5, 6, 7, 8))) == (56.0814, -4.78)
m = T.PSN_RE.search("WITHIN 440NM RADIUS CENTRE 5425N 11016W (COLD LAKE)")
assert (T.dms(*m.group(1, 2, 3, 4)), T.dms(*m.group(5, 6, 7, 8))) == (54.4167, -110.2667)
print("ok")
