# The data catalog

`https://noisefloor.theintelligence.company/data/catalog.json` lists every dataset Noisefloor publishes, as release files
on GitHub and as files on the site. `tools/catalog.py` builds it at every site update from two inputs:

- **`registry/datasets.json`**, written by hand: title, meaning, what the dataset can't see, file names, fields with units,
  licence, credit and the ids of its sources in `registry/sources.csv`.
- **What is published**: the newest file and its address, first and last day, missing days, the usual publish time and the
  freshness state.

Its schema is `registry/catalog.schema.json`, published beside it as `/data/catalog.schema.json`. Fields are added over
time, never renamed or removed, within version `nf-catalog/1`.

## Reading it from a script

```python
import json, urllib.request

def get(url):                            # the site refuses Python's default name, so give the script one
    ask = urllib.request.Request(url, headers={"User-Agent": "my-script"})
    return urllib.request.urlopen(ask).read()

catalog = json.loads(get("https://noisefloor.theintelligence.company/data/catalog.json"))
sets = {d["id"]: d for d in catalog["datasets"]}

spoofing = sets["spoofing-day"]
print(spoofing["meaning"], "|", spoofing["cannot_see"])
print(spoofing["last_day"], spoofing["freshness"]["state"], "| credit:", spoofing["credit"])
newest = json.loads(get(spoofing["newest"]["url"]))            # the newest file

day = "2026-12-01"                                             # or any day between first_day and last_day
url = spoofing["url_template"].replace("{day}", day).replace("{month}", day[:7]).replace("{year}", day[:4])
```

- `freshness` is the state the status board (`/data/board.json`) gives the measurement: `ok`, `stale` or `missing`. Stale
  means the newest data is older than allowed. It never means that all is quiet. `null` means the age is not tracked.
- `usual_publish` is measured, not promised: when the newest 30 day files were uploaded, as hours after the UTC day ended.
  A file uploaded again counts at its last upload, so a file rewritten through the day shows a time near its last rewrite.
- `copy_of` marks a site file made from a release file. The release file is the one to archive or compute from.
- `row_order` names the values of rows that are plain lists.
- A dataset with `status` `ended` gets no new files; `fixed` changes only with the site's code.

## Contracts: fields that stay

`registry/contracts.json` lists, for 26 datasets, the fields other programs open. **A field in it is never renamed, removed
or given another type.** To change one, add a new field beside it. No test guards the
other fields.

In a field name `[]` stands for every row of a list and `{}` for every value of an object, so `hours[].cells` is the
`cells` of each hour. A type ending in `?` marks a field that may be missing. Null passes everywhere: it means not known.
`columns` guards the names in a list that labels the values of rows, `rows` the fewest values in a plain row, and `equals` a
value readers compare, such as a contract version.

It is checked twice by `tools/contracts.py`:

- **In the tests.** The test of each builder calls `contracts.check("<dataset id>", document)` on the document it makes.
  The check wants a value for every field, so a renamed optional field fails too. Name what the test can't produce in
  `unseen`. `tests/test_contracts.py` fails when a contract has no such call.
- **At every site update, before the upload**, on the newest three files of each dataset. A site file that lost a field
  stops the update, and the site keeps its last good copy. A release file is already published, so the run only names it. A
  file whose builder failed is missing, not broken: it is named too, and the update goes on. The item feed is the exception:
  when it is missing, breaks its contract or fails the linter, `tools/feed_guard.py` keeps the last published feed, names the
  fault in `board.json`, and the rest of the site goes out.

A source that is down must not break a contract, or an outage would stop the site. `tests/test_swx_now.py` builds the space
weather file with each NOAA file missing in turn, and with all of them missing.

To add a contract, add the dataset id and its fields to `registry/contracts.json`, call `contracts.check` in the test of its
builder, and run both tests.

## Adding a dataset

1. Add one object to `datasets` in `registry/datasets.json`. Copy a similar entry. Give either `path` (a site file) or
   `release` and `file`. In names, `{day}` stands for `YYYY-MM-DD`, `{month}` for `YYYY-MM`, `{year}` for `YYYY`, `{stamp}`
   for an issue time `{cell}` for an H3 id and `{area}` for an area id. Any other name in braces stands for text without a slash.
2. `licence` and `credit` are keys of the two lists at the top of the file. `sources` are ids in `registry/sources.csv`.
3. `cannot_see` is required: say what a reader could wrongly take from the data.
4. A live dataset needs `freshness_key`, which names a row of `LAYERS` in `tools/board.py` or of `ROWS` in
   `tools/layer_ages.py`. A dataset whose age means nothing, such as a history or an index, has `no_freshness` with the
   reason instead.
5. Run `python tests/test_catalog.py`.

The test fails when code writes a release series, a release file or a site folder that has no entry. After each site update
`tools/catalog.py --check` looks at the files really published, and turns the run red when one has no entry. A file that
should stay out goes on the `not_listed` list, with the reason.
