"""beets plugin: first release date of each RECORDING (MusicBrainz `first-release-date`) per track.

Problem: beets only knows two dates – the date of the release you own (`year/month/day`, e.g. 2000 for a reissue)
and the first release date of the RELEASE GROUP (`original_year/...`, e.g. 1973). On a compilation ("Hits 2000")
both are the compilation's dates, so a 1973 song shows up as 2000 and lands in "songs from the 2000s".

MusicBrainz already delivers the first release date of every recording in the same release lookup beets makes
during import, `mbsync` and `beet firstreleasedate` (no extra request). beets 2.14 reads it (`first_release_date` in the
recording data) but
never uses it (beets issue #1498, open since 2015). This plugin takes it over – nothing else:

    item fields (flexible):  recording_first_release_date   "1984-11-13" / "1985-07" / "1985"
                             recording_first_release_year    1984 (computed from the date, queryable)
    file tag:                RECORDING_FIRSTRELEASEDATE (Vorbis/FLAC, APE), TXXX:RECORDING_FIRSTRELEASEDATE (ID3),
                             ----:com.apple.iTunes:RECORDING_FIRSTRELEASEDATE (MP4) – name after MusicBrainz Picard's
                             variable %_recording_firstreleasedate%

Remixes and edits are separate recordings at MusicBrainz with their own (later) first release date – a best-of with
2007 remixes would show 2007 for a 1980 song. MusicBrainz links them to the recording they were made from ("remix
of", "edit of"; the deprecated "remaster of" links a remaster to the same, earlier recording). The plugin follows
these links (compilations by default) and stores the earlier date separately, so the MusicBrainz value of the
recording itself stays untouched:

    original_recording_first_release_date / _year   "1980-03-28" – first release of the recording it derives from
    mb_original_recordingid                          MBID of that recording
    file tag ORIGINAL_RECORDING_FIRSTRELEASEDATE      (only written when such a link exists)
    recording_version_unlinked = 1                   the recording calls itself a remix/edit/remaster (MusicBrainz
                                                     disambiguation or title notes) but has no such link yet →
                                                     MusicBrainz work list
    original_recording_source = acoustid / isrc      only with `acoustid: adopt`: the original date was adopted from
                                                     an earlier recording of the same audio (shared AcoustID; since
                                                     v0.5.0 also a shared ISRC), not taken over a MusicBrainz
                                                     relationship (see below)

A date of January 1st is stored as its year only (v0.5.0, `stored_date`): MusicBrainz editors use YYYY-01-01 as a
placeholder for "only the year is known", and a day is never invented.

The deprecated "first track release" relationship is NOT followed for the date: it links two entries of the same,
identical recording that should be merged at MusicBrainz. It only shows up in the work list (class M); once the
entries are merged, the normal first release date is right without any link.

`year`, `original_year` and the standard date tags (DATE/YEAR/ORIGINALDATE) stay exactly as beets writes them.
Players that should show the song year read ORIGINAL_RECORDING_FIRSTRELEASEDATE, else RECORDING_FIRSTRELEASEDATE
(Navidrome: Tags.RecordingDate.Aliases in this order – the first alias found wins).

Only tracks matched with MusicBrainz are handled (`data_source` MusicBrainz or empty for old imports): other
sources (Discogs, Spotify, …) also store their ids in `mb_trackid`/`mb_albumid`, so asking MusicBrainz for them
would be pointless – their fields and tags are left exactly as they are.

Config (defaults):
    firstreleasedate:
        follow_versions: compilations   # compilations | all | no – one extra MusicBrainz request per track
        max_work_recordings: 200        # --candidates: scan at most this many recordings of a work (0 = no limit)
        acoustid: list                  # list | adopt | off - key-free AcoustID evidence (never required)
        retry_pause: 30                 # seconds before failed tracks of an album are asked once more
        retry_on_import: no             # also retry on import (default: mark pending at once, --pending later)

Pending (MusicBrainz not reachable: connection error, timeout, HTTP 429/5xx - never "not found" or an unexpected
answer): after the first such failure the album's other MusicBrainz requests are not made (circuit breaker - in an
outage each request costs beets' own retries). `beet firstreleasedate` asks the failed tracks once more at the end of
the album after `retry_pause` seconds (not when the previous album's retry failed too); the import only with
`retry_on_import`. A track that still fails keeps everything stored and gets the database-only fields
recording_first_release_pending = 1 and recording_first_release_pending_reason ("MusicBrainz HTTP 503"), removed by
the next run that decides it (an undecided run for another reason leaves them). `beet firstreleasedate --pending`.

Resolved suspect marks (v0.5.0, database only, never a file tag): `recording_first_release_checked` = "no earlier
recording" when the adoption research (`acoustid: adopt`) definitely found nothing earlier - a complete search without
an earlier recording of the same artists and title, and no own ISRC assigned before the track's date. Kept on an
undecided answer, removed when the track is no longer suspect, gets an original date or a definite answer no longer
supports it. `recording_first_release_confirmed` = 1 is the user's decision (`beet modify`): the plugin never writes or
removes it and skips the adoption research for such a track (stored values stay). Open suspect tracks:
`recording_first_release_suspect:1 ^recording_first_release_checked::. ^recording_first_release_confirmed:1`.

AcoustID (`track/list_by_mbid`: no API key, no fingerprint, at most 1 request/s, any failure = no evidence):
    list   (default) --candidates shows a shared AcoustID between a doubtful track and an earlier recording of the
           same artist and title as evidence (class F)
    adopt  also, on import and `beet firstreleasedate`, for SUSPECT tracks only: stores the earlier recording's date
           as original (source "acoustid") when two independent signals agree - the same audio (shared AcoustID) and
           the same song by name (exactly the same artists, title, disambiguation and version words) - the lengths
           match (±5 s), its date comes from an Official release, is at least a calendar year earlier, and no other
           recording sharing the AcoustID contradicts it (see adoption_choice). Listed as class FA ("merge/link at
           MusicBrainz"); recomputed on every refresh, kept when MusicBrainz or AcoustID cannot be asked (on the same
           recording only).
    off    never asks AcoustID

Plausibility (never "corrects" anything, only drops impossible values and marks doubtful ones):
    * no date at MusicBrainz           → fields stay empty (player falls back to the album's original date)
    * later than the release you own   → dropped (impossible)
    * normal album (no compilation) and later than the album's first release → dropped: usually the same song as a
      separately listed recording (e.g. a 1993 CD track "first released" 1983); the player falls back to the album's
      original date. Side effect accepted: a bonus track first released on a deluxe edition shows the album year.
    * compilation and date the same as or later than the compilation's own first release date (partial dates count
      as "could be the same": "2000" vs 2000-05-12) → kept, but `recording_first_release_suspect` = 1 (often a
      recording that is not merged at MusicBrainz yet – a candidate for a MusicBrainz edit)
    * a value that is no longer backed by the chosen MusicBrainz match (re-import, refresh) is removed from the
      database and from the file, so `beet update` cannot bring it back
    * an original date that is not strictly earlier than the recording's own date is never stored or written
    * a track that cannot be mapped to the release's tracklist is skipped (counted `unmatched`), never emptied

Commands
    beet firstreleasedate [-n] [QUERY]   fill/refresh existing albums: one MusicBrainz lookup per album (beets' rate
                                         limit), tracks mapped like beets' mbsync (release track id, else recording id
                                         plus disc/track); -n only shows what would change. Run it after `mbsync`:
                                         mbsync refreshes dates and suspect marks of albums, but not version sources.
                                         An album query refreshes whole albums, a query for track fields (`title:`,
                                         recording_first_release_pending:1) only the matching tracks of an album.
    beet firstreleasedate --pending [-n] [QUERY]
                                         only tracks marked pending (= query recording_first_release_pending:1)
    beet firstreleasedate --remove [-n] [QUERY]
                                         undo: remove all fields of this plugin from the database AND its tags from
                                         the files (beets' own `modify field!` leaves plugin tags in the files)
    beet firstreleasedate --candidates [--all] [--status] [QUERY]
                                         work list for MusicBrainz (read-only, never edits anything): doubtful tracks
                                         with evidence for an earlier, unmerged recording (same ISRC; same title and
                                         artist; same work and artist), deprecated duplicate links to merge, and dates
                                         that only come from a Bootleg/Promotion/Pseudo-Release; for every track an
                                         ISRC assigned earlier than the stored first release (class I, no network);
                                         a shared AcoustID (class F) and dates adopted via AcoustID (class FA).
How it gets the data: event `mb_track_extract` (raw recording data, import + mbsync), checks in `albuminfo_received`,
version links on `import_task_apply` (after the match is chosen – never for every search candidate), re-applied in an
import stage after beets' re-import bookkeeping; `album_matched` with library items (mbsync) drops values the new
data no longer has. mbsync does NOT follow version links (that would cost requests): `beet firstreleasedate` does.
"""

from __future__ import annotations

import datetime
import re
import time
from collections import defaultdict
from typing import ClassVar, NamedTuple

from beets import metadata_plugins, ui
from beets.dbcore import types
from beets.plugins import BeetsPlugin
from mediafile import ASFStorageStyle, MediaField, MP3DescStorageStyle, MP4StorageStyle, StorageStyle

DATE_FIELD = "recording_first_release_date"
YEAR_FIELD = "recording_first_release_year"
SUSPECT_FIELD = "recording_first_release_suspect"
TAG = "RECORDING_FIRSTRELEASEDATE"
ORIG_DATE_FIELD = "original_recording_first_release_date"
ORIG_YEAR_FIELD = "original_recording_first_release_year"
ORIG_ID_FIELD = "mb_original_recordingid"
ORIG_TAG = "ORIGINAL_RECORDING_FIRSTRELEASEDATE"
UNLINKED_FIELD = "recording_version_unlinked"
# where an original date without a MusicBrainz relationship came from ("acoustid": adopted, see acoustid_fields);
# absent for originals found over a MusicBrainz relationship
ORIG_SOURCE_FIELD = "original_recording_source"
ACOUSTID_SOURCE = "acoustid"
# v0.5.0: an earlier recording sharing an ISRC with the track (and none sharing an AcoustID) - the same audio by its
# registration code; every other adoption rule is the same as for AcoustID (adoption_choice)
ISRC_SOURCE = "isrc"
ADOPTED_SOURCES = frozenset({ACOUSTID_SOURCE, ISRC_SOURCE})
ORIG_LINK_FIELDS = (ORIG_DATE_FIELD, ORIG_ID_FIELD, ORIG_SOURCE_FIELD)  # always set and removed together
ORIG_FIELDS = (*ORIG_LINK_FIELDS, UNLINKED_FIELD)
# v0.5.0, database only: a suspect track the adoption research definitely resolved (CHECKED_REASON: the complete
# search found no earlier recording of the same artists and title, and no own ISRC is from an earlier year). Set and
# removed by the plugin; an undecided answer keeps it. CONFIRMED_FIELD = 1 is the user's own decision (`beet modify`):
# never written or removed by the plugin, the adoption research is skipped for such a track.
CHECKED_FIELD = "recording_first_release_checked"
CHECKED_REASON = "no earlier recording"
CONFIRMED_FIELD = "recording_first_release_confirmed"
STORED_FIELDS = (DATE_FIELD, SUSPECT_FIELD, *ORIG_FIELDS, CHECKED_FIELD)
TAG_FIELDS = (DATE_FIELD, ORIG_DATE_FIELD)
# tag fields ("a;b") this plugin removed from the item whose tags are still to be deleted from the file: kept in the
# database until a write of the item's own file succeeds, so a locked file or `import.write: no` cannot leave a stale
# tag behind for good. Only these tags are ever deleted - never one the plugin did not remove (Picard, the user).
PENDING_FIELD = "firstreleasedate_clear_tags"
# a track whose decision could not be completed because MusicBrainz (or AcoustID with `acoustid: adopt`) was not
# reachable (connection error, timeout, HTTP 429/5xx - never "not found"): 1 + a short reason ("MusicBrainz HTTP 503").
# Database only (flexible attributes, never a file tag); removed as soon as a later run decides the track - with a
# date or definitely without one. `beet firstreleasedate --pending` (= `recording_first_release_pending:1`) re-runs
# them.
RETRY_FIELD = "recording_first_release_pending"
RETRY_REASON_FIELD = "recording_first_release_pending_reason"
RETRY_FIELDS = (RETRY_FIELD, RETRY_REASON_FIELD)
RETRY_PAUSE = 30  # seconds before the failed tracks of an album are asked once more (`retry_pause`)
# the *_year fields are computed from the dates (never stored, so they can never disagree with the date or the file
# tag, e.g. after `beet update` of a file whose tag another program removed); stored copies came from early versions
COMPUTED_YEARS = {YEAR_FIELD: DATE_FIELD, ORIG_YEAR_FIELD: ORIG_DATE_FIELD}
# recording-recording relationships that lead to an earlier recording whose date is used, as (type, direction seen
# from the recording looked up). remix/edit: "this recording is a remix/edit of" the target. remaster: deprecated at
# MusicBrainz but still in old data – the target is the same recording, released earlier.
SOURCE_LINKS = {("remix", "forward"), ("edit", "forward"), ("remaster", "forward")}
# deprecated relationships between two entries of the same recording ("if two recordings are identical, please merge
# them"): only reported in the work list (class M). "first track release" points from the earliest copy to later
# ones, so from a later copy it is seen "backward". It is never used for the date: the entries should be merged, and
# after the merge the recording's own first release date is right.
DUPLICATE_LINKS = {("remaster", "forward"), ("first track release", "backward")}
MAX_HOPS = 3
# disambiguation or title notes of a version of the same performance ("2007 remix", "radio edit", "2011 remaster",
# "single mix", "(2020 remastered)"); deliberately not "live", "re-recorded", "version" alone (often a different
# performance)
VERSION_WORDS_RE = re.compile(r"\b(remix|remixed|remaster|remastered|edit|mix)\b", re.IGNORECASE)
DATE_RE = re.compile(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$")
FIRST_RECORDINGS = 1877  # Phonograph – earlier is impossible


def parse_date(value) -> tuple[int, int, int] | None:
    """'1984-11-13' → (1984, 11, 13); '1985' → (1985, 0, 0); invalid/empty → None."""
    match = DATE_RE.fullmatch(str(value or "").strip())
    if not match:
        return None
    year, month, day = (int(part or 0) for part in match.groups())
    if year < FIRST_RECORDINGS or not 0 <= month <= 12 or not 0 <= day <= 31:
        return None
    return year, month, day


def earlier_or_same(a: tuple[int, int, int], b: tuple[int, int, int]) -> bool:
    """a <= b, unknown month/day (0) count as 'could be the same'."""
    for x, y in zip(a, b):
        if not x or not y:
            return True
        if x != y:
            return x < y
    return True


def original_is_earlier(own_value, original_value) -> bool:
    """Is the original (source recording) date strictly earlier than the recording's own date? Partial dates count
    as "could be the same" ("1980" vs 1980-05-01 is not earlier); an unknown own date never allows an original."""
    own, original = parse_date(own_value), parse_date(original_value)
    return bool(own and original and not earlier_or_same(own, original))


def original_allowed(own_value, original_value, source=None) -> bool:
    """May this original date be stored and written? It must be strictly earlier than the recording's own date; a
    date adopted via AcoustID (`source` "acoustid") must also lie in an earlier calendar year."""
    if not original_is_earlier(own_value, original_value):
        return False
    return source not in ADOPTED_SOURCES or 0 < year_of(original_value) < year_of(own_value)


def drop_invalid_original(values: dict) -> bool:
    """Guard: remove the original date (and its recording id and source) from `values` (field -> value, None =
    remove) when `original_allowed` says no - players show the original first, so such a value would show a wrong
    song year. Returns whether something was dropped."""
    if values.get(ORIG_DATE_FIELD) and not original_allowed(values.get(DATE_FIELD), values[ORIG_DATE_FIELD],
                                                            values.get(ORIG_SOURCE_FIELD)):
        values.update(dict.fromkeys(ORIG_LINK_FIELDS))
        return True
    return False


def pending_tags(item) -> set[str]:
    """Tag fields this plugin removed from the item that still have to be deleted from its file."""
    return {f.strip() for f in str(item.get(PENDING_FIELD) or "").split(";") if f.strip() in TAG_FIELDS}


def set_pending_tags(item, fields) -> None:
    fields = {f for f in fields if f in TAG_FIELDS}
    if fields:
        value = ";".join(sorted(fields))
        if item.get(PENDING_FIELD) != value:
            item[PENDING_FIELD] = value
    elif PENDING_FIELD in item.keys():
        del item[PENDING_FIELD]


def track_mapper(info):
    """item -> its TrackInfo in `info` (or None), mapped like beets' mbsync: release track id first, else the
    recording id, several copies of a recording on the release told apart by disc and track number."""
    by_release_track = {t.release_track_id: t for t in info.tracks if t.get("release_track_id")}
    by_recording = defaultdict(list)
    for track in info.tracks:
        if track.get("track_id"):
            by_recording[track.track_id].append(track)

    def find(item):
        if item.get("mb_releasetrackid") and item.mb_releasetrackid in by_release_track:
            return by_release_track[item.mb_releasetrackid]
        found = by_recording.get(item.get("mb_trackid") or "") or []
        if len(found) == 1:
            return found[0]
        return next((t for t in found if t.get("medium_index") == item.get("track")
                     and t.get("medium") == item.get("disc")), None)

    return find


# ISRC: CC (country) + XXX (registrant) + YY (year the code was assigned) + NNNNN, hyphens optional
ISRC_RE = re.compile(r"[A-Z]{2}[A-Z0-9]{3}(\d{2})\d{5}")
ISRC_CENTURY_PIVOT = 30  # YY > 30 -> 19YY, else 20YY (ISRCs exist since 1986; older recordings got codes later)


def isrc_year(isrc) -> int | None:
    """Year in which an ISRC was assigned (its characters 6-7, YY), None for a malformed code or a future year.

    Heuristic for the century: YY > 30 -> 19YY, else 20YY. It is the ASSIGNMENT year, not a release date: a recording
    made in 1974 and first released in 1992 may well carry a 1974 code and still be first released in 1992."""
    code = re.sub(r"[\s-]", "", str(isrc or "")).upper()
    match = ISRC_RE.fullmatch(code)
    if not match:
        return None
    yy = int(match.group(1))
    year = 1900 + yy if yy > ISRC_CENTURY_PIVOT else 2000 + yy
    return year if year <= datetime.date.today().year else None


def isrc_codes(value) -> frozenset[str]:
    """The well-formed ISRCs in a beets `isrc` field (several separated by ';', ',' or '/') or a MusicBrainz
    `isrcs` list, normalised (upper case, no spaces or dashes)."""
    codes = value if isinstance(value, (list, tuple, set, frozenset)) else re.split(r"[;,/]", str(value or ""))
    found = (re.sub(r"[\s-]", "", str(code or "")).upper() for code in codes)
    return frozenset(code for code in found if ISRC_RE.fullmatch(code))


def earlier_isrcs(item) -> list[tuple[int, str]]:
    """[(assignment year, ISRC)] of the item's ISRCs (beets field `isrc`, several separated by ';') assigned in an
    earlier year than its stored first release date, earliest first; [] without a stored date."""
    own = year_of(item.get(DATE_FIELD))
    if not own:
        return []
    value = item.get("isrc") or ""
    codes = value if isinstance(value, (list, tuple)) else re.split(r"[;,/]", str(value))
    found = set()
    for code in codes:
        code = re.sub(r"[\s-]", "", str(code or "")).upper()
        year = isrc_year(code)
        if year and year < own:
            found.add((year, code))
    return sorted(found)


def from_musicbrainz(obj) -> bool:
    """Was this item/album/info matched with MusicBrainz? Empty `data_source` (imports from before beets stored it)
    counts as MusicBrainz, like beets' own `mbsync`; "MusicBrainzPseudoRelease" (mbpseudo) is MusicBrainz too."""
    source = obj.get("data_source") if hasattr(obj, "get") else None
    return not source or str(source).strip().lower().startswith("musicbrainz")


def check_album(info) -> None:
    """Drop impossible dates, mark doubtful ones – on the AlbumInfo before it is applied to items."""
    if not from_musicbrainz(info):
        return
    release = (int(info.get("year") or 0), int(info.get("month") or 0), int(info.get("day") or 0))
    original = (int(info.get("original_year") or 0), int(info.get("original_month") or 0),
                int(info.get("original_day") or 0))
    compilation = bool(info.get("va")) or "compilation" in [str(t).lower() for t in info.get("albumtypes") or []]
    for track in info.tracks or []:
        value = track.get(DATE_FIELD)
        if value is None:
            continue
        date = parse_date(value)
        if date is None or (release[0] and not earlier_or_same(date, release)):
            for field in (DATE_FIELD, SUSPECT_FIELD):
                track.pop(field, None)
            continue
        if not compilation and original[0] and not earlier_or_same(date, original):
            for field in (DATE_FIELD, SUSPECT_FIELD):
                track.pop(field, None)
            continue
        # on a compilation a song is normally older than the compilation; "not earlier" (same day, same year with
        # unknown month, or later – a track that only exists on a later edition) is the doubtful case
        if compilation and original[0] and earlier_or_same(original, date):
            track[SUSPECT_FIELD] = 1
        else:
            track.pop(SUSPECT_FIELD, None)


def _comparable(values: dict) -> dict:
    """Flexible fields come back from the database as text – compare everything as text, leave out empty ones."""
    return {k: str(v) for k, v in values.items() if v not in (None, "", 0)}


def year_of(value) -> int:
    """Year of a date text; 0 when unknown – like beets' own `year` (and safe in numeric range queries)."""
    date = parse_date(value)
    return date[0] if date else 0


class LookupFailed(Exception):
    """A MusicBrainz request failed: the answer is unknown - never treat that as "no original" (would delete data)."""


class ServiceHTTPError(Exception):
    """An HTTP answer other than 200 from a service asked without beets' client (AcoustID)."""

    def __init__(self, status_code: int):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class ServiceDown(Exception):
    """Not asked: an earlier request of the same album already failed for a transient reason (circuit breaker - in an
    outage every request costs beets' own retries, half a minute or more)."""

    def __init__(self, reason: str):
        super().__init__(f"{reason} earlier in this album - not asked again")
        self.reason = reason


TOO_MANY_ERRORS_RE = re.compile(r"too many (\d{3}) error responses")


def transient_reason(exc: BaseException | None, service: str = "MusicBrainz") -> str | None:
    """Short reason ("MusicBrainz HTTP 503", "MusicBrainz timeout", "MusicBrainz unreachable") when a request failed
    for a reason that may be gone later - connection error, timeout, HTTP 429 or 5xx, also behind beets' retries
    ("Max retries exceeded") -, else None: "not found" (404), any other HTTP status or an unexpected answer is no
    reason to try again. Follows the exception's cause chain."""
    import requests  # a dependency of beets

    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, ServiceDown):
            return exc.reason
        status = getattr(exc, "status_code", None)
        if status is None:
            status = getattr(getattr(exc, "response", None), "status_code", None)
        if isinstance(status, int) and not isinstance(status, bool):
            return f"{service} HTTP {status}" if status == 429 or 500 <= status <= 599 else None
        if isinstance(exc, requests.exceptions.RetryError):
            match = TOO_MANY_ERRORS_RE.search(str(exc))
            return f"{service} HTTP {match.group(1)}" if match else f"{service} unreachable"
        if isinstance(exc, (requests.exceptions.Timeout, TimeoutError)):
            return f"{service} timeout"
        if isinstance(exc, (requests.exceptions.ConnectionError, ConnectionError)):
            match = TOO_MANY_ERRORS_RE.search(str(exc))
            return f"{service} HTTP {match.group(1)}" if match else f"{service} unreachable"
        exc = exc.__cause__ or exc.__context__
    return None


def pending_summary(reasons) -> str:
    """'3 tracks still pending (MusicBrainz unreachable) - run again later: beet firstreleasedate --pending'."""
    reasons = [r for r in reasons if r]
    services = sorted({r.split()[0] for r in reasons}) or ["MusicBrainz"]
    count = len(reasons)
    return (f"{count} track{'s' if count != 1 else ''} still pending ({' / '.join(services)} unreachable) - "
            f"run again later: beet firstreleasedate --pending")


def is_not_found(exc: BaseException) -> bool:
    """Did MusicBrainz answer 404 Not Found (beets' HTTPNotFoundError, or an HTTPError with status 404)? A network
    error, a timeout or any other status is never "not found"."""
    try:
        from beetsplug._utils.requests import HTTPNotFoundError

        if isinstance(exc, HTTPNotFoundError):
            return True
    except ImportError:  # pragma: no cover - beets internals moved
        pass
    response = getattr(exc, "response", None)
    return getattr(response, "status_code", None) == 404


class AdoptionUnknown(LookupFailed):
    """The AcoustID adoption step could not decide (AcoustID or a MusicBrainz request in that step failed, a release
    status cannot be told, an unexpected error). MusicBrainz has already answered "no relationship": only a value
    adopted via AcoustID is kept, a relationship-based original follows that answer."""


class AdoptionSkipped(AdoptionUnknown):
    """The adoption research was not made: the user confirmed the track (CONFIRMED_FIELD). Stored values stay as with
    AdoptionUnknown, but the track is decided - no failure, no pending mark."""


ACOUSTID_URL = "https://api.acoustid.org/v2/track/list_by_mbid"
ACOUSTID_USER_AGENT = "beets-firstreleasedate (+https://github.com/Taruper/beets-firstreleasedate)"
ACOUSTID_INTERVAL = 1.0  # seconds between requests - AcoustID allows 3 per second, we use at most 1
ACOUSTID_TIMEOUT = 10.0
ACOUSTID_BATCH = 10  # recording ids per request
ACOUSTID_MAX_FAILURES = 3  # failed requests after which AcoustID is not asked again in this run
ACOUSTID_MAX_CANDIDATES = 10  # --candidates: earlier recordings compared per track (evidence only)
# adoption: more related recordings (same base title, at least one of the track's artists) than this -> only the
# earlier candidates are compared by AcoustID, and only "none of them shares an AcoustID" is decided
ACOUSTID_MAX_POOL = 30
# adoption: its own phrase search (arid AND recording) reads at most 3 x 100 results; when MusicBrainz counts more,
# the conflict check is incomplete
ADOPTION_SEARCH_PAGES = 3
ACOUSTID_MODES = ("off", "list", "adopt")


class AcoustIDClient:
    """AcoustID track ids linked to MusicBrainz recordings - `track/list_by_mbid`, which needs no API key and no
    fingerprint. Never required: any failure (timeout, HTTP 429/5xx, unexpected answer) gives None ("unknown"),
    logged once; after ACOUSTID_MAX_FAILURES failures the run goes on without AcoustID. Answers are cached for the
    run; at most one request per ACOUSTID_INTERVAL seconds."""

    def __init__(self, log, get=None, interval: float = ACOUSTID_INTERVAL, timeout: float = ACOUSTID_TIMEOUT):
        self._log = log
        self._get = get
        self._interval, self._timeout = interval, timeout
        self._cache: dict[str, frozenset[str]] = {}
        self._last = None  # time.monotonic() when the last request ended
        self.failures = 0
        self.last_transient: str | None = None  # transient_reason of the last failed request ("AcoustID HTTP 503")

    def _http_get(self, url, **kwargs):
        if self._get is not None:
            return self._get(url, **kwargs)
        import requests  # a dependency of beets

        return requests.get(url, **kwargs)

    @property
    def exhausted(self) -> bool:
        """Too many failures in this run: AcoustID is not asked again."""
        return self.failures >= ACOUSTID_MAX_FAILURES

    def _wait(self) -> None:
        if self._last is not None:
            delay = self._last + self._interval - time.monotonic()
            if delay > 0:
                time.sleep(delay)

    def reset_failures(self) -> None:
        """Ask AcoustID again (the retry of an album's failed tracks after a pause)."""
        self.failures = 0

    def tracks(self, mbids) -> dict[str, frozenset[str]] | None:
        """{recording id: AcoustID track ids (empty when none)} for all `mbids`, or None when AcoustID could not be
        asked - unknown, never "no AcoustID"."""
        mbids = list(dict.fromkeys(m for m in mbids if m))
        missing = [m for m in mbids if m not in self._cache]
        if missing and self.exhausted:
            return None
        for start in range(0, len(missing), ACOUSTID_BATCH):
            chunk = missing[start:start + ACOUSTID_BATCH]
            self._wait()
            try:
                response = self._http_get(
                    ACOUSTID_URL, params=[("format", "json"), ("batch", "1"), *(("mbid", m) for m in chunk)],
                    timeout=self._timeout, headers={"User-Agent": ACOUSTID_USER_AGENT})
                if response.status_code != 200:
                    raise ServiceHTTPError(response.status_code)
                found = self._parse(response.json(), chunk)
            except Exception as exc:  # noqa: BLE001 – AcoustID is optional evidence, never a reason to fail
                self.failures += 1
                self.last_transient = transient_reason(exc, "AcoustID")
                if self.failures == 1:
                    self._log.warning("firstreleasedate: AcoustID not available, going on without it: {0}", exc)
                return None
            finally:
                self._last = time.monotonic()
            self._cache.update(found)
        return {m: self._cache[m] for m in mbids}

    @staticmethod
    def _parse(data, chunk: list[str]) -> dict[str, frozenset[str]]:
        if not isinstance(data, dict) or data.get("status") != "ok" or not isinstance(data.get("mbids"), list):
            raise ValueError(f"unexpected answer: {str(data)[:200]}")
        # AcoustID lists every requested id, an unknown one with "tracks": [] (checked live 2026-11-29): an id missing
        # from the answer is a malformed answer - unknown, never "no AcoustID"
        found = {}
        for entry in data["mbids"]:
            if isinstance(entry, dict) and entry.get("mbid") in chunk and isinstance(entry.get("tracks"), list):
                found[entry["mbid"]] = frozenset(t["id"] for t in entry.get("tracks") or []
                                                 if isinstance(t, dict) and t.get("id"))
        if set(found) != set(chunk):
            raise ValueError(f"answer without {sorted(set(chunk) - set(found))}")
        return found


class Overlay:
    """Read-only view of an item with some values replaced (`get` and `[]` only)."""

    def __init__(self, item, values: dict):
        self._item, self._values = item, values

    def get(self, key, default=None):
        return self._values[key] if key in self._values else self._item.get(key, default)

    def __getitem__(self, key):
        return self._values[key] if key in self._values else self._item[key]


class YearType(types.Integer):
    """beets integer (0 = unknown, numeric queries) that formats an unknown year as empty text, not '0'."""

    def format(self, value) -> str:
        return str(value) if value else ""


def stored_date(date: tuple[int, int, int]) -> tuple[int, int, int]:
    """The precision a date is STORED with (v0.5.0): January 1st counts as "only the year is known".

    MusicBrainz editors enter YYYY-01-01 as a placeholder for a year-only date, and it then becomes a recording's
    first release date (Katy Perry "Teenage Dream": 2010-01-01 from a withdrawn "Now: The Hits of Summer 2011"; the
    first Official release is 2010-07-23). A day is never invented: such a date is stored and written as "2010" -
    the year stays right, players sort it like any year-only date. Displays (work list) keep the exact value."""
    year, month, day = date
    return (year, 0, 0) if (month, day) == (1, 1) else date


def format_date(date: tuple[int, int, int]) -> str:
    year, month, day = date
    return f"{year:04d}" + (f"-{month:02d}" if month else "") + (f"-{day:02d}" if month and day else "")


def _linked(recording: dict, links: set[tuple[str, str]]) -> list[str]:
    return [rel["recording"]["id"] for rel in recording.get("recording_relations") or []
            if (rel.get("type"), rel.get("direction")) in links and rel.get("recording")]


def derived_from(recording: dict) -> list[str]:
    """Recording ids this recording was made from (remix/edit of) or is a remaster of (deprecated), from beets'
    normalised lookup data – the links whose date is used."""
    return _linked(recording, SOURCE_LINKS)


def duplicates_of(recording: dict) -> list[str]:
    """Earlier copies of the same recording linked with a deprecated relationship – MusicBrainz wants them merged."""
    return _linked(recording, DUPLICATE_LINKS)


def find_original(lookup, recording_id: str, own) -> tuple[str, str] | None:
    """Follow version links (up to MAX_HOPS) → (recording id, date) of the earliest source recording that came out
    strictly earlier than `own` (the recording's own first release date); None if there is none.

    Without an own date there is nothing to compare with: no original (better no date than a wrong one - a source
    date could even be later than the release you own), and no request is made."""
    if not own:
        return None
    best = None
    seen, queue = {recording_id}, [recording_id]
    for _ in range(MAX_HOPS + 1):
        nxt = []
        for rid in queue:
            data = lookup(rid) or {}
            date = parse_date(data.get("first_release_date"))
            if rid != recording_id and date and (best is None or not earlier_or_same(best[1], date)):
                best = (rid, date)
            for target in derived_from(data):
                if target not in seen:
                    seen.add(target)
                    nxt.append(target)
        if not nxt:
            break
        queue = nxt
    if best is None or earlier_or_same(own, stored_date(best[1])):
        return None  # a January 1st placeholder in the own year is no proof of an earlier original
    return best[0], format_date(stored_date(best[1]))


def is_compilation(item) -> bool:
    kinds = item.get("albumtypes") or []
    if isinstance(kinds, str):
        kinds = [k.strip() for k in kinds.split(";")]
    return bool(item.get("comp")) or "compilation" in [str(k).lower() for k in kinds]


BRACKETS_RE = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")
NON_WORD_RE = re.compile(r"[^\w]+")


def title_version_part(title: str) -> str:
    """The version notes of a title - its brackets and what follows " - ": 'America (2020 remastered)' →
    '(2020 remastered)'. The base title itself never counts ("Mix It Up", "Remix to Ignition" are song names)."""
    title = title or ""
    parts = [part.strip() for part in BRACKETS_RE.findall(title)]
    if " - " in title:
        parts.append(title.split(" - ", 1)[1])
    return " ".join(parts)


# "Original Mix" / "Original Version" name the plain version (electronic releases), never a remix or another version
ORIGINAL_VERSION_RE = re.compile(r"\boriginal\s+(mix|version)\b", re.IGNORECASE)


def without_original(text: str) -> str:
    return ORIGINAL_VERSION_RE.sub(" ", text or "")


def words(pattern: re.Pattern, text: str) -> frozenset[str]:
    """Version words of `pattern` found in `text`, lower case, without spaces/hyphens/apostrophes ("Re-Recorded" and
    "rerecorded" are the same word)."""
    return frozenset(re.sub(r"[\s'’-]", "", m.group(0).lower()) for m in pattern.finditer(text or ""))


class Candidate(NamedTuple):
    """An earlier recording that may be the same as the track's: MusicBrainz id, first release date, length
    difference in seconds (None = unknown), label to print, and title + disambiguation (for version words)."""

    id: str
    date: str
    diff: int | None
    label: str
    text: str = ""


def candidate_text(candidate) -> str:
    return candidate[4] if len(candidate) > 4 else ""


LENGTH_TOLERANCE = 5  # seconds – remasters/edits of the same recording differ by a second or two
VERSION_LENGTH_TOLERANCE = 15  # a remix may be a little longer or shorter than its source
# a different performance or product – never a merge target (MusicBrainz Style/Recording: "different performances …
# always separate recordings"); only offered when the track itself is one of these. "Taylor's Version" & co. are
# re-recordings by the same artist of the same work – same title, often the same length.
OTHER_PERFORMANCE_RE = re.compile(
    r"\b(live|karaoke|instrumental|a ?cappella|demo|re-?recorded|re-?recording|cover|acoustic|unplugged)\b"
    r"|\b\w+['’]s version\b",
    re.IGNORECASE)
# attributes of the work relationship ("recording of") that mark a different performance or only part of the work
OTHER_PERFORMANCE_ATTRIBUTES = {"live", "cover", "partial", "instrumental", "medley", "karaoke", "a cappella"}


# console output stays ASCII apart from "±" (Windows consoles show an en dash or an ellipsis as "?")
EVIDENCE_LABELS = {
    "A": "same ISRC as a recording from an earlier year - almost certainly the same recording, entered twice",
    "F": "same AcoustID (audio fingerprint) as an earlier recording of the same artist and title - very likely the "
         "same audio, check",
    "FA": "adopted via AcoustID - merge/link at MusicBrainz (the earlier recording's date is stored as original: same "
          "artist and title, shared AcoustID, earlier Official release)",
    "B1": "same artist and title, length ±2 s, earlier year, not only from a Bootleg/Promotion/Pseudo-Release - "
          "possibly the same recording, check",
    "W": "same artist, same work, earlier year, length ±5 s, neither live nor cover according to MusicBrainz - "
         "possibly the same recording, check",
    "B2": "same artist and title, earlier year, length ±3-5 s or unknown - weak hint",
    "V": "remix/edit/remaster without a link to its source",
    "C": "a version of its own (live, remix, cover, version ...) - the date is right",
    "E": "earlier version only in the same year (e.g. a single ahead of the album) - no matter for the song year",
    "D": "nothing earlier at MusicBrainz - usually really first released on this album",
    "M": "linked as identical (deprecated \"first track release\"/\"remaster\") - merge at MusicBrainz",
    "S": "the date only comes from a Bootleg/Promotion/Pseudo-Release - possibly too early",
    "I": "an ISRC of this track was assigned in an earlier year than the stored first release - evidence to check, "
         "never applied",
}
LISTED = {"A", "F", "FA", "B1", "W", "V", "M", "S", "I"}
OWN_VERSION_RE = re.compile(r"\b(live|remix|remixed|mix|version|edit|cover|re-?recorded|re-?recording|acoustic|demo|"
                            r"dub|instrumental|unplugged|extended|rework|reprise|medley)\b", re.IGNORECASE)


def own_kind_of(item, rec: dict) -> frozenset[str]:
    """Version words of the track itself ("acoustic", "mix", "live", ...) - "Original Mix" does not count."""
    return words(OWN_VERSION_RE, without_original(f"{item.get('title') or ''} {rec.get('disambiguation') or ''}"))


def close_candidates(item, rec: dict, found: list) -> list:
    """Candidates that may make a B1: earlier year, length ±2 s, and - for a version of its own - exactly the same
    version words."""
    own = year_of(item.get(DATE_FIELD))
    close = [c for c in found if own and 0 < year_of(c[1]) < own and c[2] is not None and c[2] <= 2]
    own_kind = own_kind_of(item, rec)
    if own_kind:
        close = [c for c in close if words(OWN_VERSION_RE, without_original(candidate_text(c))) == own_kind]
    return close


def evidence_class(item, rec: dict, isrc_hits: list[dict], found: list, unlinked: bool,
                   work_hits: list | tuple = (), acoustid_hits: list | tuple = (),
                   not_for_b1: set | frozenset = frozenset()) -> str:
    """How strong is the evidence that an earlier version of this recording exists at MusicBrainz?

    `acoustid_hits`: [(candidate, shared AcoustID track ids)] - earlier recordings sharing an AcoustID with the track.
    `not_for_b1`: candidate ids that must not make a B1 - their date only comes from a Bootleg/Promotion/Pseudo-Release
    (or their status could not be checked); they still count as weak hints (B2)."""
    own = year_of(item.get(DATE_FIELD))
    if unlinked:
        return "V"
    if own and any(0 < year_of(h.get("first_release_date")) < own for h in isrc_hits):
        return "A"
    if own and any(0 < year_of(hit[0][1]) < own for hit in acoustid_hits):
        return "F"
    earlier = [c for c in found if own and 0 < year_of(c[1]) < own]
    # a version of its own ("acoustic", "mix", "live"): only a candidate of exactly the same kind is evidence
    if [c for c in close_candidates(item, rec, found) if c[0] not in not_for_b1]:
        return "B1"
    if own_kind_of(item, rec):
        return "C"
    if any(own and 0 < year_of(c[1]) < own for c in work_hits):
        return "W"
    if earlier:
        return "B2"
    if found or isrc_hits or work_hits:
        return "E"
    return "D"


def case_of(unlinked: bool, disambiguation: str) -> tuple[str, str]:
    """(what the track probably is, what the MusicBrainz rules say to do) – Style/Recording, recording relationships."""
    text = (disambiguation or "").lower()
    if unlinked and "remaster" in text:
        return ("remaster - the same recording as the original at MusicBrainz",
                "check a merge (into the older recording), only if identical; \"remaster of\" is deprecated")
    if unlinked and re.search(r"\bedit\b", text):
        return ("edit (shortened version) - a recording of its own",
                "add the relationship \"edit of\" from this recording to its source")
    if unlinked:
        return ("remix/mix - a recording of its own",
                "add the relationship \"remix of\" from this recording to its source")
    return ("compilation recording only known from here at MusicBrainz - probably a duplicate of the original",
            "check a merge, ONLY if identical (AcoustID, length ±5 s, no re-recording, no other mix)")


def version_notes(recording: dict, item=None) -> str:
    """Where a recording states that it is a version: its disambiguation and the notes in its title ("America (2020
    remastered)", "Rock Me Amadeus (The Gold mix - rough)") - the track's title when the lookup has none."""
    title = recording.get("title") or (item.get("title") if item is not None else "") or ""
    return without_original(f"{title_version_part(title)} {recording.get('disambiguation') or ''}").strip()


def acoustid_case(hits: list) -> tuple[str, str]:
    """(case, action) for class F: merge when the lengths match, else a link ("edit of") - MusicBrainz merges only
    identical recordings, a trimmed re-release is an edit."""
    diffs = [c[2] for c, _ in hits]
    if diffs and all(d is not None and d <= LENGTH_TOLERANCE for d in diffs):
        return ("the same audio as an earlier recording (shared AcoustID), entered twice",
                "check a merge (into the older recording), only if identical")
    return ("the same audio as an earlier recording (shared AcoustID), but the length differs (trimmed or extended)",
            "add the relationship \"edit of\" from this recording to the earlier one (no merge: lengths differ) - "
            "the plugin then follows it")


def base_title(title: str) -> str:
    """'Cold as Ice (2008 Remaster)' → 'Cold as Ice' – what to search for."""
    return BRACKETS_RE.sub("", title or "").split(" - ")[0].strip() or (title or "")


def title_key(title: str) -> str:
    return NON_WORD_RE.sub("", base_title(title).casefold())


def artist_ids(item) -> set[str]:
    ids = item.get("mb_artistids") or []
    if isinstance(ids, str):
        ids = ids.split(";")
    ids = [i.strip() for i in ids if i and i.strip()]
    return set(ids or [i.strip() for i in (item.get("mb_artistid") or "").split(";") if i.strip()])


def credited_ids(rec: dict) -> set[str]:
    """Artist ids of a recording's artist credit (beets' normalised MusicBrainz data)."""
    return {c.get("artist", {}).get("id") for c in rec.get("artist_credit") or [] if isinstance(c, dict)} - {None}


def candidates(item, results, tolerance: int | None = LENGTH_TOLERANCE) -> list[Candidate]:
    """MusicBrainz search results → earlier recordings of the same song: [Candidate(recording id, date, length diff s,
    label, title + disambiguation)] – other performances (live, demo, …) left out. `tolerance` None: any length
    (AcoustID evidence - trimmed re-releases differ by half a minute)."""
    own = parse_date(item.get(DATE_FIELD))
    own_kind = {m.lower() for m in OTHER_PERFORMANCE_RE.findall(item.title or "")}
    artists = artist_ids(item)
    found = []
    for rec in results:
        # MusicBrainz' search joins terms with OR: results may be the same title by someone else – keep only
        # recordings credited to (one of) the track's artists
        if artists and not artists & credited_ids(rec):
            continue
        date = parse_date(rec.get("first_release_date"))
        if (not date or rec.get("video") or rec.get("id") == item.mb_trackid
                or title_key(rec.get("title", "")) != title_key(item.title)):
            continue  # a music video is always its own recording at MusicBrainz
        kinds = {m.lower() for m in OTHER_PERFORMANCE_RE.findall(f"{rec.get('disambiguation') or ''} "
                                                                  f"{rec.get('title') or ''}")}
        if kinds - own_kind:
            continue
        if own and earlier_or_same(own, date):  # not earlier than the doubtful date → no help
            continue
        diff = None
        if rec.get("length") and item.length:
            diff = round(abs(rec["length"] / 1000 - item.length))
            if tolerance is not None and diff > tolerance:
                continue
        disambiguation = rec.get("disambiguation") or ""
        label = disambiguation
        if (rec.get("title") or "") != (item.title or ""):  # same base title, other notes: show them
            label = rec.get("title", "") + (f" ({disambiguation})" if disambiguation else "")
        found.append(Candidate(rec["id"], rec["first_release_date"], diff, label,
                               f"{rec.get('title') or ''} {disambiguation}"))
    return sorted(found, key=lambda c: (c[2] is None, parse_date(c[1])))


def work_attributes(rec: dict, work_id: str) -> set[str]:
    """Attributes of the recording's "recording of" link to this work (live, cover, partial, …), lower case."""
    return {str(a).lower() for rel in rec.get("work_relations") or []
            if rel.get("type") == "performance" and (rel.get("work") or {}).get("id") == work_id
            for a in rel.get("attributes") or []}


def work_candidates(item, recordings, work_id: str, tolerance: int = LENGTH_TOLERANCE) -> list[Candidate]:
    """Recordings of the track's work (MusicBrainz browse with artist credits and work links) → earlier recordings
    that may be the same recording, not merged yet: [(recording id, date, length diff s, title / disambiguation)].

    Only recordings credited to exactly the same artists, of the same kind of performance (a live, cover, partial,
    instrumental or medley link at MusicBrainz, or such words in title/disambiguation, only when the track is one
    too), no music videos, length within `tolerance` when both are known, first released strictly earlier."""
    artists = artist_ids(item)
    if not artists:
        return []
    own = parse_date(item.get(DATE_FIELD))
    own_rec = next((r for r in recordings if r.get("id") == item.mb_trackid), {})
    own_attrs = work_attributes(own_rec, work_id)
    own_kind = {m.lower() for m in OTHER_PERFORMANCE_RE.findall(f"{item.title or ''} "
                                                                f"{own_rec.get('disambiguation') or ''}")}
    found = []
    for rec in recordings:
        if rec.get("id") == item.mb_trackid or rec.get("video") or credited_ids(rec) != artists:
            continue
        attrs = work_attributes(rec, work_id)
        if (attrs & OTHER_PERFORMANCE_ATTRIBUTES) - own_attrs:
            continue
        kinds = {m.lower() for m in OTHER_PERFORMANCE_RE.findall(f"{rec.get('title') or ''} "
                                                                  f"{rec.get('disambiguation') or ''}")}
        if kinds - own_kind:
            continue
        date = parse_date(rec.get("first_release_date"))
        if not date or (own and earlier_or_same(own, date)):
            continue
        diff = None
        if rec.get("length") and item.length:
            diff = round(abs(rec["length"] / 1000 - item.length))
            if diff > tolerance:
                continue
        label = rec.get("title") or ""
        if rec.get("disambiguation"):
            label += f" ({rec['disambiguation']})"
        found.append(Candidate(rec["id"], rec["first_release_date"], diff, label,
                               f"{rec.get('title') or ''} {rec.get('disambiguation') or ''}"))
    return sorted(found, key=lambda c: (c[2] is None, parse_date(c[1])))


# release statuses MusicBrainz counts for first-release-date although they are no regular release; only
# "Cancelled" is left out there (musicbrainz-server, MBS-12800)
DOUBTFUL_STATUSES = {"bootleg", "promotion", "pseudo-release"}
NOT_COUNTED_STATUSES = {"cancelled"}
MAX_STATUS_CHECKS = 5  # --candidates: release browses per track to check B1/F candidates


def _sort_key(date: tuple[int, int, int]) -> tuple[int, int, int]:
    """MusicBrainz orders release dates with unknown month/day last ("1980-05" before "1980")."""
    return date[0], date[1] or 13, date[2] or 32


def release_date(release: dict) -> tuple[int, int, int] | None:
    """Earliest date of a release (its date or any release event), None if it has none."""
    dates = [parse_date(e.get("date")) for e in release.get("release_events") or []]
    dates = [d for d in [*dates, parse_date(release.get("date"))] if d]
    return min(dates, key=_sort_key) if dates else None


def status_of(release: dict) -> str:
    return str(release.get("status") or "").lower()


def _dated(releases: list[dict]) -> list[tuple[tuple[int, int, int], dict]]:
    return [(d, r) for r in releases or [] if (d := release_date(r)) and status_of(r) not in NOT_COUNTED_STATUSES]


def earliest_releases(first_release_date, releases: list[dict]) -> list[dict] | None:
    """The releases a recording's first release date comes from (the earliest ones as MusicBrainz counts them); None
    when the releases given do not explain the date (incomplete list, data changed since)."""
    first = parse_date(first_release_date)
    dated = _dated(releases)
    if not first or not dated:
        return None
    best = min(_sort_key(d) for d, _ in dated)
    if best != _sort_key(first):
        return None
    return [r for d, r in dated if _sort_key(d) == best]


def status_hint(first_release_date, releases: list[dict]) -> tuple[list[dict], str | None] | None:
    """Does the recording's first release date only come from Bootleg / Promotion / Pseudo-Release releases?
    → (those earliest releases, earliest date of the other releases or None); None when not, or when the releases
    given do not explain the date (incomplete list, data changed since)."""
    earliest = earliest_releases(first_release_date, releases)
    if not earliest or not all(status_of(r) in DOUBTFUL_STATUSES for r in earliest):
        return None
    others = [d for d, r in _dated(releases) if status_of(r) not in DOUBTFUL_STATUSES]
    return earliest, format_date(min(others, key=_sort_key)) if others else None


def official_first_release(first_release_date, releases: list[dict] | None) -> bool | None:
    """Does the recording's first release date come from an Official release? True / False; None when that cannot be
    told (no or too many releases read, releases that do not explain the date)."""
    if releases is None:
        return None
    earliest = earliest_releases(first_release_date, releases)
    if earliest is None:
        return None
    return any(status_of(r) == "official" for r in earliest)


# words that make a recording another version of a song for the AcoustID adoption: a candidate is only adopted when
# its title and disambiguation carry exactly the same of these words as the track (broader than the work list on
# purpose - better no date than a wrong one)
DIFFERENT_VERSION_RE = re.compile(
    r"\b(live|remix|remixed|mix|mixed|version|edit|edited|cover|re-?recorded|re-?recording|re-?record|acoustic|demo|"
    r"dub|instrumental|unplugged|extended|rework|reprise|medley|karaoke|a ?cappella|remaster|remastered|mono|"
    r"stereo|radio|single|session|take|alternate|alternative|rough|outtake|rehearsal|orchestral|piano|clean|"
    r"explicit|censored|sped|slowed|reverb|early|original|bonus|recording|recorded|new|remake|studio|orchestra|"
    r"(?:18|19|20)\d{2})\b"
    r"|\b\w+['’]s version\b",
    re.IGNORECASE)


def full_title_key(title: str) -> str:
    """The whole title (notes in brackets included), without case, spaces and punctuation:
    'Nemur (Walls of Guitars) (acoustic)' and 'Nemur (Walls of Guitars acoustic)' are the same."""
    return NON_WORD_RE.sub("", (title or "").casefold())


def lucene_phrase(value: str) -> str:
    """A quoted Lucene phrase: inside quotes only the quote and the backslash are special (checked live: titles with
    apostrophes, "&", "/", brackets and other Lucene specials parse and match)."""
    return '"' + re.sub(r'(["\\])', r"\\\1", value or "") + '"'


IN_WORD_PUNCTUATION_RE = re.compile(r"(?<=\w)[^\w\s]+(?=\w)")


def title_variants(title: str) -> list[str]:
    """The title and its spellings without in-word punctuation - removed and replaced by a space: "Don't Let Me Down"
    → also "Dont Let Me Down" and "Don t Let Me Down". MusicBrainz' phrase search treats them as different titles
    (checked live: 404 vs 2 results for The Beatles), `title_key` as the same. Only variants that differ."""
    variants = [title, IN_WORD_PUNCTUATION_RE.sub("", title), IN_WORD_PUNCTUATION_RE.sub(" ", title)]
    return list(dict.fromkeys(v for v in variants if v))


def adoption_query(artist_id: str, title: str) -> str:
    """MusicBrainz search for the recordings of one artist with this title as a phrase (or one of its spelling
    variants) - both terms required (beets' own `search` joins its terms with OR: a million results for a common
    title). One query, so MusicBrainz' `count` covers all variants."""
    phrases = [lucene_phrase(v) for v in title_variants(title)]
    recording = phrases[0] if len(phrases) == 1 else "(" + " OR ".join(phrases) + ")"
    return f"arid:{lucene_phrase(artist_id)} AND recording:{recording}"


def adoption_related(item, results) -> list[dict]:
    """Every search result credited to at least one of the track's artists with the same base title (`title_key`) -
    whatever its year, title notes, disambiguation or further artists ("feat. X"). All of them are compared by
    AcoustID: one that shares an AcoustID with the track but is another version (a re-recording, a remaster, a live
    take) or may be earlier is conflicting evidence. Only recordings credited to exactly the track's artists can be
    adopted from (`adoption_pool`)."""
    artists = artist_ids(item)
    key = title_key(item.get("title") or "")
    if not artists or not key:
        return []
    found, seen = [], {item.get("mb_trackid")}
    for rec in results or []:
        if rec.get("id") and rec["id"] not in seen and credited_ids(rec) & artists \
                and title_key(rec.get("title") or "") == key:
            seen.add(rec["id"])
            found.append(rec)
    return found


def adoption_pool(item, results) -> list[dict]:
    """Search results that may be adopted from: recordings credited to exactly the track's artists, with the same
    title (also the notes in brackets), no music video, first released at least one calendar year earlier. Earliest
    first, all of them (the caller refuses to decide on more than ACOUSTID_MAX_POOL)."""
    own_year = year_of(item.get(DATE_FIELD))
    artists = artist_ids(item)
    title = item.get("title") or ""
    if not own_year or not artists or not title:
        return []
    pool = []
    for rec in results or []:
        year = year_of(rec.get("first_release_date"))
        if (rec.get("id") == item.get("mb_trackid") or rec.get("video") or credited_ids(rec) != artists
                or not year or year >= own_year
                or title_key(rec.get("title") or "") != title_key(title)
                or full_title_key(rec.get("title")) != full_title_key(title)):
            continue
        pool.append(rec)
    pool.sort(key=lambda r: _sort_key(parse_date(r["first_release_date"])))
    return pool


def normalised(text: str) -> str:
    return NON_WORD_RE.sub("", (text or "").casefold())


def same_length(item, rec: dict) -> bool:
    """Both lengths known and within LENGTH_TOLERANCE - a trimmed or extended release is an edit, not the same."""
    return bool(rec.get("length") and item.get("length")
                and abs(rec["length"] / 1000 - float(item.get("length"))) <= LENGTH_TOLERANCE)


ADOPT, NO, UNKNOWN = "adopt", "no", "unknown"
DEFINITE = ("conflict:", "no shared AcoustID:")  # "no" reasons that more search results could not change


def audio_link(item, own_rec: dict, rec: dict, acoustids: dict) -> str | None:
    """How a recording is the same audio as the track: ACOUSTID_SOURCE (a shared AcoustID track id - checked first),
    ISRC_SOURCE (v0.5.0: a shared ISRC - the track's beets field `isrc` or its recording's `isrcs` against the
    recording's `isrcs` from the search results) or None."""
    own_ids = acoustids.get(item.get("mb_trackid")) or frozenset()
    if own_ids & (acoustids.get(rec.get("id")) or frozenset()):
        return ACOUSTID_SOURCE
    own_isrcs = isrc_codes(item.get("isrc")) | isrc_codes(own_rec.get("isrcs"))
    if own_isrcs & isrc_codes(rec.get("isrcs")):
        return ISRC_SOURCE
    return None


def adoption_choice(item, own_rec: dict, pool: list[dict], acoustids: dict, official,
                    related: list[dict] | tuple = ()) -> tuple[str, str | None, str]:
    """Is an earlier recording's date adopted for a doubtful track? → ("adopt", recording id, date), ("no", None,
    reason) or ("unknown", None, reason) - unknown keeps what is stored, "no" removes it.

    Two independent signals are required - the same audio (a shared AcoustID track id or, since v0.5.0, a shared
    ISRC: `audio_link`; "the AcoustID" below means either) AND the same song by name
    (exactly the same artists and title, `adoption_pool`) - plus, for every recording sharing an AcoustID with the
    track - in the pool and in `related` (all recordings of the same artists and base title, any year or title notes,
    see adoption_related) - any other outcome is conflicting evidence, nothing is adopted:
    * the same normalised disambiguation and exactly the same version words as the track (no live, demo, remaster,
      "1962 recording", "new recording", ... beyond them; a single mis-submitted AcoustID can link a re-recording);
    and for the recording adopted from:
    * both lengths known and within ±5 s (a trimmed re-release stays class F: list only);
    * its date comes from an Official release (`official(id, date)` → True/False/None; None = cannot be told);
    * all qualifying recordings agree on the year, and no recording sharing the AcoustID that does not qualify
      (bootleg-only, other length, other title notes such as "(From the film X)", other artists) is from an earlier
      year. When dates within that year differ or may be earlier ("1990" vs 1990-05-01), only the year is adopted.
    `acoustids`: {recording id: AcoustID track ids} for the track and the pool."""
    if not (acoustids.get(item.get("mb_trackid")) or isrc_codes(item.get("isrc"))
            or isrc_codes(own_rec.get("isrcs"))):
        return NO, None, "no shared AcoustID: the track has none (and no ISRC)"
    shared = [rec for rec in pool if audio_link(item, own_rec, rec, acoustids)]
    if not shared:
        return NO, None, "no shared AcoustID: no earlier recording shares one (nor an ISRC)"
    own_words = words(DIFFERENT_VERSION_RE, f"{item.get('title') or ''} {own_rec.get('disambiguation') or ''}")
    own_disambiguation = normalised(own_rec.get("disambiguation"))
    pool_ids = {rec["id"] for rec in shared}
    others_sharing = [rec for rec in related
                      if rec.get("id") not in pool_ids and rec.get("id") != item.get("mb_trackid")
                      and audio_link(item, own_rec, rec, acoustids)]
    for rec in [*shared, *others_sharing]:
        if (normalised(rec.get("disambiguation")) != own_disambiguation or own_words
                != words(DIFFERENT_VERSION_RE, f"{rec.get('title') or ''} {rec.get('disambiguation') or ''}")):
            return NO, None, "conflict: another version shares the AcoustID"
    qualifying, others = [], []
    for rec in shared:
        if not same_length(item, rec):
            others.append(rec)
            continue
        status = official(rec["id"], rec["first_release_date"])
        if status is None:
            return UNKNOWN, None, f"release status of {rec['id']} cannot be told"
        (qualifying if status else others).append(rec)
    if not qualifying:
        return NO, None, "no recording sharing the AcoustID qualifies"
    if len({year_of(r["first_release_date"]) for r in qualifying}) != 1:
        return NO, None, "conflict: the recordings disagree on the year"
    best = min(qualifying, key=lambda r: _sort_key(parse_date(r["first_release_date"])))
    best_date = parse_date(best["first_release_date"])
    qualifying_ids = {rec["id"] for rec in qualifying}
    year_only = False
    for rec in [*others, *others_sharing]:  # pool recordings that do not qualify, and all other related ones
        if rec.get("id") in qualifying_ids:
            continue
        date = parse_date(rec.get("first_release_date"))
        if not date or date == best_date or not earlier_or_same(date, best_date):
            continue
        if date[0] < best_date[0]:
            return NO, None, f"conflict: {rec['id']} shares the AcoustID, is earlier and does not qualify"
        year_only = True  # the same year, maybe earlier in it ("1990" vs 1990-05-01): only the year is certain
    dates = {format_date(stored_date(parse_date(r["first_release_date"]))) for r in qualifying}
    return ADOPT, best["id"], dates.pop() if len(dates) == 1 and not year_only else str(best_date[0])


def own_is_version(item, own_rec: dict) -> bool:
    """Does the track call itself a remix/edit/mix/remaster? Then its source belongs linked at MusicBrainz
    ("remix of", "edit of") - never adopted over AcoustID."""
    title_notes = without_original(title_version_part(item.get("title") or ""))
    return bool(VERSION_WORDS_RE.search(f"{title_notes} {version_notes(own_rec)}"))


def needs_status_check(item) -> bool:
    """Is the track's date earlier than its regular album's first release (a year earlier at least)? Normal for a
    single before the album – but also what a misdated bootleg or an early promo looks like."""
    own = year_of(item.get(DATE_FIELD))
    original = int(item.get("original_year") or 0)
    return bool(own and original and own < original and not is_compilation(item) and item.get("album_id"))


class FirstReleaseDatePlugin(BeetsPlugin):
    # typed like beets' own year fields: numeric queries (`recording_first_release_year:1970..1979`), empty when unset
    item_types: ClassVar[dict[str, types.Type]] = {YEAR_FIELD: YearType(), SUSPECT_FIELD: types.NullInteger(),
                                                   ORIG_YEAR_FIELD: YearType(),
                                                   UNLINKED_FIELD: types.NullInteger(),
                                                   RETRY_FIELD: types.NullInteger(),
                                                   CHECKED_FIELD: types.STRING,
                                                   CONFIRMED_FIELD: types.NullInteger()}

    def __init__(self):
        super().__init__()
        self.add_media_field(DATE_FIELD, MediaField(
            MP3DescStorageStyle(TAG),
            MP4StorageStyle(f"----:com.apple.iTunes:{TAG}"),
            StorageStyle(TAG),
            ASFStorageStyle(f"beets/{TAG}"),
        ))
        self.add_media_field(ORIG_DATE_FIELD, MediaField(
            MP3DescStorageStyle(ORIG_TAG),
            MP4StorageStyle(f"----:com.apple.iTunes:{ORIG_TAG}"),
            StorageStyle(ORIG_TAG),
            ASFStorageStyle(f"beets/{ORIG_TAG}"),
        ))
        # `beet write` (without -f) only compares beets' own fixed tag fields and would miss a changed plugin tag
        from beets.library import Item

        Item._media_tag_fields = Item._media_tag_fields | set(TAG_FIELDS)
        self.config.add({"follow_versions": "compilations", "max_work_recordings": 200, "acoustid": "list",
                         "retry_pause": RETRY_PAUSE, "retry_on_import": False})
        for year_field, date_field in COMPUTED_YEARS.items():
            self.template_fields[year_field] = lambda item, field=date_field: year_of(item.get(field))
        self._lookups: dict[str, dict] = {}
        self._works: dict[str, tuple[list[dict], int]] = {}
        self._release_lists: dict[tuple[str, int], list[dict] | None] = {}
        self._searches: dict[tuple[str, str], list[dict] | None] = {}  # None: the search failed in this run
        self._credited: dict[str, dict] = {}
        self._adoption_searches: dict[tuple[str, str], tuple[list[dict], bool] | None] = {}
        self._acoustid: AcoustIDClient | None = None
        self._mode_warned = False
        # transient_reason of every failed request in this run (appended, never cleared): a decision that raised
        # LookupFailed is "pending" when a new entry was added while it ran (see _pending_reason)
        self._transient: list[str] = []
        # circuit breaker, armed in fill and on import only: `_down` = MusicBrainz failed transiently in the current
        # album (later requests of the album fail at once); `_outage` = the retry of the previous album failed too
        # (the next album's failed tracks are marked pending without pause and retry)
        self._breaker = False
        self._down: str | None = None
        self._outage: str | None = None
        self._search_failures: dict[tuple[str, tuple[str, str]], str | None] = {}  # failed cached search -> reason
        # beets' re-import (`import -L`, same path again) copies the old flexible fields back after the new match
        # was applied; values this plugin decides on must come from the new match instead (removals are re-applied
        # in the import stage below, because beets only skips copying a field that has a new, non-empty value)
        from beets.importer import tasks as import_tasks

        for field in (*STORED_FIELDS, *RETRY_FIELDS):
            if field not in import_tasks.REIMPORT_FRESH_FIELDS_ITEM:
                import_tasks.REIMPORT_FRESH_FIELDS_ITEM.append(field)
        self.import_stages = [self.reapply]
        self.register_listener("mb_track_extract", self.extract)
        self.register_listener("import_task_apply", self.imported)
        self.register_listener("albuminfo_received", self.checked)
        self.register_listener("album_matched", self.synced)
        self.register_listener("write", self.writing)
        self.register_listener("after_write", self.written)

    @staticmethod
    def extract(data) -> dict:
        """Raw MusicBrainz recording (keys in snake_case) → extra fields for TrackInfo."""
        date = parse_date((data or {}).get("first_release_date"))
        if date is None:
            return {}
        return {DATE_FIELD: format_date(stored_date(date))}

    def checked(self, info) -> None:
        try:
            check_album(info)
        except Exception as exc:  # noqa: BLE001 – never break an import over an extra date
            self._log.warning("firstreleasedate: check skipped: {0}", exc)

    @staticmethod
    def _remove(item, fields) -> None:
        """Delete fields from the item; the tags of exactly the removed tag fields are deleted from the file on the
        next successful write (beets only writes fields that exist, so the old tag would stay in the file and come
        back with `beet update`)."""
        removed = set()
        for field in fields:
            if field in item.keys():
                del item[field]
                removed.add(field)
        if removed & set(TAG_FIELDS):
            set_pending_tags(item, pending_tags(item) | removed)

    def _set(self, item, values: dict) -> None:
        """Apply decided values (field -> value, None = remove) to an item."""
        for field, value in values.items():
            if value:
                if item.get(field) != value:
                    item[field] = value
            else:
                self._remove(item, [field])

    def writing(self, item, path, tags) -> None:
        """beets is about to write tags: delete the tags this plugin removed from the item (and only those), and never
        write an original date that is not strictly earlier than the recording's own date."""
        for field in pending_tags(item):
            if not item.get(field) and not tags.get(field):
                tags[field] = None  # MediaFile.update: None deletes the tag
        if (from_musicbrainz(item) and tags.get(ORIG_DATE_FIELD)
                and not original_allowed(tags.get(DATE_FIELD), tags[ORIG_DATE_FIELD], item.get(ORIG_SOURCE_FIELD))):
            tags[ORIG_DATE_FIELD] = None

    @staticmethod
    def written(item, path) -> None:
        """A write of the item's own file succeeded: the pending tag deletions are done."""
        if PENDING_FIELD not in item.keys() or path != item.path:
            return  # e.g. `convert` writing a copy: the item's own file still has the tags
        del item[PENDING_FIELD]
        # beets stores the item after writing in import, mbsync, `beet write`/`modify` and this plugin; delete the
        # row right away as well, so a caller that does not store cannot leave the flag behind
        db = getattr(item, "_db", None)
        if item.id and db is not None:
            try:
                with db.transaction() as tx:
                    tx.mutate(f"DELETE FROM {item._flex_table} WHERE entity_id=? AND key=?",
                              (item.id, PENDING_FIELD))
            except Exception:  # noqa: BLE001 – the next store does it anyway
                pass

    def _mb(self):
        if not hasattr(self, "_api"):
            from beetsplug._utils.musicbrainz import MusicBrainzAPI  # beets' own client: rate limit, retry, user agent

            self._api = MusicBrainzAPI()
        return self._api

    def _mb_guarded(self):
        """The MusicBrainz client for a request of a decision: raises ServiceDown instead when MusicBrainz already
        failed for a transient reason in this album (see _note)."""
        if self._down:
            raise ServiceDown(self._down)
        return self._mb()

    def _lookup(self, recording_id: str, strict: bool = False) -> dict:
        """Recording with its relations. strict=True raises LookupFailed instead of returning {} on a failed request -
        used wherever an empty answer would remove stored values (a network hiccup must never delete a date)."""
        if recording_id not in self._lookups:
            try:
                self._lookups[recording_id] = self._mb_guarded().get_recording(
                    recording_id, includes=["recording-rels", "isrcs"])  # isrcs: own audio for adoption (v0.5.0)
            except Exception as exc:  # noqa: BLE001 – a failed lookup must not break an import
                self._log.warning("firstreleasedate: recording {0} not available: {1}", recording_id, exc)
                self._note(exc)
                if strict:
                    raise LookupFailed(recording_id) from exc
                return {}
        return self._lookups[recording_id]

    def acoustid_mode(self) -> str:
        """"off" (never ask AcoustID), "list" (evidence in --candidates, default) or "adopt" (also adopt dates)."""
        value = self.config["acoustid"].get()
        if value is False or value is None:  # YAML reads `off` / `no` as false
            return "off"
        text = str(value).strip().lower()
        if text in ("off", "no", "false", "0", "none", ""):
            return "off"
        if text in ACOUSTID_MODES:
            return text
        if text not in ("yes", "true", "1", "on") and not self._mode_warned:
            self._mode_warned = True
            self._log.warning("firstreleasedate: acoustid: {0!r} unknown (off, list, adopt) - using list", value)
        return "list"

    def _acoustid_client(self) -> AcoustIDClient:
        if self._acoustid is None:
            self._acoustid = AcoustIDClient(self._log)
        return self._acoustid

    def _acoustid_tracks(self, mbids) -> dict[str, frozenset[str]] | None:
        """AcoustIDClient.tracks for a decision (adoption): a transient failure is noted, so the track becomes
        pending (see _pending_reason)."""
        found = self._acoustid_client().tracks(mbids)
        if found is None:
            self._renote_acoustid()
        return found

    def _renote_acoustid(self) -> None:
        if self._acoustid_client().last_transient:
            self._transient.append(self._acoustid_client().last_transient)

    def _note(self, exc: BaseException, service: str = "MusicBrainz") -> str | None:
        """Remember a transient failure of a request (see transient_reason); returns the reason or None."""
        reason = transient_reason(exc, service)
        if reason:
            self._transient.append(reason)
            if self._breaker and service == "MusicBrainz":
                self._down = reason  # the rest of this album is not asked again (_mb_guarded)
        return reason

    def _renote(self, key) -> None:
        """A failed search is cached for the run: its transient reason counts again for the next track asking."""
        if self._search_failures.get(key):
            self._transient.append(self._search_failures[key])

    def _pending_reason(self, mark: int) -> str | None:
        """The transient reason noted since `mark` (len(self._transient) before a decision started), or None."""
        return self._transient[-1] if len(self._transient) > mark else None

    def _reset_failures(self) -> None:
        """Before the retry of failed tracks: ask again what failed in this run (failed searches are cached as
        unknown so an overloaded server is not asked for every track; AcoustID stops after a few failures)."""
        for cache, kind in ((self._searches, "search"), (self._adoption_searches, "adoption")):
            failed = [key for key, value in cache.items() if value is None or (kind, key) in self._search_failures]
            for key in failed:
                del cache[key]
                self._search_failures.pop((kind, key), None)
        if self._acoustid is not None:
            self._acoustid.reset_failures()
        self._down = None

    def _retry_pause(self) -> None:
        """Wait `retry_pause` seconds (default RETRY_PAUSE) before asking once more."""
        try:
            seconds = float(self.config["retry_pause"].get())
        except (TypeError, ValueError):
            seconds = RETRY_PAUSE
        if seconds > 0:
            time.sleep(seconds)

    def _acoustid_evidence(self, item, results) -> list[tuple[Candidate, list[str]]]:
        """[(earlier recording of the same artist and title, AcoustID track ids it shares with the track)] - any
        length (trimmed re-releases differ by half a minute). [] when AcoustID is off or not reachable."""
        own = year_of(item.get(DATE_FIELD))
        if self.acoustid_mode() == "off" or not own:
            return []
        pool = [c for c in candidates(item, results, tolerance=None) if 0 < year_of(c.date) < own]
        pool = sorted(pool, key=lambda c: _sort_key(parse_date(c.date)))[:ACOUSTID_MAX_CANDIDATES]
        if not pool:
            return []
        tracks = self._acoustid_client().tracks([item.mb_trackid, *(c.id for c in pool)])
        if not tracks or not tracks.get(item.mb_trackid):
            return []
        own_ids = tracks[item.mb_trackid]
        return [(c, sorted(own_ids & tracks.get(c.id, frozenset()))) for c in pool
                if own_ids & tracks.get(c.id, frozenset())]

    def wants_versions(self, item) -> bool:
        mode = str(self.config["follow_versions"].get()).lower()
        if mode in ("no", "false", "0", "none"):
            return False
        return mode == "all" or is_compilation(item)

    def original_fields(self, item) -> dict:
        """{ORIG_*: value} for an item whose recording was made from an earlier one (MusicBrainz relationship, or -
        with `acoustid: adopt` - an earlier recording of the same audio, see acoustid_fields), else {}.
        Raises LookupFailed when MusicBrainz or AcoustID could not be asked - callers then keep the stored values."""
        if not item.get("mb_trackid") or not from_musicbrainz(item):
            return {}
        if self.wants_versions(item):
            strict = lambda rid: self._lookup(rid, strict=True)  # noqa: E731
            found = find_original(strict, item.get("mb_trackid"), parse_date(item.get(DATE_FIELD)))
            if found:
                rid, date = found
                return {ORIG_DATE_FIELD: date, ORIG_ID_FIELD: rid}
            own = strict(item.get("mb_trackid"))
            # a recording linked as identical ("first track release") has its link – class M, not "unlinked"
            if VERSION_WORDS_RE.search(version_notes(own, item)) and not derived_from(own) and not duplicates_of(own):
                return {UNLINKED_FIELD: 1}
        try:
            return self.acoustid_fields(item)
        except AdoptionUnknown:
            raise
        except LookupFailed as exc:
            raise AdoptionUnknown(str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 – one track's adoption must never stop an import or a refresh
            self._log.warning("firstreleasedate: AcoustID adoption skipped for {0}: {1}",
                              item.get("mb_trackid"), exc)
            raise AdoptionUnknown(str(exc)) from exc

    def acoustid_fields(self, item) -> dict:
        """`acoustid: adopt`: {original date, its recording id, source "acoustid" or "isrc"} for a doubtful (suspect)
        track when an earlier recording of the same artist and title shares an AcoustID (or an ISRC) with it and
        passes every rule of
        `adoption_choice`; else {}. MusicBrainz' own date field stays untouched.

        Costs (adopt only, suspect tracks only): the track's recording lookup (cached from follow_versions), one to
        ADOPTION_SEARCH_PAGES phrase-search requests (`adoption_query`, 100 results each; usually one), a lookup of a
        stored source the search did not return, AcoustID requests for every
        recording of the same artists and base title (10 ids each, at most ACOUSTID_MAX_POOL recordings), one release
        browse (up to 3 pages) per earlier candidate sharing an AcoustID with the same length. Raises
        AdoptionUnknown (or LookupFailed) when an answer is unknown - an unreachable server never removes an adopted
        date; a definite "no" (AcoustID answered, the track no longer suspect, ...) removes it.

        CHECKED_FIELD (v0.5.0) follows the same rule: CHECKED_REASON on the definite "nothing earlier" answer (the
        complete search has no earlier recording of the same artists and title, no own ISRC is from an earlier year),
        the stored value echoed where no research was made (not adopt, incomplete search), absent (= removed) on every
        other answer. A track confirmed by the user (CONFIRMED_FIELD) raises AdoptionSkipped before any request."""
        own = parse_date(item.get(DATE_FIELD))
        if not item.get(SUSPECT_FIELD):
            return {}
        keep_check = {CHECKED_FIELD: item.get(CHECKED_FIELD)} if item.get(CHECKED_FIELD) else {}
        if not own or not item.get("mb_artistid") or not item.get("title") or self.acoustid_mode() != "adopt":
            return keep_check
        if item.get(CONFIRMED_FIELD):
            raise AdoptionSkipped("confirmed by the user")
        if self._acoustid_client().exhausted:
            self._renote_acoustid()
            raise AdoptionUnknown("AcoustID not available in this run")
        own_rec = self._lookup(item.get("mb_trackid"), strict=True)
        if own_is_version(item, own_rec):
            return {}
        results, complete = self._adoption_search(item)
        results = list(results)
        stored = item.get(ORIG_ID_FIELD) if item.get(ORIG_SOURCE_FIELD) in ADOPTED_SOURCES else None
        if stored and stored not in {rec.get("id") for rec in results}:
            source = self._credited_recording(stored)  # never drop a value only because a search missed it
            if source is not None:  # None: deleted at MusicBrainz - a definite answer
                results.append(source)
        related = adoption_related(item, results)
        pool = adoption_pool(item, related)
        if not pool:  # nothing earlier to adopt from: a definite answer
            if not complete:
                return keep_check  # more results at MusicBrainz: "nothing earlier at all" is not decided
            own_isrcs = sorted(isrc_codes(item.get("isrc")) | isrc_codes(own_rec.get("isrcs")))
            if earlier_isrcs({DATE_FIELD: item.get(DATE_FIELD), "isrc": own_isrcs}):
                return {}  # an ISRC assigned before the own date: an earlier release may be missing
            own_year = year_of(item.get(DATE_FIELD))
            if any((year_of(rec.get("first_release_date")) or own_year) < own_year for rec in related):
                return {}  # an earlier recording of the same song exists (other title notes or credits): not harmless
            return {CHECKED_FIELD: CHECKED_REASON}
        if len(related) > ACOUSTID_MAX_POOL:
            # too many to compare: only a definite "no earlier candidate shares an AcoustID" is an answer
            if len(pool) > ACOUSTID_MAX_POOL:
                raise AdoptionUnknown(f"{len(pool)} earlier recordings with the same title - not decided")
            acoustids = self._acoustid_tracks([item.get("mb_trackid"), *(rec["id"] for rec in pool)])
            if acoustids is None:
                raise AdoptionUnknown("AcoustID")
            if not any(audio_link(item, own_rec, rec, acoustids) for rec in pool):
                return {}
            raise AdoptionUnknown(f"{len(related)} recordings with the same title - not decided")
        acoustids = self._acoustid_tracks([item.get("mb_trackid"), *(rec["id"] for rec in related)])
        if acoustids is None:
            raise AdoptionUnknown("AcoustID")
        verdict, rid, info = adoption_choice(item, own_rec, pool, acoustids, self._official, related)
        if not complete and not (verdict == NO and info.startswith(DEFINITE)):
            # MusicBrainz has more results than were read: they can only add conflicts - a conflict (or "nothing
            # shares") is definite, an adoption or "nothing qualifies" is not
            raise AdoptionUnknown(f"search incomplete - {info if verdict != ADOPT else 'adoption'} not decided")
        if verdict == UNKNOWN:
            raise AdoptionUnknown(info)
        if verdict != ADOPT:
            return {}
        adopted = next((rec for rec in pool if rec["id"] == rid), {"id": rid})
        return {ORIG_DATE_FIELD: info, ORIG_ID_FIELD: rid,
                ORIG_SOURCE_FIELD: audio_link(item, own_rec, adopted, acoustids) or ACOUSTID_SOURCE}

    def _credited_recording(self, recording_id: str) -> dict | None:
        """A recording with its artist credits (to check a stored adoption source the search did not return). A
        recording merged into another one comes back with that one's id (MusicBrainz answers for the merge target);
        None when MusicBrainz answers 404 (deleted) - a definite answer. Any other failure raises LookupFailed."""
        if recording_id not in self._credited:
            try:
                # isrcs: a stored source adopted via ISRC must still be recognised as the same audio (v0.5.0)
                rec = self._mb_guarded().get_recording(recording_id, includes=["artist-credits", "isrcs"])
            except Exception as exc:  # noqa: BLE001
                if is_not_found(exc):
                    self._credited[recording_id] = None
                    return None
                self._log.warning("firstreleasedate: recording {0} not available: {1}", recording_id, exc)
                self._note(exc)
                raise LookupFailed(recording_id) from exc
            self._credited[recording_id] = {**rec, "id": rec.get("id") or recording_id}
        return self._credited[recording_id]

    def _official(self, recording_id: str, first_release_date) -> bool | None:
        """Does this recording's first release date come from an Official release? None = cannot be told."""
        return official_first_release(first_release_date, self._releases(recording_id))

    @staticmethod
    def _matched(task) -> list[tuple[object, object]]:
        """(item, the TrackInfo it was matched with – None if unknown) for an import task."""
        match = getattr(task, "match", None)
        if task.is_album:
            mapping = getattr(match, "mapping", None) or {}
            return [(item, mapping.get(item)) for item in task.items]
        return [(task.item, getattr(match, "info", None))]

    DECISIONS = "_firstreleasedate_decisions"  # attribute on the import task: [(item, decided values)]

    def imported(self, session, task) -> None:
        """The match is chosen and applied (before beets adds the items): decide this plugin's fields per item. A
        track whose decision failed because MusicBrainz (or AcoustID) was not reachable is marked pending
        (RETRY_FIELD); after the first such failure the album's other requests to MusicBrainz are not made (circuit
        breaker). With `retry_on_import` the failed tracks are asked once more at the end of the album, after
        `retry_pause` seconds - off by default: in an outage every album would wait, `--pending` asks later."""
        decisions = []
        self._breaker, self._down = True, None
        try:
            matched = [(item, track) for item, track in self._matched(task) if from_musicbrainz(item)]
            for item, track in matched:  # Discogs & co. are left out: nothing to ask MusicBrainz, nothing to take
                decisions.append(self._decide(session, item, track))
            failed = [n for n, decision in enumerate(decisions) if decision[4]]
            if failed and self.config["retry_on_import"].get(bool) and self._outage is None:
                self._log.warning("firstreleasedate: {0} of {1} tracks failed ({2}) - trying again in {3} s",
                                  len(failed), len(decisions), decisions[failed[0]][4],
                                  self.config["retry_pause"].get())
                self._retry_pause()
                self._reset_failures()
                for n in failed:
                    decisions[n] = self._decide(session, *matched[n])
                still = [decisions[n][4] for n in failed if decisions[n][4]]
                self._outage = still[0] if still else None
            else:
                still = [decisions[n][4] for n in failed]
                if not failed:
                    self._outage = None
            if still:
                self._log.warning("firstreleasedate: {0}", pending_summary(still))
        except Exception as exc:  # noqa: BLE001
            self._log.warning("firstreleasedate: original recordings skipped: {0}", exc)
        finally:
            self._breaker, self._down = False, None
        setattr(task, self.DECISIONS, [decision[:4] for decision in decisions])

    def _decide(self, session, item, track) -> tuple:
        """(item, decided values, its pending tag deletions, kept, pending reason) for one imported item - `kept`
        says why stored originals may stay ("lookup", "adoption" or None), the pending reason is set when the
        decision failed for a transient reason (MusicBrainz not reachable) and should be tried again."""
        values: dict = {}
        if track is not None:
            # beets only applies values that exist: a date the new match does not have (or the check
            # dropped) would otherwise stay from the file or an earlier import
            values.update({f: track.get(f) for f in (DATE_FIELD, SUSPECT_FIELD)})
            self._set(item, values)
        kept = reason = None
        skipped = False
        mark = len(self._transient)
        try:
            new = self.original_fields(self._with_stored_source(session, item))
            values.update({f: new.get(f) for f in (*ORIG_FIELDS, CHECKED_FIELD)})
        except AdoptionUnknown as exc:
            # MusicBrainz answered "no relationship, not unlinked"; whether an adopted value stays is decided
            # in the import stage, after beets' re-import bookkeeping (it copies the old value back)
            kept = "adoption"
            values[UNLINKED_FIELD] = None
            skipped = isinstance(exc, AdoptionSkipped)  # confirmed by the user: decided, nothing failed
            reason = None if skipped else self._pending_reason(mark)
        except LookupFailed:
            kept = "lookup"  # MusicBrainz not reachable: keep what is stored, next refresh tries again
            reason = self._pending_reason(mark)
        if not item.get(SUSPECT_FIELD):
            values[CHECKED_FIELD] = None  # a kept check mark only while the track is suspect (see reapply)
        if reason or not kept or skipped:
            values.update({RETRY_FIELD: 1 if reason else None, RETRY_REASON_FIELD: reason})
        # else: undecided for another reason (an unexpected answer, too many candidates): a pending mark stays
        # the guard also covers a kept original that the new own date no longer allows
        if drop_invalid_original({DATE_FIELD: item.get(DATE_FIELD), ORIG_DATE_FIELD: item.get(ORIG_DATE_FIELD),
                                  ORIG_SOURCE_FIELD: item.get(ORIG_SOURCE_FIELD), **values}):
            values.update(dict.fromkeys(ORIG_LINK_FIELDS))
        self._set(item, values)
        return item, values, pending_tags(item), kept, reason

    @staticmethod
    def _with_stored_source(session, item):
        """The item as `original_fields` should see it on a re-import: beets copies the old flexible fields back only
        after this event (when the items are added), so the adoption source stored for the same recording in the
        library row with this path is looked up here - otherwise a search that misses it would remove it. The same
        for the check mark of the same recording and the user's confirmation (beets copies it back as well)."""
        if not getattr(session, "lib", None) or not item.get("path"):
            return item
        try:
            from beets.dbcore.query import PathQuery

            rows = list(session.lib.items(query=PathQuery("path", item.path)))
        except Exception:  # noqa: BLE001 – only a help for the decision, never a reason to fail
            return item
        same = [row for row in rows if row.get("mb_trackid") == item.get("mb_trackid")]
        values = {}
        old = next((row for row in same if row.get(ORIG_SOURCE_FIELD) in ADOPTED_SOURCES and row.get(ORIG_ID_FIELD)),
                   None)
        if old is not None and item.get(ORIG_SOURCE_FIELD) not in ADOPTED_SOURCES:
            values.update({ORIG_ID_FIELD: old[ORIG_ID_FIELD], ORIG_SOURCE_FIELD: old[ORIG_SOURCE_FIELD]})
        checked = next((row[CHECKED_FIELD] for row in same if row.get(CHECKED_FIELD)), None)
        if checked and not item.get(CHECKED_FIELD):
            values[CHECKED_FIELD] = checked
        if not item.get(CONFIRMED_FIELD) and any(row.get(CONFIRMED_FIELD) for row in rows):
            values[CONFIRMED_FIELD] = 1
        return Overlay(item, values) if values else item

    def reapply(self, session, task) -> None:
        """Import stage (after beets applied the match and added the items, before files are moved and written):
        beets' re-import bookkeeping (`reimport_metadata`) has copied the replaced items' flexible fields back,
        including values this plugin removed - re-apply the decisions and store them."""
        try:
            replaced = getattr(task, "replaced_items", None) or {}
            for item, values, pending, kept in getattr(task, self.DECISIONS, None) or []:
                self._set(item, values)
                if kept and item.get(ORIG_DATE_FIELD) and not self._may_keep(item, kept, replaced.get(item) or []):
                    self._remove(item, ORIG_LINK_FIELDS)
                current = {f: item.get(f) for f in (DATE_FIELD, ORIG_DATE_FIELD, ORIG_SOURCE_FIELD)}
                if drop_invalid_original(current):
                    self._remove(item, ORIG_LINK_FIELDS)
                # a check mark copied back (kept): only while suspect, without an original, for the same recording;
                # a mark this run decided (CHECKED_FIELD in values) belongs to the new recording and stays
                if item.get(CHECKED_FIELD) and (not item.get(SUSPECT_FIELD) or item.get(ORIG_DATE_FIELD) or (
                        CHECKED_FIELD not in values and any(
                            (old.get("mb_trackid") or "") != (item.get("mb_trackid") or "")
                            for old in replaced.get(item) or []))):
                    self._remove(item, [CHECKED_FIELD])
                # the replaced item's pending deletions may have overwritten this run's ones: keep both
                set_pending_tags(item, pending | pending_tags(item))
                item.store()
            if getattr(task, "apply", False):
                self._left_musicbrainz(task)
        except Exception as exc:  # noqa: BLE001 – never break an import over an extra date
            self._log.warning("firstreleasedate: re-import check skipped: {0}", exc)

    @staticmethod
    def _may_keep(item, kept: str, before: list) -> bool:
        """May a stored original stay although this import could not decide (`kept`: "lookup" = MusicBrainz down,
        "adoption" = the AcoustID step could not decide)? An adopted value only for the same recording it was
        adopted for (a re-import onto another recording: removed, like mbsync) and only while the fresh data still marks
        the track suspect; after "adoption" MusicBrainz has answered "no relationship", so a relationship-based
        original (one with a source recording id) goes, a value of unknown origin (a tag read from the file, no id in
        the database) stays as with "lookup"."""
        if item.get(ORIG_SOURCE_FIELD) in ADOPTED_SOURCES:
            return bool(item.get(SUSPECT_FIELD)) and not any(
                (old.get("mb_trackid") or "") != (item.get("mb_trackid") or "") for old in before)
        return kept == "lookup" or not item.get(ORIG_ID_FIELD)

    def _left_musicbrainz(self, task) -> None:
        """An item re-matched from MusicBrainz to another data source (Discogs & co.): this plugin's MusicBrainz
        values no longer belong to it - remove them, and their tags on the next write."""
        replaced = getattr(task, "replaced_items", None) or {}
        for item in task.imported_items():
            if from_musicbrainz(item):
                continue
            before = replaced.get(item) or []
            if not any(from_musicbrainz(old) for old in before):
                continue  # always another source: leave its fields and tags alone (e.g. a Picard tag)
            had_tags = {f for f in TAG_FIELDS if item.get(f) or any(old.get(f) for old in before)}
            fields = [f for f in (*STORED_FIELDS, *COMPUTED_YEARS, *RETRY_FIELDS) if f in item.keys()]
            if not fields and not had_tags:
                continue
            self._remove(item, fields)
            set_pending_tags(item, pending_tags(item) | had_tags)
            item.store()

    def synced(self, match) -> None:
        """`album_matched` with items that are already in the library = beets' mbsync (import candidates are not in
        the library yet). Before beets applies the new data, drop the values it no longer has: beets only applies
        values that exist, so a removed date or a stale suspect mark would stay. No extra request."""
        try:
            if not from_musicbrainz(match.info):
                return
            for item, track in (getattr(match, "mapping", None) or {}).items():
                if not getattr(item, "id", None) or not from_musicbrainz(item):
                    continue
                self._remove(item, [f for f in (DATE_FIELD, SUSPECT_FIELD) if track.get(f) is None])
                if not track.get(SUSPECT_FIELD) or (track.get("track_id") or item.get("mb_trackid")) \
                        != item.get("mb_trackid"):
                    self._remove(item, [CHECKED_FIELD])  # it rests on the doubtful date of exactly this recording
                if item.get(ORIG_DATE_FIELD) and not original_allowed(track.get(DATE_FIELD), item.get(ORIG_DATE_FIELD),
                                                                      item.get(ORIG_SOURCE_FIELD)):
                    self._remove(item, ORIG_LINK_FIELDS)
                elif item.get(ORIG_SOURCE_FIELD) in ADOPTED_SOURCES and (
                        not track.get(SUSPECT_FIELD) or (track.get("track_id") or item.get("mb_trackid"))
                        != item.get("mb_trackid")):
                    # an adopted date rests on a doubtful date of exactly this recording: the new data no longer
                    # has either - drop it, `beet firstreleasedate` decides afresh (mbsync makes no requests)
                    self._remove(item, ORIG_LINK_FIELDS)
        except Exception as exc:  # noqa: BLE001
            self._log.warning("firstreleasedate: mbsync check skipped: {0}", exc)

    def commands(self):
        command = ui.Subcommand("firstreleasedate",
                                help="store the first release date of each recording (MusicBrainz) for existing "
                                     "albums (one lookup per album)")
        command.parser.add_option("-n", "--pretend", action="store_true", default=False,
                                  help="only show what would change")
        command.parser.add_option("--candidates", action="store_true", default=False,
                                  help="MusicBrainz work list (read-only): doubtful tracks with earlier recordings at "
                                       "MusicBrainz, deprecated links to merge, dates from bootlegs/promos")
        command.parser.add_option("--remove", action="store_true", default=False,
                                  help="undo: remove all fields of this plugin and its tags from the files "
                                       "(track query)")
        command.parser.add_option("--all", action="store_true", default=False,
                                  help="with --candidates: also list weak hints (B2)")
        command.parser.add_option("--status", action="store_true", default=False,
                                  help="with --candidates: check for EVERY track of the query whether its date only "
                                       "comes from a Bootleg/Promotion/Pseudo-Release (one request per track); "
                                       "otherwise only for tracks older than their album")
        command.parser.add_option("--pending", action="store_true", default=False,
                                  help=f"only tracks still pending because MusicBrainz was not reachable "
                                       f"(shorthand for the query {RETRY_FIELD}:1)")
        command.func = lambda lib, opts, args: self.run_command(lib, opts, args)
        return [command]

    def run_command(self, lib, opts, args):
        query = [*args, f"{RETRY_FIELD}:1"] if opts.pending else args
        if opts.candidates:
            return self.worklist(lib, query, show_all=opts.all, check_status=opts.status)
        if opts.remove:
            return self.remove(lib, query, pretend=opts.pretend)
        return self.fill(lib, query, pretend=opts.pretend)

    @staticmethod
    def _albums(lib, query) -> list[tuple[object, set | None]]:
        """[(album, ids of the tracks to refresh - None: all)] for a query: the albums it matches (all their tracks)
        and the albums of the tracks it matches (only those tracks) - an item field such as `title:...` or
        `recording_first_release_pending:1` matches no album."""
        albums = {album.id: (album, None) for album in lib.albums(query)}
        if query.strip() if isinstance(query, str) else list(query):  # without a query all albums are in already
            extra: dict[int, set] = {}
            for item in lib.items(query):
                if item.album_id and item.album_id not in albums:
                    extra.setdefault(item.album_id, set()).add(item.id)
            for album_id, ids in extra.items():
                album = lib.get_album(album_id)
                if album is not None:
                    albums[album_id] = (album, ids)
        return list(albums.values())

    def _info(self, kind: str, mbid: str, source: str):
        """(AlbumInfo/TrackInfo or None, transient reason or None, failed) - like beets' `metadata_plugins.album_for_id`
        / `track_for_id` (beets logs and swallows every error, "not found" included), but told apart: None + no
        reason + not failed is "not found" at MusicBrainz; failed without a reason is an error that asking again
        cannot fix (an unexpected answer, an error in another plugin's listener) - nothing is decided then."""
        from beets import config

        find = getattr(metadata_plugins, "get_metadata_source", None)
        plugin = find(source) if find else None
        if plugin is None:  # no source plugin loaded: beets' own function, a None is not known to be "not found"
            info = getattr(metadata_plugins, f"{kind}_for_id")(mbid, source)
            return info, None, info is None
        label = "release" if kind == "album" else "recording"
        try:
            if self._down:
                raise ServiceDown(self._down)
            info = getattr(plugin, f"{kind}_for_id")(mbid)
        except Exception as exc:  # noqa: BLE001 – one album must not end the refresh
            if config["raise_on_error"].get(bool):
                raise
            self._log.warning("firstreleasedate: {0} {1} not available: {2}", label, mbid, exc)
            return None, self._note(exc), True
        if info:
            from beets.plugins import send

            try:  # the plausibility check (checked) and other plugins' listeners, as beets wraps them
                send(f"{kind}info_received", info=info)
            except Exception as exc:  # noqa: BLE001
                if config["raise_on_error"].get(bool):
                    raise
                self._log.warning("firstreleasedate: {0} {1} skipped, a {2}info_received listener failed: {3}",
                                  label, mbid, kind, exc)
                return None, None, True
        return info, None, False

    def _may_retry(self) -> bool:
        """Pause and ask once more? Not when the retry of the previous album failed as well (outage)."""
        return self._outage is None

    def _mark_pending(self, item, reason: str | None, totals: dict, pretend: bool) -> None:
        """Store (reason) or clear (None) the pending mark of an item whose stored values stay as they are."""
        if reason:
            totals["pending"] += 1
            totals.setdefault("_reasons", []).append(reason)
        want = {RETRY_FIELD: 1 if reason else None, RETRY_REASON_FIELD: reason}
        if pretend or _comparable({f: item.get(f) for f in RETRY_FIELDS}) == _comparable(want):
            return
        self._set(item, want)
        item.store()

    def fill(self, lib, query, *, pretend: bool) -> dict:
        """Refresh albums and singletons. When MusicBrainz (or AcoustID) is not reachable for a track, the album's
        other requests to MusicBrainz are not made (circuit breaker), and the failed tracks are asked once more at
        the end of the album (or of the singletons) after `retry_pause` seconds - unless the previous album's retry
        failed too. A track that still fails keeps its stored values and is marked pending (`pending`)."""
        totals = {"albums": 0, "tracks": 0, "changed": 0, "no_date": 0, "suspect": 0, "checked": 0, "confirmed": 0,
                  "dated": 0, "open": 0, "original": 0,
                  "other_source": 0, "unmatched": 0, "pending": 0}
        self._breaker, self._down, self._outage = True, None, None
        try:
            for album, only in self._albums(lib, query):
                if not album.mb_albumid:
                    continue
                if not from_musicbrainz(album):
                    totals["other_source"] += 1
                    continue
                self._fill_album(album, only, totals, pretend)
            self._fill_singletons(lib, query, totals, pretend)
        finally:
            self._breaker, self._down = False, None
        reasons = totals.pop("_reasons", [])
        ui.print_("FIRSTRELEASEDATE-RESULT " + ", ".join(f"{k}={v}" for k, v in totals.items()))
        if reasons:
            ui.print_(pending_summary(reasons))
        return totals

    def _fill_album(self, album, only, totals: dict, pretend: bool) -> None:
        self._down = None  # every album asks afresh
        items = [item for item in album.items() if (only is None or item.id in only) and from_musicbrainz(item)]
        source = album.get("data_source") or "MusicBrainz"
        info, reason, failed = self._info("album", album.mb_albumid, source)
        if info is None and reason and self._may_retry():
            self._log.warning("firstreleasedate: release {0}: {1} - trying again in {2} s", album.mb_albumid, reason,
                              self.config["retry_pause"].get())
            self._retry_pause()
            self._reset_failures()
            info, reason, failed = self._info("album", album.mb_albumid, source)
            self._outage = reason
        if info is None:
            if reason:  # not reachable: pending
                self._outage = reason
                for item in items:
                    self._mark_pending(item, reason, totals, pretend)
            elif failed:  # an error asking again cannot fix: nothing decided, a pending mark stays
                self._log.warning("firstreleasedate: {0}: release {1} skipped", album, album.mb_albumid)
            else:  # not found (deleted at MusicBrainz): no use asking again
                self._log.warning("firstreleasedate: {0}: release {1} not found", album, album.mb_albumid)
                for item in items:
                    self._mark_pending(item, None, totals, pretend)
            return
        find_track = track_mapper(info)
        totals["albums"] += 1
        later = []
        for item in items:
            track = find_track(item)
            if track is None:
                # not on the release as MusicBrainz has it now (tracklist re-entered, merged release with new
                # track ids, no ids at all): unknown is not "no date" - leave the item exactly as it is
                totals["unmatched"] += 1
                self._log.info("firstreleasedate: {0}: not found in release {1}, skipped", item, album.mb_albumid)
                self._mark_pending(item, None, totals, pretend)
                continue
            new = {f: track.get(f) for f in (DATE_FIELD, SUSPECT_FIELD)}
            if self._apply(item, new, totals, pretend, final=False):
                later.append((item, new))
        self._retry(later, totals, pretend)

    def _fill_singletons(self, lib, query, totals: dict, pretend: bool) -> None:
        """Singletons (no album): one recording lookup each, no album context for plausibility checks; retried
        together like the tracks of one album."""
        self._down = None
        later = []
        for item in lib.items(list(query) + ["singleton:true"]):
            if item.album_id or not item.mb_trackid:  # "a , b" queries: the extra term only binds to the last part
                continue
            if not from_musicbrainz(item):
                totals["other_source"] += 1
                continue
            new = self._singleton_values(item, totals, pretend, final=False)
            if new is not None and self._apply(item, new, totals, pretend, final=False):
                later.append((item, new))
            elif new is None and self._down:  # its recording lookup failed for a transient reason
                later.append((item, None))
        self._retry(later, totals, pretend)

    def _singleton_values(self, item, totals: dict, pretend: bool, final: bool) -> dict | None:
        """{DATE_FIELD: ...} from the singleton's recording, or None (not found, failed - marked when `final` or
        when the answer is definite)."""
        info, reason, failed = self._info("track", item.mb_trackid, item.get("data_source") or "MusicBrainz")
        if info is not None:
            return {DATE_FIELD: info.get(DATE_FIELD)}
        if reason:
            if final:
                self._mark_pending(item, reason, totals, pretend)
        elif failed:
            self._log.warning("firstreleasedate: {0}: recording {1} skipped", item, item.mb_trackid)
        else:
            self._log.warning("firstreleasedate: {0}: recording {1} not found", item, item.mb_trackid)
            self._mark_pending(item, None, totals, pretend)
        return None

    def _retry(self, later: list, totals: dict, pretend: bool) -> None:
        """The tracks whose decision failed for a transient reason ([(item, fetched values, or None for a singleton
        whose recording could not be fetched)]): asked once more after `retry_pause` seconds - the circuit breaker
        stops at the first track that fails again - or, when the previous album's retry failed as well, decided at
        once without a request to MusicBrainz (marked pending)."""
        if not later:
            if not self._down:
                self._outage = None  # this album went through: MusicBrainz is back
            return
        retry = self._may_retry()
        if retry:
            self._log.warning("firstreleasedate: {0} tracks failed ({1}) - trying again in {2} s", len(later),
                              self._down or "AcoustID", self.config["retry_pause"].get())
            self._retry_pause()
            self._reset_failures()
        still = []
        for item, new in later:
            if new is None:
                new = self._singleton_values(item, totals, pretend, final=True)
                if new is None:
                    if self._down:
                        still.append(self._down)
                    continue
            reason = self._apply(item, new, totals, pretend)
            if reason:
                still.append(reason)
        if retry:
            self._outage = still[0] if still else None

    def _apply(self, item, new: dict, totals: dict, pretend: bool, final: bool = True) -> str | None:
        """Compare an item with freshly fetched MusicBrainz values; store and write only what changed. Returns the
        reason when the decision failed for a transient reason (else None): with `final` False nothing is changed or
        counted then - the caller asks again later -, with `final` the track keeps its stored values and is marked
        pending. A decision that failed for another reason leaves an existing pending mark alone."""
        # the item as it will be after this refresh (what the original and the AcoustID rules look at)
        probe = {"mb_trackid": item.mb_trackid, "comp": item.comp, "albumtypes": item.get("albumtypes"),
                 "title": item.title, "artist": item.artist, "mb_artistid": item.mb_artistid,
                 "mb_artistids": item.get("mb_artistids"), "length": item.length,
                 DATE_FIELD: new.get(DATE_FIELD), SUSPECT_FIELD: new.get(SUSPECT_FIELD),
                 ORIG_ID_FIELD: item.get(ORIG_ID_FIELD), ORIG_SOURCE_FIELD: item.get(ORIG_SOURCE_FIELD),
                 "isrc": item.get("isrc"), CHECKED_FIELD: item.get(CHECKED_FIELD),
                 CONFIRMED_FIELD: item.get(CONFIRMED_FIELD)}
        mark = len(self._transient)
        failed = False
        try:
            new = {**new, **self.original_fields(probe)}
        except AdoptionUnknown as exc:
            # MusicBrainz answered "no relationship": a value adopted via AcoustID is kept (while the track is still
            # suspect), and so is an original of unknown origin (no source recording id, e.g. read from the file);
            # a relationship-based original follows MusicBrainz' answer - the same rule as on import (_may_keep)
            failed = not isinstance(exc, AdoptionSkipped)  # confirmed by the user: decided, nothing failed
            if item.get(ORIG_SOURCE_FIELD) in ADOPTED_SOURCES:
                keep = bool(new.get(SUSPECT_FIELD))
            else:
                keep = not item.get(ORIG_ID_FIELD)
            new = {**new, **{f: item.get(f) if keep and f in ORIG_LINK_FIELDS else None for f in ORIG_FIELDS},
                   CHECKED_FIELD: item.get(CHECKED_FIELD)}
        except LookupFailed:
            # MusicBrainz not reachable: keep the stored original fields unchanged instead of removing them - an
            # adopted value only while the fresh data still marks the track suspect (it rests on that)
            failed = True
            new = {**new, **{field: item.get(field) for field in (*ORIG_FIELDS, CHECKED_FIELD) if item.get(field)}}
            if new.get(ORIG_SOURCE_FIELD) in ADOPTED_SOURCES and not new.get(SUSPECT_FIELD):
                new.update(dict.fromkeys(ORIG_LINK_FIELDS))
        reason = self._pending_reason(mark) if failed else None
        if reason and not final:
            return reason
        keep_mark = failed and not reason  # undecided, but not because of an outage: neither set nor clear
        totals["tracks"] += 1
        if failed:
            totals["lookup_failed"] = totals.get("lookup_failed", 0) + 1
        drop_invalid_original(new)
        if not new.get(SUSPECT_FIELD) or new.get(ORIG_DATE_FIELD):
            new[CHECKED_FIELD] = None  # only a suspect track without an original date is "checked"
        if not new.get(DATE_FIELD):
            totals["no_date"] += 1
        if new.get(SUSPECT_FIELD):
            totals["suspect"] += 1
            # resolved: confirmed by the user, an earlier original date found (adopted/linked/read), checked by the
            # research; the rest is open
            totals["confirmed" if item.get(CONFIRMED_FIELD) else "dated" if new.get(ORIG_DATE_FIELD)
                   else "checked" if new.get(CHECKED_FIELD) else "open"] += 1
        if new.get(ORIG_DATE_FIELD):
            totals["original"] += 1
        if new.get(ORIG_SOURCE_FIELD) in ADOPTED_SOURCES:
            totals["adopted"] = totals.get("adopted", 0) + 1
        old = {f: item.get(f) for f in STORED_FIELDS}
        stale = [f for f in COMPUTED_YEARS if f in item.keys()]  # stored by an early version
        if _comparable(old) == _comparable(new) and not stale:
            if pending_tags(item) and not pretend and ui.should_write():
                # an earlier removal whose write failed or was skipped (locked file, `import.write: no`): try again
                totals["tag_retry"] = totals.get("tag_retry", 0) + 1
                if self._write_own_tags(item):
                    item.store()
            if not keep_mark:
                self._mark_pending(item, reason, totals, pretend)  # the pending mark alone is no change
            return reason
        totals["changed"] += 1
        ui.print_(f"{item.artist} - {item.title}: {old.get(DATE_FIELD) or '-'} -> {new.get(DATE_FIELD) or '-'}"
                  + (f" (original {new[ORIG_DATE_FIELD]}"
                     + {ACOUSTID_SOURCE: " adopted via AcoustID", ISRC_SOURCE: " adopted via ISRC"}
                     .get(new.get(ORIG_SOURCE_FIELD), "") + ")"
                     if new.get(ORIG_DATE_FIELD) else "")
                  + (" (remix/edit without link)" if new.get(UNLINKED_FIELD) else "")
                  + (" (suspect" + (", confirmed" if item.get(CONFIRMED_FIELD) else f", checked: {new[CHECKED_FIELD]}"
                                    if new.get(CHECKED_FIELD) else "") + ")" if new.get(SUSPECT_FIELD) else "")
                  + (f" (pending: {reason})" if reason else ""))
        if pretend:
            if not keep_mark:
                self._mark_pending(item, reason, totals, pretend)  # counted only
            return reason
        for field in STORED_FIELDS:
            if new.get(field):
                item[field] = new[field]
        self._remove(item, [f for f in STORED_FIELDS if not new.get(f)])
        for field in stale:
            del item[field]
        if ui.should_write():
            self._write_own_tags(item)  # a successful write also clears the pending tag deletions
        if not keep_mark:
            self._mark_pending(item, reason, totals, pretend)
        item.store()
        return reason

    def _write_own_tags(self, item) -> bool:
        """Write ONLY this plugin's tags into the item's file and leave every other tag exactly as it is.

        `item.try_write()` would rewrite all tags from the beets database. Wherever database and file have drifted
        apart (lyrics kept only in the file, multi-value composers, genre separators …) that silently changes tags
        this plugin has nothing to do with – found in a twin test on real files (2026-11-29). Import, mbsync,
        `beet write` and `beet modify` still write everything, as beets always does; this only concerns the plugin's
        own commands. A tag is only deleted when this plugin removed the field itself (pending deletion)."""
        from beets.util import syspath
        from mediafile import MediaFile, UnreadableFileError

        try:
            media = MediaFile(syspath(item.path))
            pending = pending_tags(item)
            changed = False
            for field in TAG_FIELDS:
                value = item.get(field) or None
                if field == ORIG_DATE_FIELD and value and not original_allowed(item.get(DATE_FIELD), value,
                                                                               item.get(ORIG_SOURCE_FIELD)):
                    value = None  # never write an original that is not strictly earlier than the own date
                current = getattr(media, field, None) or None
                if value:
                    if current != value:
                        setattr(media, field, value)
                        changed = True
                elif current and field in pending:
                    delattr(media, field)
                    changed = True
            if changed:
                media.save()
                item.mtime = item.current_mtime()  # beets' own bookkeeping, so `beet update` sees no stray change
        except (UnreadableFileError, OSError) as exc:
            self._log.warning("firstreleasedate: could not write tags of {0}: {1}", item.path, exc)
            return False
        if PENDING_FIELD in item.keys():
            del item[PENDING_FIELD]
        return True

    @staticmethod
    def _search_key(item) -> tuple[str, str]:
        return (item.get("mb_artistid") or "").split(";")[0].strip(), base_title(item.get("title") or "")

    def _search(self, item, strict: bool = False):
        """Work list: recordings of the track's (first) artist or with its base title (beets' search, terms joined
        with OR, 100 results ranked by score), cached for the run. A failed search gives None, or raises
        LookupFailed with strict=True."""
        key = self._search_key(item)
        if key not in self._searches:
            try:  # beets' client already retries and keeps the rate limit: no extra waiting here
                self._searches[key] = self._mb().search("recording", {"arid": key[0], "recording": key[1]},
                                                        limit=100)
            except Exception as exc:  # noqa: BLE001 – one failed search must not end the list
                self._log.warning("firstreleasedate: search for {0} failed: {1}",
                                  f"{item.get('artist') or ''} - {item.get('title') or ''}", exc)
                self._searches[key] = None  # not asked again in this run (an overloaded server must not stall)
                self._search_failures["search", key] = self._note(exc)
            else:
                self._search_failures.pop(("search", key), None)
        elif self._searches[key] is None:
            self._renote(("search", key))
        if self._searches[key] is None and strict:
            raise LookupFailed(key[1])
        return self._searches[key]

    def _adoption_search(self, item) -> tuple[list[dict], bool]:
        """Adoption: (recordings of the track's first artist whose title contains its base title as a phrase,
        complete?) - `adoption_query`, 100 per request, at most ADOPTION_SEARCH_PAGES requests, complete only when
        MusicBrainz reports a valid count and exactly that many results were read. Only the first artist id is searched: recordings credited to
        the other artists reach the conflict check only through this search, which can only add blocks. Cached for
        the run; a failed first request raises LookupFailed (and is not repeated in this run), a failed later one
        leaves the results incomplete."""
        key = self._search_key(item)
        if key in self._adoption_searches:
            # a failed request counts again for every track asking (the answer is unknown or incomplete)
            self._renote(("adoption", key))
            if self._adoption_searches[key] is None:
                raise LookupFailed(key[1])
            return self._adoption_searches[key]
        results: list[dict] = []
        complete = False
        try:  # beets' client already retries and keeps the rate limit
            for _ in range(ADOPTION_SEARCH_PAGES):
                page = self._mb_guarded()._get_resource("recording", query=adoption_query(*key), limit=100,
                                                offset=len(results))
                batch = page.get("recordings") or []
                results += batch
                count = page.get("count")
                if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                    break  # no usable count: never complete
                if len(results) >= count or not batch:  # no extra request when the count is a multiple of 100
                    complete = len(results) == count  # more than counted (data changed meanwhile): incomplete
                    break
        except Exception as exc:  # noqa: BLE001
            self._log.warning("firstreleasedate: search for {0} failed: {1}",
                              f"{item.get('artist') or ''} - {item.get('title') or ''}", exc)
            self._search_failures["adoption", key] = self._note(exc)
            if not results:
                self._adoption_searches[key] = None
                raise LookupFailed(key[1]) from exc
            complete = False
        self._adoption_searches[key] = (results, complete)
        return results, complete

    def _isrc_hits(self, recording_id: str) -> tuple[dict, list[dict]]:
        """(recording with ISRCs, other recordings sharing one of its ISRCs). Raises LookupFailed when a request
        failed - half the evidence must not look like "no evidence"."""
        try:
            rec = self._mb().get_recording(recording_id, includes=["isrcs"])
        except Exception as exc:  # noqa: BLE001
            self._log.warning("firstreleasedate: ISRCs of {0} not available: {1}", recording_id, exc)
            raise LookupFailed(recording_id) from exc
        hits = []
        for isrc in (rec.get("isrcs") or [])[:3]:
            try:
                data = self._mb()._get_resource(f"isrc/{isrc}")
            except Exception as exc:  # noqa: BLE001
                self._log.warning("firstreleasedate: ISRC {0} not available: {1}", isrc, exc)
                raise LookupFailed(isrc) from exc
            hits += [r for r in data.get("recordings") or [] if r.get("id") != recording_id]
        return rec, hits

    def _work_recordings(self, work_id: str) -> tuple[list[dict], int]:
        """(recordings of a work with artist credits and work links, total count at MusicBrainz) - browsed 100 at a
        time, at most `max_work_recordings` (0 = all): standards and classical works have thousands. Raises
        LookupFailed when a request failed; only complete answers are cached."""
        if work_id in self._works:
            return self._works[work_id]
        cap = int(self.config["max_work_recordings"].get() or 0)
        recordings: list[dict] = []
        total = 0
        try:
            while True:
                page = self._mb()._get_resource("recording", work=work_id, includes=["artist-credits", "work-rels"],
                                                limit=100, offset=len(recordings))
                total = int(page.get("recording_count") or 0)
                batch = page.get("recordings") or []
                recordings += batch
                if not batch or len(recordings) >= total or (cap and len(recordings) >= cap):
                    break
        except Exception as exc:  # noqa: BLE001
            self._log.warning("firstreleasedate: work {0} not available: {1}", work_id, exc)
            raise LookupFailed(work_id) from exc
        if cap:
            recordings = recordings[:cap]
        self._works[work_id] = (recordings, total)
        return recordings, total

    def _releases(self, recording_id: str, pages: int = 3) -> list[dict] | None:
        """All releases of a recording with status and dates (browse, 100 per request); None if the recording has
        more releases than `pages` requests read - a hint must never rest on half the data. Raises LookupFailed
        when a request failed; only complete answers (and "too many") are cached for the run."""
        cache = self._release_lists
        if (recording_id, pages) in cache:
            return cache[recording_id, pages]
        releases: list[dict] = []
        result = None
        try:
            for _ in range(pages):
                page = self._mb_guarded()._get_resource("release", recording=recording_id, limit=100,
                                                        offset=len(releases))
                batch = page.get("releases") or []
                releases += batch
                if not batch or len(releases) >= int(page.get("release_count") or 0):
                    result = releases
                    break
        except Exception as exc:  # noqa: BLE001
            self._log.warning("firstreleasedate: releases of {0} not available: {1}", recording_id, exc)
            self._note(exc)
            raise LookupFailed(recording_id) from exc
        cache[recording_id, pages] = result
        return result

    def _not_for_b1(self, item, rec: dict, found: list, extra: list = ()) -> tuple[set[str], set[str]]:
        """Status check of the candidates that could make a B1 (`close_candidates`: earlier year, length ±2 s, the
        same kind) and of `extra` ones: (ids whose date only comes from a Bootleg/Promotion/Pseudo-Release, ids not
        checked because of the cap). Both never make a B1. Raises LookupFailed when a request failed."""
        check = list(close_candidates(item, rec, found))
        check += [c for c in extra if c.id not in {x.id for x in check}]
        doubtful, unchecked = set(), set()
        for number, candidate in enumerate(check):
            if number >= MAX_STATUS_CHECKS:
                unchecked.add(candidate.id)
                continue
            releases = self._releases(candidate.id)
            if releases is not None and status_hint(candidate.date, releases) is not None:
                doubtful.add(candidate.id)
        return doubtful, unchecked

    def worklist(self, lib, query, *, show_all: bool = False, check_status: bool = False) -> dict:
        """MusicBrainz work list, read-only - it never changes a field or a file:

        * every track: an ISRC assigned in an earlier year than the stored first release (class I, no request).
        * compilation tracks only known from this compilation + unlinked remixes, sorted by evidence. Without
          evidence of an earlier version a track is counted, not listed: most of them really came out first on that
          compilation (new songs, soundtracks, covers, exclusive remixes). With `acoustid` not off, earlier
          recordings of the same artist and title are compared by AcoustID (class F).
        * dates adopted via AcoustID (`acoustid: adopt`, class FA) - to be merged or linked at MusicBrainz.
        * recordings linked to an earlier copy with a deprecated relationship (merge at MusicBrainz) - checked for
          tracks with a stored source and for the tracks whose version links are followed (`follow_versions`).
        * dates that only come from a Bootleg / Promotion / Pseudo-Release (tracks older than their album; with
          `check_status` every track of the query).

        `failed` counts tracks whose check could not be completed (a MusicBrainz request failed - run it again);
        `too_many_releases` counts tracks with more releases than the status check reads (not checked)."""
        totals = {k: 0 for k in EVIDENCE_LABELS}
        totals["failed"] = 0
        totals["too_many_releases"] = 0
        items = sorted((i for i in lib.items(query) if i.mb_trackid and from_musicbrainz(i)),
                       key=lambda i: (i.albumartist, i.album, i.disc, i.track))
        for item in items:
            self._isrc_year(item, totals)
            if item.get(ORIG_DATE_FIELD) and item.get(ORIG_SOURCE_FIELD) in ADOPTED_SOURCES:
                self._adopted(item, totals)
            elif (item.get(SUSPECT_FIELD) or item.get(UNLINKED_FIELD)) and not item.get(ORIG_DATE_FIELD):
                self._evidence(item, totals, show_all)
            if item.get(ORIG_ID_FIELD) or self.wants_versions(item):
                self._duplicate_links(item, totals)
            if item.get(DATE_FIELD) and (check_status or needs_status_check(item)):
                self._status(item, totals)
        ui.print_("CANDIDATES-RESULT " + ", ".join(f"{k}={v}" for k, v in totals.items()))
        return totals

    @staticmethod
    def _header(klass: str, item, kind: str = "", action: str = "") -> None:
        mark = ""
        if item.get(SUSPECT_FIELD) and item.get(CONFIRMED_FIELD):
            mark = "  (confirmed)"
        elif item.get(SUSPECT_FIELD) and item.get(CHECKED_FIELD):
            mark = f"  (checked: {item.get(CHECKED_FIELD)})"
        ui.print_(f"[{klass}] {item.artist} - {item.title}  [{item.album}]  here: {item.get(DATE_FIELD) or '-'}{mark}  "
                  f"https://musicbrainz.org/recording/{item.mb_trackid}")
        ui.print_(f"    evidence: {EVIDENCE_LABELS[klass]}")
        if kind:
            ui.print_(f"    case: {kind}")
        if action:
            ui.print_(f"    action: {action}")

    def _isrc_year(self, item, totals: dict) -> None:
        """Class I: an ISRC assigned before the stored first release year. Read from the library, no request."""
        earlier = earlier_isrcs(item)
        if not earlier:
            return
        totals["I"] += 1
        self._header("I", item,
                     "the ISRC year is the year the code was assigned, not a release date: a recording made in "
                     "1974 but first released in 1992 is rightly 1992 - this is evidence to check, never applied",
                     "open the ISRC page: if it lists another recording of this track with an earlier release, "
                     "check a merge (only if identical); otherwise check whether an earlier release is missing")
        for year, code in earlier[:3]:
            ui.print_(f"    ISRC {code}: assigned {year}, stored first release {item.get(DATE_FIELD)}  "
                      f"https://musicbrainz.org/isrc/{code}")

    def _evidence(self, item, totals: dict, show_all: bool) -> None:
        if not item.mb_artistid:
            return
        unlinked = bool(item.get(UNLINKED_FIELD))
        results = self._search(item)
        if results is None:
            totals["failed"] += 1
            return
        found = candidates(item, results, tolerance=VERSION_LENGTH_TOLERANCE if unlinked else LENGTH_TOLERANCE)
        work_hits, work_note = [], ""
        work_id = (item.get("mb_workid") or "").strip()
        try:
            rec, isrc_hits = ({}, []) if unlinked else self._isrc_hits(item.mb_trackid)
            if work_id and not unlinked:
                recordings, total = self._work_recordings(work_id)
                work_hits = work_candidates(item, recordings, work_id)
                if total > len(recordings):
                    work_note = f"work has {total} recordings, only {len(recordings)} checked (max_work_recordings)"
            own = self._lookup(item.mb_trackid, strict=True) if unlinked else rec
            # AcoustID is optional evidence: not reachable means no F, never a failed check
            acoustid_hits = self._acoustid_evidence(item, results)
            doubtful, unchecked = self._not_for_b1(item, rec, found, [c for c, _ in acoustid_hits])
        except LookupFailed:
            totals["failed"] += 1  # incomplete evidence: no class, the next run tries again
            return
        klass = evidence_class(item, rec, isrc_hits, found, unlinked, work_hits, acoustid_hits,
                               not_for_b1=doubtful | unchecked)
        totals[klass] += 1
        if klass not in LISTED and not (show_all and klass == "B2"):
            return
        if klass == "F":
            self._header(klass, item, *acoustid_case(acoustid_hits))
        else:
            self._header(klass, item, *case_of(unlinked, version_notes(own, item)))
        for hit in isrc_hits[:3]:
            ui.print_(f"    same ISRC: {hit.get('first_release_date') or '?'}  "
                      f"https://musicbrainz.org/recording/{hit['id']}")
        for candidate, shared in acoustid_hits[:3]:
            ui.print_(f"    same AcoustID: {self._describe(candidate, doubtful)}  "
                      f"https://acoustid.org/track/{shared[0]}")
        for candidate in found[:3]:
            ui.print_(f"    candidate: {self._describe(candidate, doubtful)}")
        for candidate in work_hits[:3]:
            ui.print_(f"    same work: {self._describe(candidate, doubtful)}")
        if work_hits or work_note:
            ui.print_(f"    work: https://musicbrainz.org/work/{work_id}" + (f"  ({work_note})" if work_note else ""))

    def _adopted(self, item, totals: dict) -> None:
        """Class FA: a date adopted via AcoustID (`acoustid: adopt`). Read from the library, no request. Listed until
        MusicBrainz has it right - after a merge or an "edit of" link the next refresh replaces it."""
        totals["FA"] += 1
        self._header("FA", item,
                     "compilation recording not merged with (or linked to) the earlier recording at MusicBrainz",
                     "compare the two recordings: merge if identical (same length), else add \"edit of\" from this "
                     "recording to the earlier one; the next `beet firstreleasedate` then takes MusicBrainz' own "
                     "data and drops the adopted value")
        ui.print_(f"    adopted: {item.get(ORIG_DATE_FIELD)}  "
                  f"https://musicbrainz.org/recording/{item.get(ORIG_ID_FIELD)}")

    @staticmethod
    def _describe(candidate, doubtful: set | frozenset = frozenset()) -> str:
        """One candidate for the work list: date, link, length difference, label, status note."""
        rec_id, date, diff, label = candidate[:4]
        return (f"{date}  https://musicbrainz.org/recording/{rec_id}"
                + (f"  (length ±{diff} s)" if diff is not None else "  (length unknown)")
                + (f"  [{label}]" if label else "")
                + ("  (date only from a Bootleg/Promotion/Pseudo-Release)" if rec_id in doubtful else ""))

    def _duplicate_links(self, item, totals: dict) -> None:
        try:
            targets = duplicates_of(self._lookup(item.mb_trackid, strict=True))
        except LookupFailed:
            totals["failed"] += 1
            return
        if not targets:
            return
        totals["M"] += 1
        self._header("M", item, "two entries of the same recording, only linked instead of merged",
                     "check a merge (into the older recording), only if identical - the relationship is deprecated "
                     "at MusicBrainz; after the merge the normal first release date is right")
        for target in targets[:3]:
            ui.print_(f"    earlier copy: https://musicbrainz.org/recording/{target}")

    def _status(self, item, totals: dict) -> None:
        try:
            releases = self._releases(item.mb_trackid)
        except LookupFailed:
            totals["failed"] += 1
            return
        if releases is None:
            totals["too_many_releases"] += 1
            ui.print_(f"[S?] {item.artist} - {item.title}  [{item.album}]  more than 300 releases at MusicBrainz, "
                      f"status not checked  https://musicbrainz.org/recording/{item.mb_trackid}")
            return
        hint = status_hint(item.get(DATE_FIELD), releases)
        if hint is None:
            return
        earliest, other = hint
        totals["S"] += 1
        self._header("S", item, "the earliest release is not a regular release",
                     "check date and status of this release at MusicBrainz (misdated bootleg?). A promo before the "
                     "street date is regular at MusicBrainz and may count.")
        for release in earliest[:3]:
            ui.print_(f"    earliest release: {release.get('status')} {format_date(release_date(release))}  "
                      f"https://musicbrainz.org/release/{release.get('id')}  {release.get('title') or ''}")
        ui.print_(f"    without Bootleg/Promotion/Pseudo-Release: {other or 'no other release with a date'}")

    def remove(self, lib, query, *, pretend: bool) -> dict:
        """Undo: drop this plugin's fields and delete its tags from the files – nothing else is touched."""
        from beets.util import syspath
        from mediafile import MediaFile, UnreadableFileError

        fields = (*STORED_FIELDS, *COMPUTED_YEARS, PENDING_FIELD, *RETRY_FIELDS)
        totals = {"tracks": 0, "fields_removed": 0, "tags_removed": 0, "errors": 0}
        for item in lib.items(query):
            totals["tracks"] += 1
            stored = [f for f in fields if f in item.keys()]
            try:
                media = MediaFile(syspath(item.path))
                tagged = [f for f in TAG_FIELDS if getattr(media, f, None)]
            except (UnreadableFileError, OSError) as exc:
                # the database is cleaned anyway; the tags it had stay pending and are deleted on the next write
                self._log.warning("firstreleasedate: {0} not readable: {1}", item.path, exc)
                totals["errors"] += 1
                if stored:
                    totals["fields_removed"] += 1
                    ui.print_(f"{item.artist} - {item.title}: fields {', '.join(stored)}; tags pending (file not "
                              f"readable)")
                    if not pretend:
                        tags = {f for f in TAG_FIELDS if f in stored} | pending_tags(item)
                        for field in stored:
                            del item[field]
                        set_pending_tags(item, tags)
                        item.store()
                continue
            if not stored and not tagged:
                continue
            totals["fields_removed"] += bool(stored)
            totals["tags_removed"] += bool(tagged)
            ui.print_(f"{item.artist} - {item.title}: fields {', '.join(stored) or '-'}; tags {', '.join(tagged) or '-'}")
            if pretend:
                continue
            if tagged:
                for field in tagged:
                    delattr(media, field)
                media.save()
                item.mtime = item.current_mtime()  # beets' own bookkeeping, so `beet update` sees no stray change
            for field in stored:
                del item[field]
            item.store()
        ui.print_("REMOVE-RESULT " + ", ".join(f"{k}={v}" for k, v in totals.items())
                  + (" (preview only)" if pretend else ""))
        return totals
