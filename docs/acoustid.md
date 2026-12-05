# AcoustID evidence

[Back to the README](../README.md)

Compilations often get a fresh MusicBrainz recording that nobody has merged with (or linked to) the old original - the
track is marked suspect and shows the compilation's year. [AcoustID](https://acoustid.org) knows which MusicBrainz
recordings sound the same: every recording has a set of AcoustID track ids (audio fingerprints people submitted). When
the compilation recording and an earlier recording of the same artist share one, it is very likely the same audio.

## The option

```yaml
firstreleasedate:
  acoustid: list    # list | adopt | off
```

* **`list`** (default) – `--candidates` compares a doubtful track with earlier recordings of the same artist and
  title and shows a shared AcoustID as evidence (class `F`). Nothing is stored.
* **`adopt`** (opt-in) – like `list`, and on import and `beet firstreleasedate` a **suspect** track gets the earlier
  recording's date as original when [the rule below](#the-adoption-rule-two-independent-signals) holds.
* **`off`** – AcoustID is never asked.

## How it asks AcoustID

* **No key, no fingerprinting, never required.** The plugin only asks AcoustID which track ids are linked to the
  recordings MusicBrainz already names (`track/list_by_mbid`, up to 10 recording ids per request - the track and
  9 earlier recordings take one request, 11 ids take two -, at most one request per second, 10 s timeout, answers
  cached per run). Your files are not fingerprinted and no API key is needed.
* **Failures are harmless.** When AcoustID is slow or down (timeout, HTTP 429, 5xx, an incomplete or unexpected
  answer) there is simply no AcoustID evidence - logged once, never a failed check, never a lost value; after three
  failures the run goes on without AcoustID (and `adopt` stops asking MusicBrainz for it, too).
* **beets' `chroma` plugin** asks AcoustID as well during import (fingerprint lookups with its own key); this
  plugin's requests come on top of those and keep their own limit of one per second.
* **User API keys from 2027.** AcoustID
  [announced](https://blog.acoustid.org/posts/2026-11-19-user-api-keys-required-for-lookups/) that from
  1 January 2027 lookups on `/v2/lookup` (fingerprint lookups, as `chroma` makes them) need the user's own API key.
  This plugin does not use `/v2/lookup`; the announcement does not mention `track/list_by_mbid`. Should AcoustID
  refuse key-less requests there one day, the plugin goes on without AcoustID evidence, as described above.

## What it found

* **Any length - in the work list.** A shared AcoustID catches trimmed re-releases that no length rule sees: Mac
  Miller's "Cold Feet" on the 2022 "I Love Life, Thank You" is the 2011 mixtape audio, 17 s shorter (shared AcoustID
  `01fb091e`). Such a track is listed (`F`, "add edit of"), never adopted: adoption needs the same length.
* **On a real library** (10,097 tracks, 37 compilation tracks with a later year, 28 of them with an earlier matching
  recording at MusicBrainz): a shared AcoustID caught 6 cases with no false positive; "same artist, same title,
  length ±2 s" caught 16 with one false positive (a later re-recording); work and ISRC caught none.

## The adoption rule: two independent signals

A date is only adopted when the same audio (a shared AcoustID track id - or, since v0.5.0, a shared **ISRC**: the
track's `isrc` field or its recording's ISRCs against the ISRCs MusicBrainz returns with each search result; no extra
request) **and** the same song by name (exactly the
same artist MBIDs, the same title including the notes in brackets) point at the same earlier recording - and all of
these hold:

* the track is marked suspect (a compilation date that is not earlier than the compilation) and does not call itself
  a remix, edit, mix or remaster (those belong linked at MusicBrainz, see class `V`);
* every recording of the same base title credited to at least one of the track's artists that shares the AcoustID -
  whatever its year, title notes or further artists, "Song (1998 re-recording)" as much as a later "Song" with the
  disambiguation "re-recording" or a "Song" credited "feat. X" - has the same disambiguation (compared without case
  and punctuation) and exactly the same version words as the track (live, demo, acoustic, instrumental, remaster,
  radio edit, single version, "1962 recording", "recorded 1975", "new recording", remake, studio, orchestra, a year,
  "... 's Version", ...). A single mis-submitted fingerprint can link a re-recording by the same artist, so anything
  else is treated as conflicting evidence, and nothing is adopted. This also means a remaster that shares the
  AcoustID blocks the adoption;
* the recording adopted from has a known length within ±5 s of the track's (a trimmed or extended release is an
  edit: listed as `F`, not adopted), and its date comes from an **Official** release (not only a Bootleg, Promotion
  or Pseudo-Release) at least one calendar year earlier than the track's own date;
* all recordings that qualify agree on the year, and no recording sharing the AcoustID that does not qualify
  (bootleg-only, another length) is from an earlier year; otherwise the track is only listed. That includes
  recordings outside the candidates: a "Song (From the film X)" from an earlier year with the same audio means the
  date to adopt is not the first release. When dates within that year differ or may be earlier ("1990" next to
  1990-05-01), only the year is adopted.

Everything said here about "sharing the AcoustID" holds for a shared ISRC the same way: an earlier single that carries
the album track's ISRC can be adopted from (stored as `original_recording_source = isrc`; `acoustid` wins when both
are shared), and another version that reuses the ISRC (a remaster, a live take) blocks the adoption like a shared
fingerprint would. An adopted date of January 1st is adopted as its year only.

### The conflict search

The conflict check uses its own MusicBrainz search: the recordings of the track's **first** artist whose title
contains the base title as a phrase (`arid:"…" AND recording:"…"`, up to 3 pages of 100; recordings credited to the
other artists only take part when this search returns them, which can only add blocks).

A title with punctuation inside a word is also searched without it, removed and replaced by a space ("Don't Let Me
Down" also as "Dont Let Me Down" and "Don t Let Me Down" - MusicBrainz treats them as different titles, 404 against
2 recordings for The Beatles). The remaining gap: a track that is itself spelled without the punctuation does not
find punctuated spellings.

The search counts as complete only when MusicBrainz reports a valid count and exactly that many results were read.
When MusicBrainz counts more results than were read, the extra results could only add conflicts: a conflict found in
what was read (or "no earlier recording shares an AcoustID") is decided, an adoption is not. With more than 30
recordings of that title, only "no earlier candidate shares an AcoustID" is decided. Anything undecided is never
adopted.

## What is stored

An adopted date is stored like a remix source: `original_recording_first_release_date`, `mb_original_recordingid`,
and the marker `original_recording_source = acoustid`; the tag `ORIGINAL_RECORDING_FIRSTRELEASEDATE` is written, so
players show it. MusicBrainz' own value (`recording_first_release_date`) is never changed. A relationship at
MusicBrainz always comes first.

Adopted tracks are listed in `--candidates` as class `FA` ("adopted via AcoustID - merge/link at MusicBrainz"): once
the recording is merged or linked there, the next refresh takes MusicBrainz' own data and drops the adopted value.

## Refresh and re-import

Every refresh (`beet firstreleasedate`, re-import) decides afresh, and an adopted value is only removed on a definite
answer: AcoustID answered and the two recordings no longer share a track, the track is no longer suspect, MusicBrainz
now has a relationship, the rule above no longer holds, or `acoustid` is set to `list` or `off`.

When the search does not return the stored source recording, it is looked up directly instead of being dropped (also
on a re-import of the same files: the plugin reads the stored source from the library row with the same path); a
source recording that MusicBrainz has deleted (404) is a definite answer, one merged into another recording is
followed to it.

When MusicBrainz or AcoustID cannot be asked (or a release status cannot be told), the stored adopted value is kept
while the fresh data still marks the track suspect, and must still be at least a calendar year earlier; a
relationship-based original then follows MusicBrainz' answer, while an original date of unknown origin (a tag read
from the file, no source in the database) stays. A re-import onto **another** recording drops an adopted value it
cannot re-check. `mbsync` makes no requests; it drops an adopted value when the new data no longer marks the track
suspect or matches another recording. `--remove` removes the marker with all other fields.

## Cost of `adopt`

Suspect tracks only, on every import and refresh:

* the recording lookup (shared with `follow_versions`);
* one phrase search request (up to three for titles with more than 100 recordings, e.g. Queen's "Bohemian Rhapsody"
  with 205; a failed search is not repeated in the same run);
* a lookup of a stored source the search missed;
* AcoustID requests for every recording of the same base title by one of the track's artists (10 ids each, at most
  30 recordings: up to 4 requests; over that, only the track and the earlier candidates);
* one release browse (up to 3 pages of 100) per earlier candidate sharing an AcoustID with the same length.

## Limits

AcoustID evidence only exists where people submitted fingerprints for **both** recordings: a compilation recording
without any AcoustID (common for recent digital compilations) shows nothing, and different speed or pitch (reggae
reissues) splits AcoustIDs. A shared AcoustID can also come from a wrongly submitted fingerprint - that is why
adoption needs a second, independent signal and stays opt-in.
