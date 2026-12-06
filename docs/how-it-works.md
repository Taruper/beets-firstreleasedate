# How it works

[Back to the README](../README.md)

MusicBrainz gives every recording a `first-release-date`: the earliest date of any release that contains it. It is
part of the release lookup beets makes on import and `mbsync`; beets reads it and drops it. This plugin keeps it,
checks it, and stores it next to beets' own dates.

* **fast** – the date comes with the lookup beets makes anyway; a whole album costs zero additional requests;
* **non-destructive** – `year`, `original_year`, DATE, YEAR and ORIGINALDATE are never touched, so album dates,
  paths and album grouping in players stay as they are; `beet firstreleasedate` and `--remove` write only the
  plugin's own two tags into your files and leave every other tag alone;
* **careful** – impossible dates are dropped, doubtful ones are marked instead of "corrected"; no guessing, no
  averages, no dates taken from other artists' recordings;
* **repeatable** – the same MusicBrainz data always gives the same result; a second run changes nothing;
* **helps fix the source** – a read-only [work list](work-list.md) points at the MusicBrainz entries that need a
  merge or a link.

## Step by step

1. **On import / `mbsync`:** the `musicbrainz` plugin hands every raw recording to the `mb_track_extract` event; the
   plugin keeps its `first-release-date` (`1984-11-13`, `1985-07` or `1985` – the precision MusicBrainz has).
   January 1st is kept as the year only (`2010-01-01` → `2010`, since v0.5.0): editors enter YYYY-01-01 when only
   the year is known, and a day the plugin cannot prove is never written. Example: Katy Perry's "Teenage Dream" has
   `2010-01-01` from a withdrawn compilation; its first Official release is 2010-07-23 - the year is right, the day
   was never known.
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

With `acoustid: adopt`, a suspect track can also get an earlier date via AcoustID; see [AcoustID](acoustid.md).

## Why "first track release" is only a hint

Old MusicBrainz data sometimes links two recordings with the relationship "first track release" (from the earliest
copy to a later one). MusicBrainz has deprecated it: it was used for recordings that are **identical**, and identical
recordings should simply be merged into one. Taking the earlier copy's date over such a link would hide the real
problem and depend on a relationship MusicBrainz no longer wants. So the plugin leaves the date alone and lists the
track in the work list as class `M` ("linked as identical, merge at MusicBrainz"). Once the two entries are merged,
the merged recording's own first release date is the earliest one, and the next `beet firstreleasedate` (or
re-import) picks it up without any link.

"remaster of" is deprecated for the same reason but keeps working: a remaster is the same recording, so its source's
date is the right song year; it is also listed as class `M` so it can be merged.

## What it stores

All fields are flexible, typed beets fields.

* **`recording_first_release_date`** / **`recording_first_release_year`**
  Tag: `RECORDING_FIRSTRELEASEDATE`.
  The MusicBrainz `first-release-date` of this recording – the same value as Picard's
  `%_recording_firstreleasedate%`.
* **`original_recording_first_release_date`** / **`original_recording_first_release_year`**,
  **`mb_original_recordingid`**
  Tag: `ORIGINAL_RECORDING_FIRSTRELEASEDATE`.
  Only if this recording is a remix / edit / remaster **of** an earlier recording (MusicBrainz relationship): the
  first release of that source. With `acoustid: adopt` also the date adopted from an earlier recording of the same
  audio.
* **`recording_first_release_suspect`** (no tag)
  `1` on compilations when the date is the same as or later than the compilation's own date (often an unmerged
  recording at MusicBrainz).
* **`recording_first_release_checked`** (no tag, v0.5.0)
  `no earlier recording` on a suspect track when the adoption research (`acoustid: adopt`) definitely found nothing
  earlier; kept on an undecided answer, removed when no longer backed. **`recording_first_release_confirmed`** (no
  tag): `1`, set by the user - never written or removed by the plugin; the adoption research is skipped. See
  [Resolved suspect marks](../README.md#resolved-suspect-marks).
* **`recording_version_unlinked`** (no tag)
  `1` when the recording calls itself a remix/edit/remaster (MusicBrainz disambiguation, or the notes in its title
  such as "(2020 remastered)") but has no link to its source yet.
* **`original_recording_source`** (no tag)
  `acoustid` when the original date was adopted via AcoustID (`acoustid: adopt`), not taken over a MusicBrainz
  relationship; absent otherwise.
* **`firstreleasedate_clear_tags`** (no tag)
  Bookkeeping: tags the plugin removed from the database that still have to be deleted from the file (set until a
  write succeeds).

The `*_year` fields are computed from the dates (never stored), so they always agree with the date and the file tag;
`0` means unknown, like beets' own `year`, and is shown as empty text.

Tag formats: Vorbis/FLAC/APE as above, ID3 `TXXX:<name>`, MP4 `----:com.apple.iTunes:<name>`, ASF `beets/<name>`.

## Edge cases

* **Single (or digital pre-release) before the album:** the single's date – earlier than the album, correct by
  definition. The song year may be the year before the album.
* **Bonus track first released on a later deluxe edition:** regular album: dropped (falls back to the album's date,
  see [Limitations](#limitations)); compilation: kept and marked suspect.
* **Re-recordings ("Taylor's Version"), live albums:** separate recordings at MusicBrainz with their own, correct
  date; never redirected to the original.
* **Remasters:** the same recording at MusicBrainz – the original date, nothing to do.
* **Two entries linked with "first track release":** the recording's own date, no automatic source date;
  `--candidates` class `M` asks for a merge, after which the date is right.
* **Unmerged duplicate on a compilation:** the compilation's date, marked suspect; `--candidates` lists the evidence.
* **Misdated bootleg or early promo:** too-early date; `--candidates` class `S` finds it on regular albums.
* **Classical / multi-movement works:** each movement is its own recording; the date is that recording's first
  release. Work check capped.
* **No date at MusicBrainz:** no value; players fall back to the album date.
* **Discogs, Spotify, … matches:** skipped, nothing changed.
* **Re-matched from MusicBrainz to Discogs & co. (re-import):** this plugin's fields are removed, its tags on the
  next write.
* **Track no longer on the release** (re-entered tracklist, merged release): `beet firstreleasedate` skips it
  (`unmatched`), nothing is removed.
* **`mbsync`:** updates, adds and removes dates and suspect marks of albums; no version links - run
  `beet firstreleasedate` afterwards.
* **`beet update`:** reads the tags back; a date the plugin removed is also gone from the file.
* **Locked file, `import.write: no`:** the removed tag stays in the file until the next successful write, which
  deletes it (the database remembers it).
* **ISRC from 1974, first release 1992:** listed as class `I` to check; nothing is changed.
* **Trimmed re-release on a compilation** (shared AcoustID, length differs by half a minute): class `F` with "add
  edit of"; never adopted, since adoption needs the same length (±5 s).
* **AcoustID slow, rate-limited or down:** no AcoustID evidence, warned once; adopted values stay.
* **Shared AcoustID, but candidates disagree on the year:** listed (`F`), nothing adopted.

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
* AcoustID evidence only exists where people submitted fingerprints for **both** recordings; see
  [AcoustID](acoustid.md#limits).
* Uses beets internals (`beetsplug._utils.musicbrainz`, the `mb_track_extract` event, `Item._media_tag_fields`);
  a future beets release may require an update of the plugin.

## Ideas, not done on purpose

* **Fingerprint lookups** (`/v2/lookup` with the files' own Chromaprint fingerprints) would find more, but need an API
  key and fingerprints in the library; not part of this version.
* **Using the work on import** to pick an older recording automatically: would need several requests per track and
  can pick re-recordings or live takes – it stays an evidence list.
* **Excluding Bootleg/Promotion dates automatically:** MusicBrainz counts them on purpose (a promo before the street
  date is a real first release); the plugin points at them instead of second-guessing.
* **Protecting hand-edited values from refresh:** errors are better fixed at MusicBrainz, where they help everybody.
* **Taking dates over "first track release" links:** see [above](#why-first-track-release-is-only-a-hint) – a merge
  at MusicBrainz fixes it for everybody.
