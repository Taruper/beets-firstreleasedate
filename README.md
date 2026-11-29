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
   `beet firstreleasedate --candidates` lists the evidence and what to edit there - including a shared AcoustID with
   the earlier recording, without any API key. If you want such tracks to show the earlier year right away,
   `acoustid: adopt` does that when two independent signals agree (see [AcoustID evidence](#acoustid-evidence)).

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

## AcoustID evidence

Compilations often get a fresh MusicBrainz recording that nobody has merged with (or linked to) the old original - the
track is marked suspect and shows the compilation's year. [AcoustID](https://acoustid.org) knows which MusicBrainz
recordings sound the same: every recording has a set of AcoustID track ids (audio fingerprints people submitted). When
the compilation recording and an earlier recording of the same artist share one, it is very likely the same audio.

* **No key, no fingerprinting, never required.** The plugin only asks AcoustID which track ids are linked to the
  recordings MusicBrainz already names (`track/list_by_mbid`, up to 10 recording ids per request - the track and
  9 earlier recordings take one request, 11 ids take two -, at most one request per second, 10 s timeout, answers
  cached per run). Your files are not fingerprinted and no API key is needed. When AcoustID is slow or down
  (timeout, HTTP 429, 5xx, an incomplete or unexpected answer) there is simply no AcoustID evidence - logged once,
  never a failed check, never a lost value; after three failures the run goes on without AcoustID (and `adopt` stops
  asking MusicBrainz for it, too).
* **beets' `chroma` plugin** asks AcoustID as well during import (fingerprint lookups with its own key); this
  plugin's requests come on top of those and keep their own limit of one per second.
* **Any length - in the work list.** A shared AcoustID catches trimmed re-releases that no length rule sees: Mac
  Miller's "Cold Feet" on the 2022 "I Love Life, Thank You" is the 2011 mixtape audio, 17 s shorter (shared AcoustID
  `01fb091e`). Such a track is listed (`F`, "add edit of"), never adopted: adoption needs the same length.
* **What it found on a real library** (10,097 tracks, 37 compilation tracks with a later year, 28 of them with an
  earlier matching recording at MusicBrainz): a shared AcoustID caught 6 cases with no false positive; "same artist,
  same title, length ±2 s" caught 16 with one false positive (a later re-recording); work and ISRC caught none.

`acoustid` (option, default `list`):

| Value | What happens |
| --- | --- |
| `list` | `--candidates` compares a doubtful track with earlier recordings of the same artist and title and shows a shared AcoustID as evidence (class `F`). Nothing is stored. |
| `adopt` | Like `list`, and on import and `beet firstreleasedate` a **suspect** track gets the earlier recording's date as original when the rule below holds. |
| `off` | AcoustID is never asked. |

**The adoption rule: two independent signals.** A date is only adopted when the same audio (a shared AcoustID track
id) **and** the same song by name (exactly the same artist MBIDs, the same title including the notes in brackets)
point at the same earlier recording - and all of these hold:

* the track is marked suspect (a compilation date that is not earlier than the compilation) and does not call itself
  a remix, edit, mix or remaster (those belong linked at MusicBrainz, see `V`);
* every recording of the same base title credited to at least one of the track's artists that shares the AcoustID -
  whatever its year, title notes or further artists, "Song (1998 re-recording)" as much as a later "Song" with the
  disambiguation "re-recording" or a "Song" credited "feat. X" - has the same
  disambiguation (compared without case and punctuation) and exactly the same version words as the track (live,
  demo, acoustic, instrumental, remaster, radio edit, single version, "1962 recording", "recorded 1975", "new
  recording", remake, studio, orchestra, a year, "... 's Version", ...). A single mis-submitted fingerprint can link
  a re-recording by the same artist, so anything else is treated as conflicting evidence, and nothing is adopted.
  This also means a remaster that shares the AcoustID blocks the adoption;
* the recording adopted from has a known length within ±5 s of the track's (a trimmed or extended release is an
  edit: listed as `F`, not adopted), and its date comes from an **Official** release (not only a Bootleg, Promotion
  or Pseudo-Release) at least one calendar year earlier than the track's own date;
* all recordings that qualify agree on the year, and no recording sharing the AcoustID that does not qualify
  (bootleg-only, another length) is from an earlier year; otherwise the track is only listed. That includes
  recordings outside the candidates: a "Song (From the film X)" from an earlier year with the same audio means the
  date to adopt is not the first release. When dates within that year differ or may be earlier ("1990" next to
  1990-05-01), only the year is adopted.
* The conflict check uses its own MusicBrainz search: the recordings of the track's **first** artist whose title
  contains the base title as a phrase (`arid:"…" AND recording:"…"`, up to 3 pages of 100; recordings credited to the
  other artists only take part when this search returns them, which can only add blocks). A title with punctuation
  inside a word is also searched without it, removed and replaced by a space ("Don't Let Me Down" also as "Dont Let
  Me Down" and "Don t Let Me Down" - MusicBrainz treats them as different titles, 404 against 2 recordings for The
  Beatles); the remaining gap: a track that is itself spelled without the punctuation does not find punctuated
  spellings. The search counts as complete only when MusicBrainz reports a valid count and exactly that many results
  were read. When MusicBrainz counts more results than were read, the extra results could only add conflicts: a
  conflict found in what was read (or "no earlier recording shares an AcoustID") is decided, an adoption is not. With
  more than 30 recordings of that title, only "no earlier candidate shares an AcoustID" is decided. Anything
  undecided is never adopted.

An adopted date is stored like a remix source: `original_recording_first_release_date`, `mb_original_recordingid`,
and the marker `original_recording_source = acoustid`; the tag `ORIGINAL_RECORDING_FIRSTRELEASEDATE` is written, so
players show it. MusicBrainz' own value (`recording_first_release_date`) is never changed. A relationship at
MusicBrainz always comes first. Adopted tracks are listed in `--candidates` as class `FA` ("adopted via AcoustID -
merge/link at MusicBrainz"): once the recording is merged or linked there, the next refresh takes MusicBrainz' own
data and drops the adopted value.

Every refresh (`beet firstreleasedate`, re-import) decides afresh, and an adopted value is only removed on a definite
answer: AcoustID answered and the two recordings no longer share a track, the track is no longer suspect, MusicBrainz
now has a relationship, the rule above no longer holds, or `acoustid` is set to `list` or `off`. When the search does
not return the stored source recording, it is looked up directly instead of being dropped (also on a re-import of the
same files: the plugin reads the stored source from the library row with the same path); a source recording that
MusicBrainz has deleted (404) is a definite answer, one merged into another recording is followed to it. When
MusicBrainz or AcoustID cannot be asked (or a release status cannot be told), the stored adopted value is kept while
the fresh data still marks the track suspect, and must still be at least a calendar year earlier; a
relationship-based original then follows MusicBrainz' answer, while an original date of unknown origin (a tag read
from the file, no source in the database) stays. A re-import onto **another** recording drops an adopted value it
cannot re-check. `mbsync` makes no requests; it drops an adopted value when the new data no longer marks the track
suspect or matches another recording. `--remove` removes the marker with all other fields.

Cost of `adopt` (suspect tracks only, on every import and refresh): the recording lookup (shared with
`follow_versions`), one phrase search request (up to three for titles with more than 100 recordings, e.g. Queen's
"Bohemian Rhapsody" with 205; a failed search is not repeated in the same run), a lookup of a stored source the
search missed, AcoustID requests for every recording of the same base title by one of the track's artists (10 ids
each, at most 30 recordings: up to 4 requests; over that, only the track and the earlier candidates) and one release
browse (up to 3 pages of 100) per earlier candidate sharing an AcoustID with the same length.

## Compared to other plugins

All of them tackle the same issue; they make different trade-offs. In short:

| | firstreleasedate | [oldestdate](https://github.com/kernitus/beets-oldestdate) | [recordingdate](https://github.com/tweitzel/beets-recordingdate) | [yearfixer](https://github.com/adamjakab/BeetsPluginYearFixer) |
| --- | --- | --- | --- | --- |
| Source of the date | recording's `first-release-date` (+ remix/edit source) | oldest date among the recordings of the **work** (several approaches in forks) | oldest release of the recording + linked recordings | first release date from MusicBrainz, else **mean** year of album/artist |
| Extra requests on import | none (version links: 1 per compilation track; `acoustid: adopt`: a search, AcoustID and release browses per suspect track) | several per track | several per track | no import hook (command only) |
| Changes `year`/DATE | never | optional | optional | yes (`year`, `original_year`) |
| Finds unmerged older duplicates | flags them, lists evidence (`--candidates`); optional adoption via AcoustID + title | yes, via the work – can also pick up re-recordings, live or cover versions | partly, via links | no |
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
  acoustid: list                  # list (default) | adopt | off
```

| Option | Default | Meaning |
| --- | --- | --- |
| `follow_versions` | `compilations` | Follow MusicBrainz "remix of" / "edit of" (and the deprecated "remaster of") links to the source recording. `compilations`: only on compilations; `all`: on every album; `no`: never. Costs one extra MusicBrainz request per track. The same tracks are checked for deprecated duplicate links (class `M`) in `--candidates`. |
| `max_work_recordings` | `200` | Work check in `--candidates`: read at most this many recordings of a work (100 per request). Standards and classical works have thousands; the list says when a work was cut off. `0` reads all. |
| `acoustid` | `list` | Key-free AcoustID evidence, see [AcoustID evidence](#acoustid-evidence). `list`: shown in `--candidates` (class `F`); `adopt`: also adopt the earlier date for suspect tracks when two independent signals agree; `off`: never ask AcoustID. Never required. |

## What it stores

| Field (flexible, typed) | File tag | Meaning |
| --- | --- | --- |
| `recording_first_release_date` / `_year` | `RECORDING_FIRSTRELEASEDATE` | MusicBrainz `first-release-date` of this recording – the same value as Picard's `%_recording_firstreleasedate%` |
| `original_recording_first_release_date` / `_year`, `mb_original_recordingid` | `ORIGINAL_RECORDING_FIRSTRELEASEDATE` | only if this recording is a remix / edit / remaster **of** an earlier recording (MusicBrainz relationship): the first release of that source; with `acoustid: adopt` also the date adopted from an earlier recording of the same audio |
| `recording_first_release_suspect` | – | `1` on compilations when the date is the same as or later than the compilation's own date (often an unmerged recording at MusicBrainz) |
| `recording_version_unlinked` | – | `1` when the recording calls itself a remix/edit/remaster (MusicBrainz disambiguation, or the notes in its title such as "(2020 remastered)") but has no link to its source yet |
| `original_recording_source` | – | `acoustid` when the original date was adopted via AcoustID (`acoustid: adopt`), not taken over a MusicBrainz relationship; absent otherwise |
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
  everything. A missing or unreadable file is counted as an error, but its database fields are removed anyway and
  its tags are deleted on the next successful write. Careful with an unmounted library (network share, external
  disk): the tags stay in the files until then, and a `beet update` before the next write reads them back into the
  database.
* **MusicBrainz work list:** `beet firstreleasedate --candidates [--all] [--status] [QUERY]` – read-only, it never
  changes a field, a file or MusicBrainz; a human decides and edits. Each entry has a class, the evidence, what the
  MusicBrainz guidelines say to do, and links:

  | Class | Evidence |
  | --- | --- |
  | `A` | another recording with the same ISRC came out in an earlier year – almost certainly a duplicate |
  | `F` | an earlier recording of the same artist and title shares an AcoustID with this one - very likely the same audio, at any length; says whether to merge (same length) or to add "edit of" (trimmed). Not with `acoustid: off` |
  | `FA` | the earlier date was adopted via AcoustID (`acoustid: adopt`) - merge or link at MusicBrainz; read from the library, no search or AcoustID request (only the class `M` lookup in `follow_versions` scope) |
  | `B1` / `B2` | same artist and title, earlier year, length within ±2 s (`B1`) or ±3–5 s / unknown (`B2`, only with `--all`). A candidate whose date only comes from a Bootleg, Promotion or Pseudo-Release never makes a `B1` (shown as `B2` with a note). For a version of its own ("acoustic", "mix", "live") only a candidate with the same version words counts |
  | `W` | same work, credited to exactly the same artists, earlier year, length within ±5 s, not marked live/cover/partial/instrumental/medley at MusicBrainz, no music video, no re-recording ("… 's Version") |
  | `V` | remix/edit/remaster without a link to its source |
  | `M` | linked as identical, merge at MusicBrainz: an earlier copy is linked with the deprecated "first track release" or "remaster" relationship. Checked for the tracks whose version links are followed (`follow_versions`) and tracks with a stored source |
  | `S` | the date only comes from Bootleg, Promotion or Pseudo-Release releases (MusicBrainz counts every status except Cancelled); shows the earliest regular date. Checked for tracks older than their regular album; `--status` checks every track of the query |
  | `I` | an ISRC of the track was assigned in an earlier year than its stored first release date; shows the ISRC year, the stored date and `https://musicbrainz.org/isrc/<ISRC>`. Checked for **every** track of the query, without any request (see below) |

  `C` (own version without an earlier one of the same kind), `E` (earlier only in the same year) and `D` (nothing
  earlier – usually really first released there) are counted, not listed; the last line counts every class
  (`CANDIDATES-RESULT A=…, …, failed=…, too_many_releases=…`). `failed` counts tracks whose check could not be
  completed because a MusicBrainz request failed (nothing is concluded from half the evidence - run it again);
  `too_many_releases` counts tracks with more than 300 releases, whose status check (`S`) is skipped and shown as
  `[S?]`. After the edit at MusicBrainz, `beet firstreleasedate` picks up the new data.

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
  recordings (100 per request, up to `max_work_recordings`, each work only once); release browses (up to 3 pages
  of 100 each) for the status of at most five `B1`/`F` candidates; AcoustID requests for up to 10 earlier
  recordings plus the track (10 ids per request, so usually one, at most two; none with `acoustid: off`); one
  recording lookup per track in `follow_versions` scope (compilations by default) for class `M`; one to three
  release browses per track for class `S`. Class `I` needs no request; class `FA` only the class `M` lookup.
* `acoustid: adopt` adds, per suspect track on import and refresh, the requests listed under
  [AcoustID evidence](#acoustid-evidence).
* AcoustID (`api.acoustid.org`, no key) is asked at most once per second - its limit is three per second.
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
| Trimmed re-release on a compilation (shared AcoustID, length differs by half a minute) | class `F` with "add edit of"; with `acoustid: adopt` the earlier date is adopted (class `FA`) |
| AcoustID slow, rate-limited or down | no AcoustID evidence, warned once; adopted values stay |
| Shared AcoustID, but candidates disagree on the year | listed (`F`), nothing adopted |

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
* AcoustID evidence only exists where people submitted fingerprints for **both** recordings: a compilation recording
  without any AcoustID (common for recent digital compilations) shows nothing, and different speed or pitch
  (reggae reissues) splits AcoustIDs. A shared AcoustID can also come from a wrongly submitted fingerprint - that is
  why adoption needs a second, independent signal and stays opt-in.
* Uses beets internals (`beetsplug._utils.musicbrainz`, the `mb_track_extract` event, `Item._media_tag_fields`);
  a future beets release may require an update of the plugin.

### Ideas, not done on purpose

* **Fingerprint lookups** (`/v2/lookup` with the files' own Chromaprint fingerprints) would find more, but need an API
  key and fingerprints in the library; not part of this version.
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
directory so your own beets configuration is never read, and MusicBrainz and AcoustID are replaced by fakes (a
real network request fails the test).

## License

[MIT](LICENSE) © 2026 Taruper

Originally developed as part of a personal CD-cataloguing project.
