"""tools/fetch_release_files.py: a release file replaced while the run reads it must not fail the run.
Run as a plain script (CI has no pytest). No network: the listing and the downloads are stand-ins."""
import http.client
import io
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import fetch_release_files as F  # noqa: E402

API_PAGES = F.api_pages     # run() replaces it with a stand-in

DAY = "2026-12-11.sea.json"
OLD = "2026-12-10.sea.json"


class World:
    """One release whose assets and file bodies can change between calls."""

    def __init__(self):
        self.listing = {}     # name -> (size, updated_at) as the release API reports it
        self.bodies = {}      # name -> bytes as the download link serves it (absent: HTTP error)
        self.after_first_listing = None   # called once, after the first asset listing
        self.asset_listings = 0

    def api_pages(self, url, token):
        if url.endswith(f"/releases?per_page={F.PER_PAGE}"):
            yield {"tag_name": "sea-data-2026-12", "id": 7}
            return
        assert "/releases/7/assets" in url, url
        self.asset_listings += 1
        rows = [{"name": n, "size": s, "updated_at": u, "browser_download_url": "https://example.invalid/" + n}
                for n, (s, u) in sorted(self.listing.items())]
        if self.asset_listings == 1 and self.after_first_listing:
            self.after_first_listing()
        yield from rows

    def urlopen(self, req, timeout=None):
        name = req.full_url.rsplit("/", 1)[1]
        if name not in self.bodies:
            raise IOError("HTTP Error 404: Not Found")
        return io.BytesIO(self.bodies[name])


def run(world, out):
    F.api_pages, F.urllib.request.urlopen = world.api_pages, world.urlopen
    F.RETRY_WAIT = F.RELIST_WAIT = 0
    sys.argv = ["fetch_release_files.py", out]
    F.main()
    with open(os.path.join(out, "manifest.json"), encoding="utf-8") as f:
        return json.load(f)


def read(out, name):
    with open(os.path.join(out, name), "rb") as f:
        return f.read()


class Reply(io.BytesIO):
    def __init__(self, rows, link=""):
        super().__init__(json.dumps(rows).encode())
        self.headers = {"Link": link}


def listing_pages():
    """api_pages: a dropped or cut-off reply is asked for again; no row is repeated; a lasting failure raises."""
    calls = []

    def serve(replies):
        def urlopen(req, timeout=None):
            calls.append(req.full_url)
            r = replies.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        F.urllib.request.urlopen = urlopen

    F.RETRY_WAIT = 0
    cut = Reply([1])
    cut.truncate(1)
    serve([Reply([1], '<https://example.invalid/2>; rel="next"'),
           http.client.IncompleteRead(b"", 23130175), cut, Reply([2])])
    assert list(API_PAGES("https://example.invalid/1", None)) == [1, 2]
    assert calls == ["https://example.invalid/1"] + ["https://example.invalid/2"] * 3, calls

    del calls[:]
    serve([IOError("HTTP Error 502: Bad Gateway") for _ in range(4)])
    try:
        list(API_PAGES("https://example.invalid/1", None))
    except IOError:
        assert len(calls) == 4, calls
    else:
        raise AssertionError("a listing that fails four times must fail the run")


def main():
    listing_pages()

    # 1. The run of 15:00 UTC 11 Dec 2026: the listing says 279,772 bytes, the file is replaced by one of
    #    298,331 bytes before the download. The second listing gives the new size and the file is fetched.
    with tempfile.TemporaryDirectory() as out:
        w = World()
        w.listing = {DAY: (279772, "2026-12-11T14:01:00Z"), OLD: (5, "2026-12-11T00:10:00Z")}
        w.bodies = {DAY: b"a" * 279772, OLD: b"hello"}

        def replace():
            w.listing[DAY] = (298331, "2026-12-11T15:01:20Z")
            w.bodies[DAY] = b"b" * 298331
        w.after_first_listing = replace
        m = run(w, out)
        assert read(out, DAY) == b"b" * 298331
        assert m[DAY] == [298331, "2026-12-11T15:01:20Z"], m
        assert m[OLD] == [5, "2026-12-11T00:10:00Z"] and read(out, OLD) == b"hello"
        assert not [n for n in os.listdir(out) if n.endswith(".part")]

    # 2. Mid-replacement at both looks (the old asset deleted, the new one not yet listed), with a copy from the
    #    last run: the copy and its manifest entry stay, so the next run fetches the new file.
    with tempfile.TemporaryDirectory() as out:
        w = World()
        w.listing = {DAY: (3, "2026-12-11T13:01:00Z")}
        w.bodies = {DAY: b"one"}
        run(w, out)
        w = World()
        w.listing = {DAY: (4, "2026-12-11T14:01:00Z")}
        w.bodies = {}

        def vanish():
            del w.listing[DAY]
        w.after_first_listing = vanish
        m = run(w, out)
        assert read(out, DAY) == b"one" and m[DAY] == [3, "2026-12-11T13:01:00Z"], m
        w = World()
        w.listing = {DAY: (5, "2026-12-11T15:01:00Z")}
        w.bodies = {DAY: b"three"}
        m = run(w, out)
        assert read(out, DAY) == b"three" and m[DAY] == [5, "2026-12-11T15:01:00Z"], m

    # 3. The same with no copy: the file is left out of this run and of the manifest; the other files arrive.
    with tempfile.TemporaryDirectory() as out:
        w = World()
        w.listing = {DAY: (4, "2026-12-11T14:01:00Z"), OLD: (5, "2026-12-11T00:10:00Z")}
        w.bodies = {OLD: b"hello"}

        def vanish():
            del w.listing[DAY]
        w.after_first_listing = vanish
        m = run(w, out)
        assert DAY not in m and not os.path.exists(os.path.join(out, DAY)) and read(out, OLD) == b"hello"

    # 4. A size that stays wrong while the listing does not change: a copy from the last run is kept...
    with tempfile.TemporaryDirectory() as out:
        w = World()
        w.listing = {DAY: (3, "2026-12-11T13:01:00Z")}
        w.bodies = {DAY: b"one"}
        run(w, out)
        w = World()
        w.listing = {DAY: (9, "2026-12-11T14:01:00Z")}
        w.bodies = {DAY: b"short"}
        m = run(w, out)
        assert read(out, DAY) == b"one" and m[DAY] == [3, "2026-12-11T13:01:00Z"], m

    # 5. ...and with no copy the run fails, as before: that is a broken release file, not a replacement.
    with tempfile.TemporaryDirectory() as out:
        w = World()
        w.listing = {DAY: (9, "2026-12-11T14:01:00Z")}
        w.bodies = {DAY: b"short"}
        try:
            run(w, out)
        except IOError as e:
            assert "release says 9" in str(e), e
        else:
            raise AssertionError("a file that never matches its listed size, with no copy, must fail the run")

    # 6. An unchanged second run downloads nothing and removes a file that left the releases.
    with tempfile.TemporaryDirectory() as out:
        w = World()
        w.listing = {DAY: (3, "2026-12-11T13:01:00Z"), OLD: (5, "2026-12-11T00:10:00Z")}
        w.bodies = {DAY: b"one", OLD: b"hello"}
        run(w, out)
        w.bodies = {}
        del w.listing[OLD]
        m = run(w, out)
        assert list(m) == [DAY] and not os.path.exists(os.path.join(out, OLD)) and read(out, DAY) == b"one"

    # 7. Aircraft data from before the site's first month stays off the site: not listed, not fetched. Others are untouched.
    assert [F.on_site(t) for t in ("pnt-data-2025-01", "pnt-data-2025-09", F.PNT_FROM, "pnt-data-2026-12", "swx-data-2025-01")] \
        == [False, False, True, True, True]
    with tempfile.TemporaryDirectory() as out:
        w = World()
        w.listing, w.bodies, pages = {DAY: (3, "2026-12-11T13:01:00Z")}, {DAY: b"one"}, w.api_pages

        def with_early(url, token):
            if url.endswith(f"/releases?per_page={F.PER_PAGE}"):
                yield {"tag_name": "pnt-data-2025-01", "id": 8}
            yield from pages(url, token)
        w.api_pages = with_early
        assert list(run(w, out)) == [DAY]                       # a listing of release 8 would fail World's own check
        with open(os.path.join(out, "release-listing.json"), encoding="utf-8") as f:
            assert list(json.load(f)) == ["sea-data-2026-12"]
    print("test_fetch_release_files: ok")


if __name__ == "__main__":
    main()
