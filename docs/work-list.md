# MusicBrainz work list (`--candidates`)

[Back to the README](../README.md)

```sh
beet firstreleasedate --candidates [--all] [--status] [QUERY]
```

Read-only: it never changes a field, a file or MusicBrainz; a human decides and edits. Each entry has a class, the
evidence, what the MusicBrainz guidelines say to do, and links. After the edit at MusicBrainz, `beet firstreleasedate`
picks up the new data.

* `--all` also lists weak hints (`B2`).
* `--status` checks **every** track of the query for class `S` (one request per track); otherwise only tracks older
  than their album.

## Classes

* **`A`** – another recording with the same ISRC came out in an earlier year – almost certainly a duplicate.
* **`F`** – an earlier recording of the same artist and title shares an AcoustID with this one - very likely the same
  audio, at any length; says whether to merge (same length) or to add "edit of" (trimmed). Not with
  `acoustid: off`. See [AcoustID](acoustid.md).
* **`FA`** – the earlier date was adopted via AcoustID (`acoustid: adopt`) - merge or link at MusicBrainz; read from
  the library, no search or AcoustID request (only the class `M` lookup in `follow_versions` scope).
* **`B1`** / **`B2`** – same artist and title, earlier year, length within ±2 s (`B1`) or ±3–5 s / unknown (`B2`,
  only with `--all`). A candidate whose date only comes from a Bootleg, Promotion or Pseudo-Release never makes a
  `B1` (shown as `B2` with a note). For a version of its own ("acoustic", "mix", "live") only a candidate with the
  same version words counts.
* **`W`** – same work, credited to exactly the same artists, earlier year, length within ±5 s, not marked
  live/cover/partial/instrumental/medley at MusicBrainz, no music video, no re-recording ("… 's Version").
* **`V`** – remix/edit/remaster without a link to its source.
* **`M`** – linked as identical, merge at MusicBrainz: an earlier copy is linked with the deprecated "first track
  release" or "remaster" relationship. Checked for the tracks whose version links are followed (`follow_versions`)
  and tracks with a stored source.
* **`S`** – the date only comes from Bootleg, Promotion or Pseudo-Release releases (MusicBrainz counts every status
  except Cancelled); shows the earliest regular date. Checked for tracks older than their regular album; `--status`
  checks every track of the query.
* **`I`** – an ISRC of the track was assigned in an earlier year than its stored first release date; shows the ISRC
  year, the stored date and `https://musicbrainz.org/isrc/<ISRC>`. Checked for **every** track of the query, without
  any request (see [below](#class-i-the-isrc-year)).

`C` (own version without an earlier one of the same kind), `E` (earlier only in the same year) and `D` (nothing
earlier – usually really first released there) are counted, not listed.

## Summary line

The last line counts every class (`CANDIDATES-RESULT A=…, …, failed=…, too_many_releases=…`).

* `failed` counts tracks whose check could not be completed because a MusicBrainz request failed (nothing is
  concluded from half the evidence - run it again).
* `too_many_releases` counts tracks with more than 300 releases, whose status check (`S`) is skipped and shown as
  `[S?]`.

## Class I: the ISRC year

Characters 6-7 of an ISRC (`SE-AYD-74-15011`) are the year the code was assigned (`YY`; read as 19YY when above 30,
else 20YY - a heuristic: ISRCs exist since 1986, older recordings got their codes later; a code dated in the future
is ignored). The track's ISRCs come from beets' `isrc` field (several separated by `;`). When the earliest ISRC year
is before the year of the stored first release date, the track is listed.

Example: ABBA "Waterloo (German version)", ISRC `SEAYD7415011`, stored 1992 - the song came out in 1974. The ISRC
page lists every recording with that code; the usual fix is merging duplicate recordings or adding the missing
earlier release.

The ISRC year is the **assignment** year, not a release date: a recording made in 1974 but first released in 1992 is
rightly 1992. It is evidence to check, never applied to any date.

## Requests

Per listed suspect track: one search, one ISRC lookup plus one per ISRC (max. 3), and the work's recordings (100 per
request, up to `max_work_recordings`, each work only once); release browses (up to 3 pages of 100 each) for the
status of at most five `B1`/`F` candidates; AcoustID requests for up to 10 earlier recordings plus the track (10 ids
per request, so usually one, at most two; none with `acoustid: off`); one recording lookup per track in
`follow_versions` scope (compilations by default) for class `M`; one to three release browses per track for class
`S`. Class `I` needs no request; class `FA` only the class `M` lookup.
