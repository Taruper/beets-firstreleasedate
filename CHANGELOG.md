# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-11-28

### Added

- `--candidates`: work check (class `W`) – recordings of the same work credited to exactly the same artists, not
  marked live/cover/partial/instrumental/medley, no music videos or re-recordings, similar length, released earlier.
  At most `max_work_recordings` (new option, default 200) recordings per work.
- `--candidates`: class `M` ("linked as identical, merge at MusicBrainz") for recordings linked to an earlier copy
  with the deprecated "first track release" / "remaster" relationship. Checked for the tracks whose version links
  are followed (`follow_versions`, compilations by default) and for tracks with a stored source recording.
- `--candidates`: class `S` when a date only comes from Bootleg, Promotion or Pseudo-Release releases (MusicBrainz
  only leaves out Cancelled ones), with the earliest regular date; checked for tracks older than their regular
  album, `--status` checks every track of the query. Only on a complete release list.
- README: how it works, a quick start for people coming from beets issue #1498, comparison with oldestdate,
  recordingdate and yearfixer, edge cases, and why "first track release" is only a hint.

### Changed

- Everything is in English now: terminal output, summary lines (`FIRSTRELEASEDATE-RESULT`, `CANDIDATES-RESULT`,
  `REMOVE-RESULT`) and their counter names, log messages and help texts. Options renamed: `--kandidaten` →
  `--candidates` (the short option `-k` is gone), `--entfernen` → `--remove`, `--alle` → `--all`; `--status` and
  `-n` / `--pretend` stay. Stored field names and file tags are unchanged.
- The deprecated "first track release" relationship never sets the original date: it links two entries of the same,
  identical recording, which should be merged at MusicBrainz – after the merge the recording's own first release
  date is right. Such tracks are listed as class `M` instead, and a "remaster" recording linked this way is not
  reported as unlinked (`V`). "remaster of" keeps giving the source's date, as in 0.1.0.
- Compilation tracks are marked `recording_first_release_suspect` when their date is the same as **or later than**
  the compilation's own first release date, with partial dates counting as possibly the same (`2000` vs.
  `2000-05-12`); before, only exactly equal dates were marked.
- Tracks and albums from other data sources (`data_source` not MusicBrainz, e.g. Discogs, whose ids also land in
  `mb_trackid`/`mb_albumid`) are skipped on import, in `beet firstreleasedate` and in `--candidates`: no MusicBrainz
  requests, no warnings, fields and tags untouched.
- Music videos are never offered as merge candidates.

### Fixed

- A failed MusicBrainz request no longer counts as "no original recording": stored original dates (and their
  file tags) are kept instead of removed; the next refresh tries again.
- A date (or suspect mark, or version source) that a re-import or `beet firstreleasedate` no longer supports is
  removed from the file as well as from the database; before, the old tag stayed in the file and `beet update`
  brought it back. Tags the plugin did not remove itself (e.g. written by Picard) are left alone.

## [0.1.0] - 2026-11-27

First public release.

### Added

- Stores the MusicBrainz `first-release-date` of each recording as `recording_first_release_date` (plus computed,
  queryable `recording_first_release_year`) and writes it to the file tag `RECORDING_FIRSTRELEASEDATE`
  (Vorbis/FLAC/APE, ID3 `TXXX`, MP4 freeform, ASF) – filled on import and `mbsync` without extra requests.
- Plausibility checks: dates later than the owned release are dropped; on regular albums dates later than the
  album's first release are dropped; on compilations a date equal to the compilation's own date is marked
  `recording_first_release_suspect`.
- Follows MusicBrainz "remix of" / "edit of" / "remaster of" links (option `follow_versions`, default
  `compilations`) and stores the source's date as `original_recording_first_release_date` /
  `mb_original_recordingid` and tag `ORIGINAL_RECORDING_FIRSTRELEASEDATE`; flags unlinked versions as
  `recording_version_unlinked`.
- Command `beet firstreleasedate [-n] [QUERY]` to fill an existing library (one release lookup per album).
- Undo with `beet firstreleasedate --entfernen` (`--remove` since 0.2.0): removes the plugin's fields and file tags.
- Read-only MusicBrainz work list `beet firstreleasedate --kandidaten [--alle]` (`--candidates [--all]` since
  0.2.0) with evidence classes (same ISRC, same title/artist/length, unlinked remix).
- `beet write` picks up changes to the plugin's tags.

[Unreleased]: https://github.com/Taruper/beets-firstreleasedate/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/Taruper/beets-firstreleasedate/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Taruper/beets-firstreleasedate/releases/tag/v0.1.0
