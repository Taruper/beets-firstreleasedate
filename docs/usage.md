# Usage and options

[Back to the README](../README.md)

## Options

```yaml
firstreleasedate:
  follow_versions: compilations
  max_work_recordings: 200
  acoustid: list
  retry_pause: 30
  retry_on_import: no
```

* **`follow_versions`** (default `compilations`) – follow MusicBrainz "remix of" / "edit of" (and the deprecated
  "remaster of") links to the source recording. `compilations`: only on compilations; `all`: on every album; `no`:
  never. Costs one extra MusicBrainz request per track. The same tracks are checked for deprecated duplicate links
  (class `M`) in `--candidates`.
* **`max_work_recordings`** (default `200`) – work check in `--candidates`: read at most this many recordings of a
  work (100 per request). Standards and classical works have thousands; the list says when a work was cut off. `0`
  reads all.
* **`acoustid`** (default `list`) – key-free AcoustID evidence, see [AcoustID](acoustid.md). `list`: shown in
  `--candidates` (class `F`); `adopt`: also adopt the earlier date for suspect tracks when two independent signals
  agree; `off`: never ask AcoustID. Never required.
* **`retry_pause`** (default `30`) – seconds to wait before the tracks of an album whose lookup failed because
  MusicBrainz was not reachable are asked once more, see [Pending tracks](#pending-tracks). `0` retries at once.
* **`retry_on_import`** (default `no`) – retry on import as well. Off by default: in an outage every album of a large
  import would wait; the tracks are marked pending at once and `beet firstreleasedate --pending` asks later.

## Commands

### Import

Dates are filled automatically, see [How it works](how-it-works.md).

### Fill an existing library

```sh
beet firstreleasedate [-n] [QUERY]
```

One release lookup per album (singletons: one recording lookup each); only this plugin's fields and tags change, a
second run changes nothing. `-n` / `--pretend` only shows what would change. Run it after `mbsync`, too.

Tracks are found on the release like beets' `mbsync` does it (release track id, else recording id, several copies
of a recording told apart by disc and track number). A track that is not on the release as MusicBrainz has it now
(re-entered tracklist, merged release) is skipped and counted as `unmatched` - its values stay, unknown is not "no
date". Albums from other data sources are counted (`other_source`) and skipped.

A query for track fields (`title:…`, `recording_first_release_pending:1`) refreshes only the matching tracks of an
album; an album query (`album:…`) refreshes the whole album.

The summary line: `FIRSTRELEASEDATE-RESULT albums=…, tracks=…, changed=…, no_date=…, suspect=…,
checked=…, confirmed=…, dated=…, open=…, original=…, other_source=…, unmatched=…, pending=…` (plus `lookup_failed=…` when a MusicBrainz request failed - stored values
are then kept -, `tag_retry=…` when a tag deletion that failed earlier was written again, and `adopted=…` when a
date was adopted via AcoustID). With pending tracks a last line follows: `3 tracks still pending (MusicBrainz
unreachable) - run again later: beet firstreleasedate --pending`.

### Pending tracks

When MusicBrainz is overloaded or not reachable (connection error, timeout, HTTP 429 or 5xx, also after the
retries of beets' own client), a track's lookup has no answer - that is never taken as "no date".

* After the first such failure, the album's other MusicBrainz requests are not made (in an outage each request
  already costs beets' own retries, half a minute or more): its remaining tracks fail at once.
* `beet firstreleasedate` asks the failed tracks once more at the end of the album (singletons: at the end of the
  singletons), after `retry_pause` seconds - again only until the first failure. When that retry fails too, the
  next albums are not retried (each still asks once); an album that goes through ends this.
* On import the failed tracks are marked pending at once, unless `retry_on_import: yes`.

A track that still fails keeps everything stored and is marked:

* `recording_first_release_pending` – `1`
* `recording_first_release_pending_reason` – short text, e.g. `MusicBrainz HTTP 503`, `MusicBrainz timeout`,
  `MusicBrainz unreachable` (with `acoustid: adopt` also `AcoustID HTTP 503`)

Both are database fields only, never written into the files. The next run that decides the track (with a date, or
definitely without one: release deleted at MusicBrainz, track no longer on the release) removes them. A "not found"
answer or an unexpected error (e.g. an HTML page instead of JSON) never makes a track pending - and leaves an
existing mark alone, since the track is still undecided.

```sh
beet ls recording_first_release_pending:1   # which tracks
beet firstreleasedate --pending             # ask again, only for them
```

`--pending` is short for the query `recording_first_release_pending:1` and can be combined with another query.

### Undo

```sh
beet firstreleasedate --remove [-n] [QUERY]
```

Removes all fields of the plugin (pending marks included) from the database and deletes its tags from the files (beets' `modify field!` only
clears the database); running the fill again restores everything.

A missing or unreadable file is counted as an error, but its database fields are removed anyway and its tags are
deleted on the next successful write. Careful with an unmounted library (network share, external disk): the tags
stay in the files until then, and a `beet update` before the next write reads them back into the database.

### Work list for MusicBrainz

```sh
beet firstreleasedate --candidates [--all] [--status] [QUERY]
```

Read-only. See [Work list](work-list.md).

### `beet write`

Works for the plugin's tags (beets normally compares only its own fixed fields when deciding what to write; the
plugin registers its two tags there).

## Examples

```sh
# fill the whole library, preview first
beet firstreleasedate -n
beet firstreleasedate

# songs first released in the 1970s
beet ls recording_first_release_year:1970..1979

# show the song year next to each track
beet ls -f '$recording_first_release_year $title' \
    album:'Greatest Hits'

# what to fix at MusicBrainz for one compilation
beet firstreleasedate --candidates album:'Greatest Hits'

# remove everything this plugin wrote for one album
beet firstreleasedate --remove album:'Greatest Hits'
```

Song year in path formats or smart playlists, preferring the source of a remix:

```
%if{$original_recording_first_release_year,$original_recording_first_release_year,$recording_first_release_year}
```

## Network and MusicBrainz rate limit

* On import and `mbsync` the plugin needs **no extra request**.
* `follow_versions` costs one extra recording lookup per track (only compilations by default);
  `beet firstreleasedate` makes one release lookup per album.
* `--candidates`: see [Work list – Requests](work-list.md#requests).
* `acoustid: adopt` adds, per suspect track on import and refresh, the requests listed under
  [AcoustID – Cost](acoustid.md#cost-of-adopt).
* AcoustID (`api.acoustid.org`, no key) is asked at most once per second - its limit is three per second.
* All requests go through beets' own MusicBrainz client, so beets' rate limit (1 request per second on the public
  server), retries, user agent and server settings from your `musicbrainz:` config apply. Filling a large library
  takes a while – that is intended. A failed lookup is logged and skipped, it never aborts an import; when
  MusicBrainz was not reachable the track is marked pending (see above).
