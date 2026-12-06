# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.5.0] - 2026-12-06

### Added

- `acoustid: adopt` also accepts a shared **ISRC** as "the same audio": an earlier recording (e.g. the single) that
  carries one of the track's ISRCs (beets field `isrc`, or the ISRCs of its recording) is treated like one sharing an
  AcoustID track id - every other adoption rule is unchanged (same artists and title, same version words, length
  ±5 s, Official release, conflict check). The ISRCs come with the search results already read, no extra request. An
  adoption via ISRC is stored as `original_recording_source = isrc` (`acoustid` when both are shared).
- Resolved suspect marks (database only, never written into files):
  `recording_first_release_checked = no earlier recording` is set on a suspect track when the adoption research
  (`acoustid: adopt`) gives a definite answer that nothing earlier exists - the complete search has no earlier
  recording of the same artists and title, and none of the track's ISRCs was assigned before its date. An undecided
  answer (incomplete search, MusicBrainz or AcoustID not reachable) keeps what is stored; the field is removed when
  the track is no longer suspect, gets an original date, or a definite answer no longer supports it (import, re-import,
  `mbsync` and `beet firstreleasedate`). `recording_first_release_confirmed = 1` is the user's own decision (`beet
  modify`): the plugin never writes or removes it and skips the adoption research for such a track (stored values
  stay, no AcoustID/MusicBrainz adoption requests); the suspect mark is still computed.
- `beet firstreleasedate`: summary counters `confirmed`, `dated` (an earlier original date found), `checked` and `open` (the rest of the suspect tracks); the
  change line shows `(suspect, checked: ...)` / `(suspect, confirmed)`, and `--candidates` marks such tracks. README:
  query for the open suspect tracks.

### Changed

- A date of January 1st is stored and written as its year only (`2010-01-01` → `2010`): MusicBrainz editors use
  YYYY-01-01 as a placeholder when only the year is known, and the plugin never invents a day. This also applies to
  adopted dates. A refresh (`beet firstreleasedate`) rewrites such stored dates.
  Side effect, on purpose: a compilation track whose recording date was YYYY-01-01 in the compilation's own year is
  now marked suspect (the year may be the compilation's), like any other year-only date.
- Another version that shares an ISRC with the track (not only an AcoustID) now blocks an adoption.
- A remix/edit source dated January 1st of the track's own year is no longer taken as an earlier original (the
  day is a placeholder, so it is not provably earlier).
- The recording lookups now ask MusicBrainz for ISRCs as well (same requests, no extra cost).

## [0.4.0] - 2026-12-05

### Added

- Pending tracks: when a lookup fails because MusicBrainz is not reachable (connection error, timeout, HTTP 429 or
  5xx, also after the retries of beets' own client - never "not found" or an unexpected answer), the track is no
  longer left silently without a date. It keeps all stored values and gets the database-only flexible fields
  `recording_first_release_pending = 1` and `recording_first_release_pending_reason` (e.g. `MusicBrainz HTTP 503`).
  They are never written into files and are removed by the next run that decides the track (with a date, or
  definitely without one); a run that cannot decide for another reason (unexpected answer) leaves them. With
  `acoustid: adopt`, an AcoustID outage during the adoption step counts as well (`AcoustID HTTP 503`).
- Circuit breaker: after the first transient MusicBrainz failure in an album, its other requests are not made.
- `beet firstreleasedate` asks the failed tracks of an album (and the failed singletons) once more at the end of the
  album after `retry_pause` seconds, until the first failure; after a failed retry the next albums are not retried
  until one goes through.
- New options `retry_pause` (default `30` seconds, `0` retries at once) and `retry_on_import` (default `no`: the
  import marks failed tracks pending at once - safest for a large import during an outage).
- `beet firstreleasedate --pending`: shorthand for the query `recording_first_release_pending:1`.
- `beet firstreleasedate`: summary counter `pending` (always shown) and a last line such as `3 tracks still pending
  (MusicBrainz unreachable) - run again later: beet firstreleasedate --pending`; the import logs the same warning.

### Changed

- `beet firstreleasedate`: a query for track fields (`title:...`, `recording_first_release_pending:1`) now refreshes
  the matching tracks of albums (only those tracks); before, it only reached singletons. Album queries are
  unchanged.
- `beet firstreleasedate`: a release (or singleton recording) lookup that failed because MusicBrainz was not
  reachable is retried once after `retry_pause` and no longer reported as "release ... not found"; an unexpected
  error skips the album without touching it. The plugin asks beets' metadata source plugin directly for this and
  sends `albuminfo_received` / `trackinfo_received` itself; an error in such a listener skips the album (or raises
  with beets' `raise_on_error`), as beets does.

## [0.3.0] - 2026-11-29

### Added

- Key-free AcoustID evidence: `--candidates` compares the AcoustID track ids of a doubtful track's recording with
  those of earlier recordings of the same artist and title (any length) via one batched `track/list_by_mbid` request
  (no API key, no fingerprinting). A shared AcoustID is shown as extra evidence with a link to the AcoustID track and
  gives the new class `F` (merge when the lengths match, else add "edit of"). At most one request per second, answers
  cached per run, 10 s timeout; any failure (timeout, HTTP 429/5xx, an answer missing a requested recording or its
  track list, or otherwise unexpected) means no AcoustID evidence - in `list` mode as well -, warned once and never
  counted as a failed check.
- New option `acoustid: list | adopt | off` (default `list`). `off` never asks AcoustID.
- `acoustid: adopt` (opt-in): on import and `beet firstreleasedate`, a **suspect** track gets an earlier recording's
  date as original when two independent signals agree - a shared AcoustID track id and the same song by name (exactly
  the same artist MBIDs and title) - and: every recording of the same base title credited to at least one of the
  track's artists that shares the AcoustID (any year, any title notes, "feat." credits included) has the same
  normalised disambiguation and exactly the same version words (including "1962 recording", "new recording", remake,
  studio, orchestra, a year) and is not from an earlier year than the date adopted (the same year with another or
  partial date only reduces the adopted date to the year); the recording adopted from has a known length within ±5 s
  and a date from an Official release at least a calendar year earlier; and all qualifying recordings agree on the
  year. Trimmed re-releases stay class `F` (list only). The check uses its own phrase search (`arid:"…" AND
  recording:"…"`, first artist only, spellings without in-word punctuation OR-ed in ("Dont", "Don t" for "Don't"), up
  to 3 pages of 100, complete only when MusicBrainz' count is valid and read in full - beets' own search joins the
  terms with OR and finds a million recordings for a common title); with more results only a conflict (or "nothing
  shares an AcoustID") is decided, with more than 30 recordings of that title only "no earlier candidate shares an
  AcoustID" - anything else is never adopted. The work list keeps beets' search. Stored as
  `original_recording_first_release_date` + `mb_original_recordingid` with the new marker field
  `original_recording_source = acoustid`; MusicBrainz' own date field is never changed, and a MusicBrainz
  relationship always comes first.
- Adopted values are recomputed on every refresh and re-import and only removed on a definite answer (a stored source
  the search missed is looked up directly, also on a re-import of the same files; a deleted source is a definite
  answer, a merged one is followed). When AcoustID or MusicBrainz cannot be asked they are kept - but only on the
  same recording, only while the track is still suspect and at least a calendar year earlier; a relationship-based
  original then follows MusicBrainz' answer, an original date of unknown origin (file tag only) stays, on import and
  in `beet firstreleasedate` alike. `mbsync` drops an adopted value when the track is no longer suspect or matched
  with another recording, `--remove` removes the marker too. After three AcoustID failures in a run, `adopt` makes no
  further requests for it; an unexpected error in the adoption of one track is logged and never stops an import or
  refresh. Also with `acoustid: list` or `off`, a leftover adopted value is dropped on a refresh, at once when the
  track is no longer suspect.
- `--candidates`: class `FA` lists the tracks with a date adopted via AcoustID ("merge/link at MusicBrainz"), without
  a search or AcoustID request.
- `beet firstreleasedate`: summary counter `adopted` (only shown when a date was adopted), and "adopted via AcoustID"
  in the change line.

### Changed

- Version words in the notes of a recording's title ("America (2020 remastered)", "(The Gold mix - rough)", "- Radio
  Edit") now flag a remix/edit/remaster without a link (`recording_version_unlinked`, class `V`), not only the
  disambiguation. Words in the base title ("Mix It Up") never count.
- `--candidates`: a track that is a version of its own ("acoustic", "mix", "live", ...) is checked for an earlier
  candidate with exactly the same version words before it is counted as `C`; e.g. an identical acoustic recording
  from an earlier year now gives `B1`.
- `--candidates`: a candidate whose date only comes from a Bootleg, Promotion or Pseudo-Release no longer makes a
  `B1`; it is downgraded to `B2` and marked "date only from a Bootleg/Promotion/Pseudo-Release" (up to five status
  checks per track). Candidates whose base title matches but whose title notes differ show their full title.
- "Original Mix" / "Original Version" in a title no longer count as a remix or another version.
- `--candidates`: the release-status checks are only spent on candidates that can make a `B1` (same kind of version).
- Release browses and recording searches are cached for the run; a failed search is not repeated in the same run,
  and the plugin no longer waits 10 + 20 s on top of beets' own retries.
- `--remove` on a missing or unreadable file removes the database fields anyway and deletes the tags on the next
  successful write (counted as an error); with an unmounted library, a `beet update` before that write brings the
  values back.

## [0.2.1] - 2026-11-29

### Fixed

- `beet firstreleasedate` (refresh) wrote the whole item back with `item.try_write()`, so every tag where the beets
  database and the file had drifted apart was rewritten as well (found in a test on real files: lyrics kept only in
  the file were deleted, composers split, genre separators changed). The plugin's own commands now write **only its
  own tags** and leave every other tag exactly as it is; a tag is only deleted when the plugin removed the field
  itself. Import, `mbsync`, `beet write` and `beet modify` still write all tags, as beets always does.

## [0.2.0] - 2026-11-29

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
- `--candidates`: class `I` when an ISRC of the track (beets field `isrc`, several separated by `;`) was assigned in
  an earlier year than the stored first release date (ISRC characters 6-7; YY above 30 = 19YY, else 20YY), with the
  link `https://musicbrainz.org/isrc/<ISRC>`. Needs no request, so it is checked for every track of the query. The
  ISRC year is the assignment year, not a release date - evidence to check, never applied.
- `--candidates`: `too_many_releases` counts (and `[S?]` shows) recordings with more than 300 releases, whose
  status check is skipped; before, they were counted as `failed`.
- `beet firstreleasedate`: summary counters `unmatched` (track not found on the release, left alone) and
  `tag_retry` (a tag deletion that failed earlier was written again).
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
- `beet firstreleasedate` finds tracks on the release like beets' `mbsync`: release track id, else recording id,
  several copies of one recording told apart by disc and track number.
- An original (source recording) date is only stored and written when it is strictly earlier than the recording's
  own date, and only when the own date is known; without an own date no source recording is looked up.
- Console output uses "-" instead of the en dash, which Windows consoles show as "?".

### Fixed

- A failed MusicBrainz request no longer counts as "no original recording": stored original dates (and their
  file tags) are kept instead of removed; the next refresh tries again.
- A date (or suspect mark, or version source) that a re-import or `beet firstreleasedate` no longer supports is
  removed from the file as well as from the database; before, the old tag stayed in the file and `beet update`
  brought it back. Tags the plugin did not remove itself (e.g. written by Picard) are left alone.
- Re-import (`beet import -L`, or the same files again): beets' re-import bookkeeping copied the old flexible fields
  back after the new match was applied, so new dates and removals were undone. The plugin now re-applies its
  decisions in an import stage after that step (before files are written), and its fields are marked as fresh for
  beets' re-import.
- `beet firstreleasedate` deleted the date (and tag) of a track it could not find on the release (no release track
  id, re-entered tracklist, merged release with new track ids). Such tracks are now skipped and counted.
- `mbsync` left a stale suspect mark, a date the new data no longer has, and an original date that the new (earlier)
  date contradicts - Navidrome then showed the wrong "original" year. These are now dropped when mbsync applies the
  new data (no extra request). mbsync still does not follow version links; run `beet firstreleasedate` afterwards.
- With an unknown own date, any date of a linked source recording was taken as the original, even one later than
  the release you own.
- The write listener deleted every plugin tag the item did not have, including a `RECORDING_FIRSTRELEASEDATE`
  written by Picard or by hand; it now deletes exactly the tags the plugin removed.
- A failed or skipped write (locked file, `import.write: no`) left a removed tag in the file for good. The tags to
  delete are now kept in the database (`firstreleasedate_clear_tags`) until a write succeeds, and
  `beet firstreleasedate` retries the write even when the database is up to date. The unbounded in-memory list of
  items is gone.
- `--candidates`: failed ISRC, work and recording lookups are counted as `failed` (instead of looking like "no
  evidence"), and a failed work lookup is no longer cached for the rest of the run.
- A track re-imported with another data source (e.g. re-matched to Discogs) kept this plugin's MusicBrainz fields;
  they are now removed, and its tags on the next write.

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

[Unreleased]: https://github.com/Taruper/beets-firstreleasedate/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/Taruper/beets-firstreleasedate/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/Taruper/beets-firstreleasedate/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/Taruper/beets-firstreleasedate/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Taruper/beets-firstreleasedate/releases/tag/v0.1.0
