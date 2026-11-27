# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
- Undo with `beet firstreleasedate --entfernen`: removes the plugin's fields and file tags.
- Read-only MusicBrainz work list `beet firstreleasedate --kandidaten [--alle]` with evidence classes (same ISRC,
  same title/artist/length, unlinked remix).
- `beet write` picks up changes to the plugin's tags.

[Unreleased]: https://github.com/Taruper/beets-firstreleasedate/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Taruper/beets-firstreleasedate/releases/tag/v0.1.0
