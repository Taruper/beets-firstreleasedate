# beets-firstreleasedate

A [beets](https://beets.io) plugin that gives every track its own **song year**: the MusicBrainz
`first-release-date` of the recording.

Compilations, best-ofs and reissues make every song look as old as the CD: a 1973 song on a 2000 best-of shows up
as 2000, a sampler of 1930s blues as 1997. beets stores two dates – the release you own (`year`) and the first
release of the release group (`original_year`) – but nothing per track.

MusicBrainz already has the missing piece: every recording carries a `first-release-date`, and it is part of the very
release lookup beets makes on import and `mbsync`. beets reads it but drops it
([beetbox/beets#1498](https://github.com/beetbox/beets/issues/1498), open since 2015). This plugin keeps it.

## Installation

```sh
pip install beets-firstreleasedate
```

Install it into the same Python environment as beets (with pipx: `pipx inject beets beets-firstreleasedate`).

Requirements: Python 3.10+, beets 2.14 or newer with the built-in `musicbrainz` plugin enabled.

## Configuration

Enable the plugin in your beets `config.yaml`:

```yaml
plugins: musicbrainz firstreleasedate

firstreleasedate:
  follow_versions: compilations   # compilations (default) | all | no
```

| Option | Default | Meaning |
| --- | --- | --- |
| `follow_versions` | `compilations` | Follow MusicBrainz "remix of" / "edit of" / "remaster of" links to the source recording. `compilations`: only on compilations; `all`: on every album; `no`: never. Costs one extra MusicBrainz request per track. |

## What it stores

| Field (flexible, typed) | File tag | Meaning |
| --- | --- | --- |
| `recording_first_release_date` / `_year` | `RECORDING_FIRSTRELEASEDATE` | MusicBrainz `first-release-date` of this recording – the same value as Picard's `%_recording_firstreleasedate%` |
| `original_recording_first_release_date` / `_year`, `mb_original_recordingid` | `ORIGINAL_RECORDING_FIRSTRELEASEDATE` | only if this recording is a remix / edit / remaster **of** an earlier recording (MusicBrainz relationship): the first release of that source |
| `recording_first_release_suspect` | – | `1` on compilations when the date equals the compilation's own date (often an unmerged recording at MusicBrainz) |
| `recording_version_unlinked` | – | `1` when the recording calls itself a remix/edit/remaster (MusicBrainz disambiguation) but has no link to its source yet |

The `*_year` fields are computed from the dates (never stored), so they always agree with the date and the file tag;
`0` means unknown, like beets' own `year`, and is shown as empty text. Dates keep the precision MusicBrainz has:
`1984-11-13`, `1985-07` or `1985`.

Tags: Vorbis/FLAC/APE as above, ID3 `TXXX:<name>`, MP4 `----:com.apple.iTunes:<name>`, ASF `beets/<name>`.
`year`, `original_year`, DATE, YEAR and ORIGINALDATE are **never** changed, so album dates, paths and album grouping
in players stay exactly as before.

### Plausibility checks

The plugin never invents or "corrects" a date, it only drops impossible ones and marks doubtful ones:

* no date at MusicBrainz → fields stay empty (players fall back to the album's original date);
* later than the release you own → dropped;
* on a regular (non-compilation) album: later than the album's first release → dropped (typically a recording listed
  separately at MusicBrainz, e.g. a CD-era track "first released" ten years after the LP); the player falls back to
  the album's original date;
* on a compilation: same date as the compilation's own first release → kept, but marked
  `recording_first_release_suspect`;
* version links are only used when the source came out strictly earlier; live recordings and covers are different
  performances and are not redirected.

## Usage

* **Import:** dates are filled automatically (no extra request – the value is part of the release lookup beets
  already makes). Version links are looked up after the match is chosen (`import_task_apply`), never for every
  search candidate.
* **Existing library:** `beet firstreleasedate [-n] [QUERY]` – one release lookup per album (singletons: one recording
  lookup each); only this plugin's fields and tags change, a second run changes nothing. `-n` / `--pretend` only shows
  what would change.
* **Undo:** `beet firstreleasedate --entfernen [-n] [QUERY]` removes all fields of the plugin from the database and
  deletes its tags from the files (beets' `modify field!` only clears the database); running the fill again restores
  everything.
* **MusicBrainz work list:** `beet firstreleasedate --kandidaten [--alle] [QUERY]` lists every suspect track and every
  unlinked remix/edit together with earlier recordings of the same title by the same artist and similar length (and
  recordings sharing an ISRC) – candidates for a merge or a "remix of" relationship at MusicBrainz. Read-only: it never
  edits MusicBrainz, a human decides. After the edit, `beet firstreleasedate` picks up the new data.
* `beet write` works for the plugin's tags (beets normally compares only its own fixed fields when deciding what to
  write; the plugin registers its two tags there).

### Examples

```sh
# fill the whole library, preview first
beet firstreleasedate -n
beet firstreleasedate

# songs first released in the 1970s, whatever CD they are on
beet ls recording_first_release_year:1970..1979

# show the song year next to each track
beet ls -f '$recording_first_release_year  $artist - $title' album:'Greatest Hits'

# remove everything this plugin wrote for one album
beet firstreleasedate --entfernen album:'Greatest Hits'
```

Song year in path formats or smart playlists, preferring the source of a remix:

```
%if{$original_recording_first_release_year,$original_recording_first_release_year,$recording_first_release_year}
```

## Players

| Player | Works? | How |
| --- | --- | --- |
| Navidrome (and its clients: Symfonium, Feishin, …) | yes | `navidrome.toml`, full rescan afterwards (see below) |
| foobar2000, MusicBee | yes | custom columns reading the tags |
| Jellyfin, Plex, Kodi, Symfonium local mode | no | they only read the standard date tags per album |

```toml
[Tags.RecordingDate]
Aliases = ['original_recording_firstreleasedate', 'txxx:original_recording_firstreleasedate',
           '----:com.apple.itunes:original_recording_firstreleasedate',
           'recording_firstreleasedate', 'txxx:recording_firstreleasedate',
           '----:com.apple.itunes:recording_firstreleasedate']
[Tags.ReleaseDate]
Aliases = ['tdrl', 'releasedate', '©day', 'wm/year', 'year', 'tdrc', 'date', 'icrd']
```

The first alias found wins; without either tag Navidrome falls back to the album's original date (so a 1993 CD of a
1973 album shows 1973 per song instead of 1993), and the release date (DATE) stays available as "release date".

Reaching Jellyfin, Plex or Kodi would mean overwriting DATE/ORIGINALDATE per track, which breaks album dates there,
so the plugin deliberately does not do that.

## Network and MusicBrainz rate limit

* On import and `mbsync` the plugin needs **no extra request**.
* `follow_versions` costs one extra recording lookup per track (only compilations by default); `beet firstreleasedate`
  makes one release lookup per album; `--kandidaten` makes one search plus ISRC lookups per listed track.
* All requests go through beets' own MusicBrainz client, so beets' rate limit (1 request per second on the public
  server), user agent and server settings from your `musicbrainz:` config apply. Filling a large library takes a
  while – that is intended. A failed lookup is logged and skipped, it never aborts an import.

## Limitations

* Only as good as MusicBrainz: an unmerged duplicate recording gives the compilation's year (flagged as suspect), a
  missing date gives no value.
* On regular albums a bonus track first released on a later deluxe edition shows the album's year (the check cannot
  tell it apart from a separately listed duplicate).
* Remixes, edits and remasters are separate recordings at MusicBrainz; their source is only found when the
  relationship is entered there (`recording_version_unlinked` lists the ones without).
* Uses beets internals (`beetsplug._utils.musicbrainz`, the `mb_track_extract` event, `Item._media_tag_fields`);
  a future beets release may require an update of the plugin.
* Command output and option names are currently German (`--entfernen` = remove, `--kandidaten` = candidates,
  `--alle` = all).

## Development

```sh
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
```

The tests need neither network nor a music library; `tests/conftest.py` points `BEETSDIR` at an empty temporary
directory so your own beets configuration is never read.

## License

[MIT](LICENSE) © 2026 Taruper

Originally developed as part of a personal CD-cataloguing project.
