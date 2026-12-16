#!/usr/bin/env python3
"""build_cache.py: results the deploy's builders keep between deploys, so a deploy rebuilds only what changed.

Each builder keeps its results in its own folder, CACHE_DIR/<builder>/, one file per key. A key is a hash of
everything the result was made from: the builder's own code (code_hash(), so a method change rebuilds everything)
and the inputs (the bytes of the files read, or a canonical JSON form of the values used). A result is used only
when its key matches, so a kept result is always what a full rebuild would write.

The deploy keeps CACHE_DIR inside its release-file cache folder ($RUNNER_TEMP/release-files/build-cache), which
actions/cache saves after a run that changed it. Results whose keys the newest run did not ask for are removed
(prune()), so the folder does not grow with old versions. Standard library only.
"""
import hashlib
import json
import os

CHANGED = ".changed"          # written into CACHE_DIR when a builder stored or removed a result


def code_hash(*paths):
    """A hash of the named source files (a builder and the modules whose code shapes its output)."""
    h = hashlib.sha256()
    for p in paths:
        h.update(os.path.basename(p).encode() + b"\0")
        with open(p, "rb") as f:
            h.update(f.read())
        h.update(b"\0")
    return h.hexdigest()


def key(*parts):
    """A hash of the parts: bytes as they are, anything else as canonical JSON."""
    h = hashlib.sha256()
    for p in parts:
        b = p if isinstance(p, (bytes, bytearray)) else json.dumps(p, sort_keys=True, separators=(",", ":")).encode()
        h.update(hashlib.sha256(b).digest())
    return h.hexdigest()


class Store:
    """CACHE_DIR/<name>/<key><suffix> files. With no CACHE_DIR every get() misses and nothing is kept."""

    def __init__(self, cache_dir, name):
        self.root = cache_dir
        self.dir = os.path.join(cache_dir, name) if cache_dir else None
        self.used = set()
        self.hits = self.misses = 0
        if self.dir:
            os.makedirs(self.dir, exist_ok=True)

    def path(self, k, suffix=""):
        return os.path.join(self.dir, k + suffix) if self.dir else None

    def get(self, k, suffix=""):
        """The kept bytes for key k, or None."""
        self.used.add(k + suffix)
        p = self.path(k, suffix)
        if p and os.path.exists(p):
            with open(p, "rb") as f:
                self.hits += 1
                return f.read()
        self.misses += 1
        return None

    def has(self, k, suffix=""):
        return bool(self.dir) and os.path.exists(self.path(k, suffix))

    def put(self, k, data, suffix=""):
        self.used.add(k + suffix)
        if not self.dir:
            return
        p = self.path(k, suffix)
        with open(p + ".part", "wb") as f:
            f.write(data)
        os.replace(p + ".part", p)
        self.mark()

    def keep(self, k, suffix=""):
        """Keep an entry through prune() without reading it."""
        self.used.add(k + suffix)

    def mark(self):
        if self.root:
            open(os.path.join(self.root, CHANGED), "w").close()

    def prune(self):
        """Remove every entry this run did not get, put or keep."""
        if not self.dir:
            return 0
        gone = [n for n in os.listdir(self.dir) if n not in self.used]
        for n in gone:
            os.remove(os.path.join(self.dir, n))
        if gone:
            self.mark()
        return len(gone)
