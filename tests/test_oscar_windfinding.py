"""Offline tests for tools/oscar_windfinding.py: WMDR parsing, the wind-finding choice, history, the BUFR check and an
end-to-end build from a cache. Synthetic records in OSCAR's OAI-PMH WMDR layout; no network."""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import oscar_windfinding as W  # noqa: E402

HEAD = ('<?xml version="1.0" encoding="UTF-8"?>'
        '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/" xmlns:wmdr="http://def.wmo.int/wmdr/2017" '
        'xmlns:om="http://www.opengis.net/om/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" '
        'xmlns:xlink="http://www.w3.org/1999/xlink">')


def dep(method, begin="", end="", manufacturer="(unknown)", model="unknown"):
    m = (f'<wmdr:observingMethod xlink:href="http://codes.wmo.int/wmdr/{method}"/>' if method else "")
    return (f'<wmdr:deployment><wmdr:Deployment><wmdr:deployedEquipment><wmdr:Equipment>'
            f'<wmdr:manufacturer>{manufacturer}</wmdr:manufacturer><wmdr:model>{model}</wmdr:model>{m}'
            f'</wmdr:Equipment></wmdr:deployedEquipment>'
            f'<wmdr:validPeriod><gml:TimePeriod><gml:beginPosition>{begin}</gml:beginPosition>'
            f'<gml:endPosition>{end}</gml:endPosition></gml:TimePeriod></wmdr:validPeriod>'
            f'</wmdr:Deployment></wmdr:deployment>')


def obs(variable, deps, geometry="verticalProfile"):
    return (f'<wmdr:observation><wmdr:ObservingCapability><wmdr:observation><om:OM_Observation>'
            f'<om:type xlink:href="http://codes.wmo.int/wmdr/Geometry/{geometry}"/>'
            f'<om:procedure><wmdr:Process>{"".join(deps)}</wmdr:Process></om:procedure>'
            f'<om:observedProperty xlink:href="http://codes.wmo.int/wmdr/ObservedVariableAtmosphere/{variable}"/>'
            f'</om:OM_Observation></wmdr:observation></wmdr:ObservingCapability></wmdr:observation>')


def record(name, observations, datestamp="2026-04-08T09:10:17Z"):
    return (HEAD + '<GetRecord><record><header><identifier>x</identifier>'
            f'<datestamp>{datestamp}</datestamp></header><metadata><wmdr:WIGOSMetadataRecord>'
            f'<wmdr:facility><wmdr:ObservingFacility><gml:name>{name}</gml:name>{"".join(observations)}'
            '</wmdr:ObservingFacility></wmdr:facility></wmdr:WIGOSMetadataRecord></metadata></record></GetRecord>'
            '</OAI-PMH>').encode()


# A station whose upper wind has a radiosonde with NAVAID tracking and a wind profiler, and a closed older deployment
NAVAID_AND_PROFILER = record("PROFILER TOWN", [
    obs("310", [dep("ObservingMethodAtmosphere/327", "1942-03-26T00:00:00Z", "2018-03-18T00:00:00Z"),
                dep("ObservingMethodAtmosphere/184", "2017-01-01T00:00:00Z", "", "DEGREANE HORIZON", "PCL1300"),
                dep("ObservingMethodAtmosphere/327", "2018-03-19T00:00:00Z", "", "Vaisala Oyj", "RS41-SG")]),
    obs("216", [dep("unknown")], geometry="point"),
])
# Tracking unspecified on every profile observation, no upper-wind observation
UNSPECIFIED = record("RADAR CITY", [
    obs("256", [dep("ObservingMethodAtmosphere/331")]),
    obs("12006", [dep("unknown", "2016-04-29T00:00:00Z")]),
])
RADAR = record("RADAR HILL", [obs("310", [dep("ObservingMethodAtmosphere/331", "2016-04-29T00:00:00Z"),
                                          dep("ObservingMethodAtmosphere/328", "2020-05-01T00:00:00Z")])])
NOT_FOUND = (HEAD + '<error code="idDoesNotExist">no such record</error></OAI-PMH>').encode()
TODAY = "2026-12-18"


def test_parse_profile_observations_only():
    p = W.parse_record(NAVAID_AND_PROFILER)
    assert p["found"] and p["name"] == "PROFILER TOWN" and p["datestamp"] == "2026-04-08"
    assert [o["variable"] for o in p["observations"]] == ["310", "310", "310"]
    assert p["observations"][1]["manufacturer"] == "DEGREANE HORIZON"
    assert p["observations"][0]["manufacturer"] is None and p["observations"][0]["model"] is None
    assert p["observations"][0]["end"] == "2018-03-18"


def test_radiosonde_method_beats_profiler_and_closed_deployments():
    c = W.classify(W.parse_record(NAVAID_AND_PROFILER), TODAY)
    assert c["wind_finding"] == "navaid" and c["method_code"] == 327 and c["method_on"] == "upper wind"
    assert c["method_since"] == "2018-03-19"
    assert c["sonde"] == "Vaisala Oyj RS41-SG"
    assert c["other_wind_instruments"] == ["Radio detection and ranging (Radar) profiler (DEGREANE HORIZON PCL1300)"]


def test_unspecified_is_never_guessed():
    c = W.classify(W.parse_record(UNSPECIFIED), TODAY)
    assert c["wind_finding"] == "unspecified" and c["method_code"] == 331
    assert c["method_on"] == "other radiosonde observations" and c["sonde"] is None


def test_specified_method_beats_unspecified():
    c = W.classify(W.parse_record(RADAR), TODAY)
    assert c["wind_finding"] == "radar" and c["method_code"] == 328 and c["method_since"] == "2020-05-01"


def test_not_found():
    p = W.parse_record(NOT_FOUND)
    assert not p["found"] and p["error"] == "idDoesNotExist"
    assert W.classify(p, TODAY)["wind_finding"] == "not_found"


def test_history_and_latest_deployment():
    p = W.parse_record(NAVAID_AND_PROFILER)
    h = W.history(p)
    assert [x["from"] for x in h] == ["1942-03-26", "2017-01-01", "2018-03-19"]
    assert h[0]["to"] == "2018-03-18"
    assert W.latest_deployment(p) == "2018-03-19"
    assert W.latest_deployment(W.parse_record(UNSPECIFIED)) is None


def test_index_prefers_the_upper_air_record():
    stations = [
        {"id": 1, "name": "TOWN", "wigosId": "0-20000-0-10184",
         "wigosStationIdentifiers": [{"wigosStationIdentifier": "0-20000-0-10184"}]},
        {"id": 2, "name": "TOWN (AEROLOGY)", "wigosId": "0-20001-0-10184",
         "wigosStationIdentifiers": [{"wigosStationIdentifier": "0-20001-0-10184"}]},
        {"id": 3, "name": "AIRPORT", "wigosId": "0-784-0-41217",
         "wigosStationIdentifiers": [{"wigosStationIdentifier": "0-784-0-41217"},
                                     {"wigosStationIdentifier": "0-20000-0-41217"}]},
        {"id": 4, "name": "BUOY", "wigosId": "0-22000-0-6901278"},
        {"id": 5, "name": "NO IDS"},
    ]
    idx = W.index_by_wmo(stations)
    c = W.candidates("10184", idx)
    assert [x["wigos"] for x in c] == ["0-20001-0-10184", "0-20000-0-10184"] and c[0]["oscar_id"] == 2
    c = W.candidates("41217", idx)        # read under its primary id, found through the secondary
    assert [x["wigos"] for x in c] == ["0-784-0-41217"] and c[0]["via"] == "0-20000-0-41217"
    assert W.candidates("99999", idx) == []
    assert W.candidates("34009", None)[0]["wigos"] == "0-20000-0-34009"


def write_day(folder, day, soundings):
    with open(os.path.join(folder, f"{day}.wmo-sonde.json"), "w", encoding="utf-8") as f:
        json.dump({"day": day, "soundings": soundings}, f)


def test_bufr_summary_and_combined():
    with tempfile.TemporaryDirectory() as d:
        write_day(d, "2026-12-17", [{"station": "34009", "tracking": 3, "sonde_type": 162},
                                    {"station": "34009", "tracking": 3, "sonde_type": 90},
                                    {"station": "02963", "tracking": 8, "sonde_type": 124},
                                    {"station": "11111", "tracking": None, "sonde_type": None}])
        write_day(d, "2026-12-18", [{"station": "34009", "tracking": 3, "sonde_type": 162},
                                    {"station": "22222", "tracking": 8, "sonde_type": 119},
                                    {"station": "22222", "tracking": 3, "sonde_type": 162}])
        per = W.load_bufr(d)
    k = W.bufr_summary(per["34009"])
    assert k["wind_finding"] == "radar" and k["soundings"] == 3 and k["days"] == ["2026-12-17", "2026-12-18"]
    assert k["tracking"]["3"] == {"n": 3, "label": "Automatic with auxiliary ranging"}
    assert k["sonde_types"]["162"]["label"].startswith("MARL-A or Vektor-M - MRZ-3MK")
    assert W.bufr_summary(per["02963"])["wind_finding"] == "gnss"
    assert W.bufr_summary(per["11111"])["wind_finding"] == "unspecified"
    assert W.bufr_summary(per["22222"])["wind_finding"] == "mixed"
    assert W.bufr_summary(None) is None
    unspec = {"wind_finding": "unspecified"}
    assert W.combined(unspec, k) == ("radar", "bufr")
    assert W.combined({"wind_finding": "navaid"}, None) == ("gnss", "oscar")
    assert W.combined(unspec, W.bufr_summary(per["11111"])) == ("unknown", None)
    assert W.combined(None, None) == ("unknown", None)


def test_build_offline_from_cache():
    with tempfile.TemporaryDirectory() as d:
        cache, days = os.path.join(d, "cache"), os.path.join(d, "days")
        os.makedirs(cache)
        os.makedirs(days)
        for wmo, body in (("06610", NAVAID_AND_PROFILER), ("34009", UNSPECIFIED), ("40848", NOT_FOUND)):
            with open(os.path.join(cache, f"0-20000-0-{wmo}.xml"), "wb") as f:
                f.write(body)
        with open(os.path.join(cache, "0-20000-0-06610.meta.json"), "w", encoding="utf-8") as f:
            json.dump({"wigos": "0-20000-0-06610", "oscar_id": 1, "name": "X", "last_modified": "2024-04-30"}, f)
        write_day(days, "2026-12-17", [{"station": "34009", "tracking": 3, "sonde_type": 162}])
        summary = os.path.join(d, "summary.json")
        with open(summary, "w", encoding="utf-8") as f:
            json.dump({"stations": [
                {"id": "SZM00006610", "site": "06610", "name": "PAYERNE", "groups": ["watch"]},
                {"id": "RSM00034009", "site": None, "name": "KURSK", "groups": ["russia"]},
                {"id": "IRM00040848", "site": None, "name": "SHIRAZ", "groups": ["iran"]},
                {"id": "IRM00040766", "site": None, "name": "KERMANSHAH", "groups": ["iran"]}]}, f)
        out, full = os.path.join(d, "out.json"), os.path.join(d, "full.json")

        def no_network(*a, **k):
            raise AssertionError("network used in an offline build")

        W.urllib.request.urlopen, saved = no_network, W.urllib.request.urlopen
        try:
            assert W.main(["--summary", summary, "--cache", cache, "--wmo-sonde", days, "--out", out,
                           "--full", full, "--offline"]) == 0
        finally:
            W.urllib.request.urlopen = saved
        with open(full, encoding="utf-8") as f:
            doc = json.load(f)
        with open(out, encoding="utf-8") as f:
            pub = json.load(f)
    assert "oscar" not in json.dumps({k: v for k, v in pub.items() if k != "method"}).lower()   # BUFR record only
    assert pub["counts"] == {"radar": 1, "unknown": 3} and pub["licence"] == "CC BY 4.0"
    assert {r["wmo"]: r["wind_finding"] for r in pub["stations"]}["06610"] == "unknown"
    rows = {r["wmo"]: r for r in doc["stations"]}
    assert rows["06610"]["wind_finding"] == "gnss" and rows["06610"]["wind_finding_from"] == "oscar"
    assert rows["06610"]["oscar"]["records"][0]["updated"] == "2024-04-30"
    assert rows["34009"]["wind_finding"] == "radar" and rows["34009"]["wind_finding_from"] == "bufr"
    assert rows["34009"]["oscar"]["wind_finding"] == "unspecified"
    assert rows["34009"]["oscar"]["records"][0]["updated"] is None
    assert rows["40848"]["wind_finding"] == "unknown" and rows["40848"]["oscar"]["wind_finding"] == "not_found"
    assert rows["40766"]["oscar"]["wind_finding"] == "not_found"
    assert "IRM00040766: OSCAR record 0-20000-0-40766 not fetched" in doc["problems"]
    assert doc["sources"]["bufr"]["days"] == ["2026-12-17"]
    assert doc["counts"]["wind_finding"] == {"gnss": 1, "radar": 1, "unknown": 2}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
