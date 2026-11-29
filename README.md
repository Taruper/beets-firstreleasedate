# beets-firstreleasedate

A [beets](https://beets.io) plugin that gives every track its own **song year**: the MusicBrainz
`first-release-date` of the recording, filled in on import with **no extra MusicBrainz requests**.

Compilations, best-ofs and reissues make every song look as old as the CD: a 1973 song on a 2000 best-of shows up
as 2000, a sampler of 1930s blues as 1997. beets stores two dates – the release you own (`year`) and the first
release of the release group (`original_year`) – but nothing per track
([beetbox/beets#1498](https://github.com/beetbox/beets/issues/1498), open since 2015).

## Coming from beets issue #1498?

If your samplers, compilations and best-ofs put every song in the year of the CD, this is the short version:

1. `pip install beets-firstreleasedate` (into beets' environment) and add `firstreleasedate` to `plugins:` next to
   `musicbrainz`.
2. `beet firstreleasedate -n` shows what it would store for your existing library, `beet firstreleasedate` stores it
   (one MusicBrainz lookup per album). New imports get it automatically, at no extra cost.
3. Use the song year: `beet ls recording_first_release_year:1970..1979`, or in path formats / smart playlists
   `%if{$original_recording_first_release_year,$original_recording_first_release_year,$recording_first_release_year}`,
   or point your player at the tag (see [Players](#players)).
4. Where MusicBrainz itself is wrong (a compilation track that was never merged with the original recording),
   `beet firstreleasedate --candidates` lists the evidence and what to edit there.

Your `year`, `original_year` and album dates stay exactly as they are.

## Why this plugin

MusicBrainz already has the missing piece: every recording carries a `first-release-date` – the earliest date of
any release that contains it. It is part of the very release lookup beets makes on import and `mbsync`; beets reads
it and drops it. This plugin keeps it, checks it, and stores it next to beets' own dates:

* **fast** – the date comes with the lookup beets makes anyway; a whole album costs zero additional requests;
* **non-destructive** – `year`, `original_year`, DATE, YEAR and ORIGINALDATE are never touched, so album dates,
  paths and album grouping in players stay as they are; `beet firstreleasedate` and `--remove` write only the
  plugin's own two tags into your files and leave every other tag alone; everything can be removed again with one
  command;
* **careful** – impossible dates are dropped, doubtful ones are marked instead of "corrected"; no guessing, no
  averages, no dates taken from other artists' recordings;
* **repeatable** – the same MusicBrainz data always gives the same result; a second run changes nothing;
* **helps fix the source** – a read-only work list points at the MusicBrainz entries that need a merge or a link,
  with evidence and links, so the next import (yours and everybody else's) is right.

## How it works

1. **On import / `mbsync`:** the `musicbrainz` plugin hands every raw recording to the `mb_track_extract` event; the
   plugin keeps its `first-release-date` (`1984-11-13`, `1985-07` or `1985` – the precision MusicBrainz has).
2. **Plausibility check** on the album data before it is applied (`albuminfo_received`):
   * later than the release you own → dropped (impossible);
   * on a regular album, later than the album's first release → dropped: almost always the same song listed as a
     separate recording at MusicBrainz (a CD track "first released" ten years after the LP). Players then fall back
     to the album's original date, which is right for such a track;
   * on a compilation, the same as or later than the compilation's own first release date (partial dates count as
     "could be the same": `2000` vs. `2000-05-12`) → kept but marked `recording_first_release_suspect`: usually a
     recording that is not merged with the original at MusicBrainz yet.
3. **Remixes and edits** are separate recordings at MusicBrainz with their own, later date. After the match is chosen
   (`import_task_apply`, never for every search candidate) the plugin follows "remix of" / "edit of" links – and the
   deprecated "remaster of" link, which joins a remaster to the same, earlier recording – to the earliest source and
   stores that date separately (`original_recording_first_release_date`). This costs one recording lookup per track
   and is on for compilations only by default (`follow_versions`). The deprecated "first track release" link is
   **not** used for the date, see [below](#why-first-track-release-is-only-a-hint). Two guards keep a wrong
   "original" out: it must be **strictly earlier** than the recording's own date (players show the original first,
   so a later or equal one would show a wrong year), and without an own date there is no original at all.
4. **Re-import / refresh:** a value the new match no longer supports is removed from the database *and* from the
   file, so `beet update` cannot bring it back. On a re-import (`beet import -L`, or the same files again) beets
   copies the old flexible fields back after the new match is applied; the plugin re-applies its decisions in an
   import stage right after that, before the files are written.
5. **`mbsync`:** beets applies the new release data and the plugin drops what the new data no longer has (a removed
   date, a stale suspect mark, an original that is no longer earlier than the new date) - no extra request. mbsync
   does **not** follow version links (that would cost one request per track) and gives singletons no such check, so
   run `beet firstreleasedate` after `mbsync`: it refreshes everything for the same single lookup per album.
6. **Removed tags:** the plugin only deletes tags it removed itself, never one written by Picard or by hand. Which
   ones are still to be deleted is kept in the database (`firstreleasedate_clear_tags`) until a write of the file
   succeeds, so a locked file or `import.write: no` cannot leave a stale tag behind for good; the next write (any
   `beet write`, import, `mbsync`, or `beet firstreleasedate`, which retries on its own) finishes the job.

Only tracks matched with MusicBrainz are handled (`data_source` MusicBrainz, or empty for old imports). Discogs,
Spotify and other sources also store their ids in `mb_trackid`/`mb_albumid`; the plugin never sends those to
MusicBrainz and leaves their fields and tags alone. Exception: a track that is **re-imported** with another source
after it was matched with MusicBrainz loses this plugin's fields (and its tags on the next write) - they described
the MusicBrainz recording, not the new match.

### Why "first track release" is only a hint

Old MusicBrainz data sometimes links two recordings with the relationship "first track release" (from the earliest
copy to a later one). MusicBrainz has deprecated it: it was used for recordings that are **identical**, and identical
recordings should simply be merged into one. Taking the earlier copy's date over such a link would hide the real
problem and depend on a relationship MusicBrainz no longer wants. So the plugin leaves the date alone and lists the
track in the work list as class `M` ("linked as identical, merge at MusicBrainz"). Once the two entries are merged,
the merged recording's own first release date is the earliest one, and the next `beet firstreleasedate` (or
re-import) picks it up without any link.

"remaster of" is deprecated for the same reason but keeps working: a remaster is the same recording, so its source's
date is the right song year; it is also listed as class `M` so it can be merged.

## Compared to other plugins

All of them tackle the same issue; they make different trade-offs. In short:

| | firstreleasedate | [oldestdate](https://github.com/kernitus/beets-oldestdate) | [recordingdate](https://github.com/tweitzel/beets-recordingdate) | [yearfixer](https://github.com/adamjakab/BeetsPluginYearFixer) |
| --- | --- | --- | --- | --- |
| Source of the date | recording's `first-release-date` (+ remix/edit source) | oldest date among the recordings of the **work** (several approaches in forks) | oldest release of the recording + linked recordings | first release date from MusicBrainz, else **mean** year of album/artist |
| Extra requests on import | none (version links: 1 per compilation track) | several per track | several per track | no import hook (command only) |
| Changes `year`/DATE | never | optional | optional | yes (`year`, `original_year`) |
| Finds unmerged older duplicates | flags them, lists evidence (`--candidates`) | yes, via the work – can also pick up re-recordings, live or cover versions | partly, via links | no |
| Status | maintained, beets 2.14+ | original last active 2023 (beets 1.6); active forks | abandoned by its author | last active 2024 |

* **oldestdate** (and its forks by djhibee and MacGyverr) goes through the work, so it also finds an older recording
  that MusicBrainz has not merged yet – the case this plugin only flags. The price is many requests per track and a
  risk of too-early dates where the same work was recorded again (re-recordings, live versions with missing
  attributes, classical works). If you want `year` itself rewritten, oldestdate does that and this plugin won't.
* **recordingdate** pioneered the idea and the `recording_*` fields; its author points to oldestdate today.
* **yearfixer** fills gaps in `year`/`original_year` library-wide; its fallback averages years of neighbouring
  tracks, which is useful for sorting but not a release date.

This plugin is the conservative choice: the date MusicBrainz states for exactly the recording you have, checked for
plausibility, with a work list to make MusicBrainz better where that date is wrong.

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
  max_work_recordings: 200        # --candidates only; 0 = no limit
```

| Option | Default | Meaning |
| --- | --- | --- |
| `follow_versions` | `compilations` | Follow MusicBrainz "remix of" / "edit of" (and the deprecated "remaster of") links to the source recording. `compilations`: only on compilations; `all`: on every album; `no`: never. Costs one extra MusicBrainz request per track. The same tracks are checked for deprecated duplicate links (class `M`) in `--candidates`. |
| `max_work_recordings` | `200` | Work check in `--candidates`: read at most this many recordings of a work (100 per request). Standards and classical works have thousands; the list says when a work was cut off. `0` reads all. |

## What it stores

| Field (flexible, typed) | File tag | Meaning |
| --- | --- | --- |
| `recording_first_release_date` / `_year` | `RECORDING_FIRSTRELEASEDATE` | MusicBrainz `first-release-date` of this recording – the same value as Picard's `%_recording_firstreleasedate%` |
| `original_recording_first_release_date` / `_year`, `mb_original_recordingid` | `ORIGINAL_RECORDING_FIRSTRELEASEDATE` | only if this recording is a remix / edit / remaster **of** an earlier recording (MusicBrainz relationship): the first release of that source |
| `recording_first_release_suspect` | – | `1` on compilations when the date is the same as or later than the compilation's own date (often an unmerged recording at MusicBrainz) |
| `recording_version_unlinked` | – | `1` when the recording calls itself a remix/edit/remaster (MusicBrainz disambiguation) but has no link to its source yet |
| `firstreleasedate_clear_tags` | – | bookkeeping: tags the plugin removed from the database that still have to be deleted from the file (set until a write succeeds) |

The `*_year` fields are computed from the dates (never stored), so they always agree with the date and the file tag;
`0` means unknown, like beets' own `year`, and is shown as empty text.

Tags: Vorbis/FLAC/APE as above, ID3 `TXXX:<name>`, MP4 `----:com.apple.iTunes:<name>`, ASF `beets/<name>`.

## Usage

* **Import:** dates are filled automatically, see [How it works](#how-it-works).
* **Existing library:** `beet firstreleasedate [-n] [QUERY]` – one release lookup per album (singletons: one recording
  lookup each); only this plugin's fields and tags change, a second run changes nothing. `-n` / `--pretend` only shows
  what would change. Tracks are found on the release like beets' `mbsync` does it (release track id, else recording
  id, several copies of a recording told apart by disc and track number); a track that is not on the release as
  MusicBrainz has it now (re-entered tracklist, merged release) is skipped and counted as `unmatched` - its values
  stay, unknown is not "no date". Albums from other data sources are counted (`other_source`) and skipped. The last
  line is a summary: `FIRSTRELEASEDATE-RESULT albums=…, tracks=…, changed=…, no_date=…, suspect=…, original=…,
  other_source=…, unmatched=…` (plus `lookup_failed=…` when a MusicBrainz request failed - stored values are then
  kept - and `tag_retry=…` when a tag deletion that failed earlier was written again). Run it after `mbsync`, too.
* **Undo:** `beet firstreleasedate --remove [-n] [QUERY]` removes all fields of the plugin from the database and
  deletes its tags from the files (beets' `modify field!` only clears the database); running the fill again restores
  everything.
* **MusicBrainz work list:** `beet firstreleasedate --candidates [--all] [--status] [QUERY]` – read-only, it never
  changes a field, a file or MusicBrainz; a human decides and edits. Each entry has a class, the evidence, what the
  MusicBrainz guidelines say to do, and links:

  | Class | Evidence |
  | --- | --- |
  | `A` | another recording with the same ISRC came out in an earlier year – almost certainly a duplicate |
  | `B1` / `B2` | same artist and title, earlier year, length within ±2 s (`B1`) or ±3–5 s / unknown (`B2`, only with `--all`) |
  | `W` | same work, credited to exactly the same artists, earlier year, length within ±5 s, not marked live/cover/partial/instrumental/medley at MusicBrainz, no music video, no re-recording ("… 's Version") |
  | `V` | remix/edit/remaster without a link to its source |
  | `M` | linked as identical, merge at MusicBrainz: an earlier copy is linked with the deprecated "first track release" or "remaster" relationship. Checked for the tracks whose version links are followed (`follow_versions`) and tracks with a stored source |
  | `S` | the date only comes from Bootleg, Promotion or Pseudo-Release releases (MusicBrainz counts every status except Cancelled); shows the earliest regular date. Checked for tracks older than their regular album; `--status` checks every track of the query |
  | `I` | an ISRC of the track was assigned in an earlier year than its stored first release date; shows the ISRC year, the stored date and `https://musicbrainz.org/isrc/<ISRC>`. Checked for **every** track of the query, without any request (see below) |

  `C` (own version), `E` (earlier only in the same year) and `D` (nothing earlier – usually really first released
  there) are counted, not listed; the last line counts every class (`CANDIDATES-RESULT A=…, …, failed=…,
  too_many_releases=…`). `failed` counts tracks whose check could not be completed because a MusicBrainz request
  failed (nothing is concluded from half the evidence - run it again); `too_many_releases` counts tracks with more
  than 300 releases, whose status check (`S`) is skipped and shown as `[S?]`. After the edit at MusicBrainz,
  `beet firstreleasedate` picks up the new data.

  **Class `I` - the ISRC year.** Characters 6-7 of an ISRC (`SE-AYD-74-15011`) are the year the code was assigned
  (`YY`; read as 19YY when above 30, else 20YY - a heuristic: ISRCs exist since 1986, older recordings got their
  codes later; a code dated in the future is ignored). The track's ISRCs come from beets' `isrc` field (several
  separated by `;`). When the earliest ISRC year is before the year of the stored first release date, the track is
  listed. Example: ABBA "Waterloo (German version)", ISRC `SEAYD7415011`, stored 1992 - the song came out in 1974.
  The ISRC page lists every recording with that code; the usual fix is merging duplicate recordings or adding the
  missing earlier release. The ISRC year is the **assignment** year, not a release date: a recording made in 1974
  but first released in 1992 is rightly 1992. It is evidence to check, never applied to any date.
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

# what to fix at MusicBrainz for one compilation
beet firstreleasedate --candidates album:'Greatest Hits'

# remove everything this plugin wrote for one album
beet firstreleasedate --remove album:'Greatest Hits'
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
  makes one release lookup per album.
* `--candidates` per listed suspect track: one search, one ISRC lookup plus one per ISRC (max. 3), and the work's
  recordings (100 per request, up to `max_work_recordings`, each work only once); one recording lookup per track
  in `follow_versions` scope (compilations by default) for class `M`; one to three release browses per track for
  class `S`. Class `I` needs no request at all.
* All requests go through beets' own MusicBrainz client, so beets' rate limit (1 request per second on the public
  server), retries, user agent and server settings from your `musicbrainz:` config apply. Filling a large library
  takes a while – that is intended. A failed lookup is logged and skipped, it never aborts an import.

## Edge cases

| Case | What happens |
| --- | --- |
| Single (or digital pre-release) before the album | the single's date – earlier than the album, correct by definition. The song year may be the year before the album. |
| Bonus track first released on a later deluxe edition | regular album: dropped (falls back to the album's date, see Limitations); compilation: kept and marked suspect |
| Re-recordings ("Taylor's Version"), live albums | separate recordings at MusicBrainz with their own, correct date; never redirected to the original |
| Remasters | the same recording at MusicBrainz – the original date, nothing to do |
| Two entries linked with "first track release" | the recording's own date, no automatic source date; `--candidates` class `M` asks for a merge, after which the date is right |
| Unmerged duplicate on a compilation | the compilation's date, marked suspect; `--candidates` lists the evidence |
| Misdated bootleg or early promo | too-early date; `--candidates` class `S` finds it on regular albums |
| Classical / multi-movement works | each movement is its own recording; the date is that recording's first release. Work check capped. |
| No date at MusicBrainz | no value; players fall back to the album date |
| Discogs, Spotify, … matches | skipped, nothing changed |
| Re-matched from MusicBrainz to Discogs & co. (re-import) | this plugin's fields are removed, its tags on the next write |
| Track no longer on the release (re-entered tracklist, merged release) | `beet firstreleasedate` skips it (`unmatched`), nothing is removed |
| `mbsync` | updates, adds and removes dates and suspect marks of albums; no version links - run `beet firstreleasedate` afterwards |
| `beet update` | reads the tags back; a date the plugin removed is also gone from the file |
| Locked file, `import.write: no` | the removed tag stays in the file until the next successful write, which deletes it (the database remembers it) |
| ISRC from 1974, first release 1992 | listed as class `I` to check; nothing is changed |

## Limitations

* Only as good as MusicBrainz: an unmerged duplicate recording gives the compilation's year (flagged as suspect), a
  missing date gives no value, a misdated bootleg gives a too-early date (class `S`).
* On regular albums a bonus track first released on a later deluxe edition shows the album's year (the check cannot
  tell it apart from a separately listed duplicate).
* Remixes and edits are separate recordings at MusicBrainz; their source is only found when the relationship is
  entered there (`recording_version_unlinked` lists the ones without).
* `mbsync` does not follow version links and does not check singletons: an original date stays (unless the new
  own date rules it out) until the next `beet firstreleasedate` (the same single release lookup per album) or
  re-import. Run `beet firstreleasedate` after `mbsync`.
* The work check only sees recordings linked to a work, and for huge works only the first `max_work_recordings`.
  Its evidence (`W`) is a reason to look, not a proof: same artist, same work and similar length can still be a
  different take.
* With `import.write: no` (or a locked file), a removed date stays in the file until a write succeeds
  (`beet write`, `beet firstreleasedate` with writing on, or `--remove`); until then `beet update` reads it back.
* Class `I` relies on labels assigning ISRCs as the standard says; the century is a heuristic (YY above 30 = 19YY).
* Uses beets internals (`beetsplug._utils.musicbrainz`, the `mb_track_extract` event, `Item._media_tag_fields`);
  a future beets release may require an update of the plugin.

### Ideas, not done on purpose

* **Using the work on import** to pick an older recording automatically: would need several requests per track and
  can pick re-recordings or live takes – it stays an evidence list.
* **Excluding Bootleg/Promotion dates automatically:** MusicBrainz counts them on purpose (a promo before the street
  date is a real first release); the plugin points at them instead of second-guessing.
* **Protecting hand-edited values from refresh:** errors are better fixed at MusicBrainz, where they help everybody.
* **Taking dates over "first track release" links:** see
  [above](#why-first-track-release-is-only-a-hint) – a merge at MusicBrainz fixes it for everybody.

## Development

```sh
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
```

The tests need neither network nor a music library; `tests/conftest.py` points `BEETSDIR` at an empty temporary
directory so your own beets configuration is never read, and MusicBrainz is replaced by a fake client.

## License

[MIT](LICENSE) © 2026 Taruper

Originally developed as part of a personal CD-cataloguing project.
