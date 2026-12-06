# beets-firstreleasedate

A [beets](https://beets.io) plugin that gives every track its own **song year**: the date its recording was first
released, as MusicBrainz knows it.

## The problem

A 1973 song on a 2000 best-of shows up as 2000. A sampler of 1930s blues shows up as 1997.

beets stores the date of the release you own (`year`) and of the album's first release (`original_year`), but
nothing per track ([beetbox/beets#1498](https://github.com/beetbox/beets/issues/1498), open since 2015). On
compilations, reissues and remasters, every song gets the year of the CD.

## What it does

* Stores the MusicBrainz `first-release-date` of each recording in its own field and file tag.
* Takes it from the lookup beets already makes on import: no extra requests for a normal album.
* Never touches `year`, `original_year` or the standard date tags. Album dates, paths and album grouping in players
  stay as they are.
* Drops impossible dates and marks doubtful ones. No guessing, no averages.
* For remixes and edits, follows the MusicBrainz link to the source recording and stores its date, too
  (compilations by default).
* Lists the MusicBrainz entries that need a merge or a link, with evidence, so you can fix the source
  (read-only).
* One command removes everything again.

## Install

Not on PyPI yet. Install from GitHub into the same Python environment as beets:

```sh
pip install git+https://github.com/Taruper/beets-firstreleasedate
```

With pipx:

```sh
pipx inject beets \
  git+https://github.com/Taruper/beets-firstreleasedate
```

Needs Python 3.10+ and beets 2.14+ with the `musicbrainz` plugin enabled.

## Minimal config

```yaml
plugins: musicbrainz firstreleasedate
```

That's all. New imports get the song year automatically.

## Options

Defaults:

```yaml
firstreleasedate:
  follow_versions: compilations
  acoustid: list
  max_work_recordings: 200
```

* **`follow_versions`** – follow "remix of" / "edit of" links to the source recording: `compilations`, `all` or
  `no`. One extra MusicBrainz request per track.
* **`acoustid`** – key-free AcoustID evidence. `list`: shown in the work list only. `adopt` (opt-in): give a
  suspect track an earlier date when the same audio and the same song by name agree. `off`: never ask. See [AcoustID](docs/acoustid.md).
* **`max_work_recordings`** – work list only: read at most this many recordings of a work (`0` = all).
* **`retry_pause`** (default `30`) – seconds before tracks whose lookup failed because MusicBrainz was not
  reachable are asked once more at the end of their album (`beet firstreleasedate`; on import only with
  `retry_on_import: yes`).

Details: [Usage and options](docs/usage.md).

## Usage

Fill an existing library (one MusicBrainz lookup per album):

```sh
beet firstreleasedate -n   # preview
beet firstreleasedate
```

Use the song year:

```sh
beet ls recording_first_release_year:1970..1979
beet ls -f '$recording_first_release_year $title'
```

Find what to fix at MusicBrainz:

```sh
beet firstreleasedate --candidates
```

Undo (fields and file tags):

```sh
beet firstreleasedate --remove
```

Run `beet firstreleasedate` after `mbsync`, too: `mbsync` does not follow remix/edit links.

MusicBrainz down or overloaded? Tracks it could not answer are marked `recording_first_release_pending` (database
only) - never treated as "no date". Later:

```sh
beet firstreleasedate --pending
```

### Resolved suspect marks

A suspect mark is not meant to stay open forever. With `acoustid: adopt` the plugin researches suspect tracks; when
the answer is definite - the complete search finds no earlier recording of the same artists and title, and none of
the track's ISRCs was assigned before its date - it sets `recording_first_release_checked = no earlier recording`. An
undecided answer (search incomplete, MusicBrainz or AcoustID not reachable) keeps what is stored; the mark is removed
when the track is no longer suspect, gets an original date, or an earlier recording (or ISRC year) turns up.

Checked a track yourself? Confirm it - the plugin never writes or removes this field, and skips the adoption research
for the track (no AcoustID/MusicBrainz adoption requests, stored values stay):

```sh
beet modify recording_first_release_confirmed=1 artist:'The Heptones' title:'Young, Gifted and Black'
```

`beet firstreleasedate` counts, next to `suspect`, how each suspect track is resolved: `confirmed` (by you), `dated`
(an earlier original date was found - adopted, linked at MusicBrainz or read from the file), `checked` (research found
nothing earlier) and `open` (the rest); `--candidates` marks checked/confirmed tracks. The open ones:

```sh
beet ls recording_first_release_suspect:1 '^recording_first_release_checked::.' '^recording_first_release_confirmed:1'     '^original_recording_first_release_date::.'
```

(`^` negates a term; `::.` matches any non-empty value, so a missing field counts as "not checked".)

A path format or smart playlist template that prefers the source of a remix: [Examples](docs/usage.md#examples).

## What it stores

* `recording_first_release_date` (and `_year`) – tag `RECORDING_FIRSTRELEASEDATE`. Same value as Picard's
  `%_recording_firstreleasedate%`.
* `original_recording_first_release_date` (and `_year`) – tag `ORIGINAL_RECORDING_FIRSTRELEASEDATE`. Only for a
  remix, edit or remaster linked to an earlier recording, or a date adopted via AcoustID.
* `recording_first_release_suspect` – `1` on a compilation when the date is not earlier than the compilation
  itself. Often a duplicate recording that is not merged at MusicBrainz yet.
* `recording_first_release_pending` (+ `_reason`) – `1` while a lookup failed because MusicBrainz was not reachable;
  database only, removed by the next successful run. See [Pending tracks](docs/usage.md#pending-tracks).
* `recording_first_release_checked` – `no earlier recording` when the research resolved a suspect mark;
  `recording_first_release_confirmed` – `1`, set by you. Both database only, see
  [Resolved suspect marks](#resolved-suspect-marks).

All fields: [How it works](docs/how-it-works.md#what-it-stores).

## How it decides

1. The recording's date comes with the release lookup beets makes anyway.
2. Later than the release you own: dropped.
3. On a regular album, later than the album's first release: dropped. This is usually a duplicate recording; players
   fall back to the album date.
4. On a compilation, not earlier than the compilation: kept, but marked suspect.
5. A remix or edit linked at MusicBrainz: the source's date is stored separately, only if strictly earlier.

Re-imports, `mbsync`, edge cases: [How it works](docs/how-it-works.md).

## Players

Navidrome (config change) and foobar2000 or MusicBee (custom columns) can show the tags. Jellyfin, Plex and Kodi only read the standard per-album date
tags. Navidrome config: [Players](docs/players.md).

## Limitations

* Only as good as MusicBrainz. An unmerged duplicate gives the compilation's year (marked suspect). A misdated
  bootleg gives a too-early date (work list class `S`).
* On a regular album, a bonus track first released on a later deluxe edition shows the album's year.
* A remix source is only found when the link exists at MusicBrainz.
* Uses beets internals (the `mb_track_extract` event, `beetsplug._utils.musicbrainz`, `Item._media_tag_fields`). A
  future beets release may need a plugin update.
* AcoustID: the plugin only uses `track/list_by_mbid`, with no key and no fingerprinting. AcoustID's announced key
  requirement from 1 January 2027 is for `/v2/lookup` (used by beets' `chroma` plugin). If AcoustID ever refuses the
  plugin's requests, it simply goes on without AcoustID evidence. See [AcoustID](docs/acoustid.md).

## More

* [Work list classes](docs/work-list.md) (`--candidates`)
* [Compared to oldestdate, recordingdate, yearfixer](docs/comparison.md)
* [Changelog](CHANGELOG.md)

## Development

```sh
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
```

The tests need no network and no music library. `tests/conftest.py` points `BEETSDIR` at an empty temporary
directory, so your own beets configuration is never read.

## License

[MIT](LICENSE) © 2026 Taruper
