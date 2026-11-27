"""beets plugin: first release date of each RECORDING (MusicBrainz `first-release-date`) per track.

Problem: beets only knows two dates – the date of the release you own (`year/month/day`, e.g. 2000 for a reissue)
and the first release date of the RELEASE GROUP (`original_year/...`, e.g. 1973). On a compilation ("Hits 2000")
both are the compilation's dates, so a 1973 song shows up as 2000 and lands in "songs from the 2000s".

MusicBrainz already delivers the first release date of every recording in the same release lookup beets makes
during import and `mbsync` (no extra request). beets 2.14 reads it (`first_release_date` in the recording data) but
never uses it (beets issue #1498, open since 2015). This plugin takes it over – nothing else:

    item fields (flexible):  recording_first_release_date   "1984-11-13" / "1985-07" / "1985"
                             recording_first_release_year    1984 (computed from the date, queryable)
    file tag:                RECORDING_FIRSTRELEASEDATE (Vorbis/FLAC, APE), TXXX:RECORDING_FIRSTRELEASEDATE (ID3),
                             ----:com.apple.iTunes:RECORDING_FIRSTRELEASEDATE (MP4) – name after MusicBrainz Picard's
                             variable %_recording_firstreleasedate%

Remixes, edits and remasters are separate recordings at MusicBrainz with their own (later) first release date –
a best-of with 2007 remixes would show 2007 for a 1980 song. MusicBrainz links them to the recording they were made
from ("remix of", "edit of", "remaster of"). The plugin follows these links (compilations by default) and stores the
earlier date separately, so the MusicBrainz value of the recording itself stays untouched:

    original_recording_first_release_date / _year   "1980-03-28" – first release of the recording it derives from
    mb_original_recordingid                          MBID of that recording
    file tag ORIGINAL_RECORDING_FIRSTRELEASEDATE      (only written when such a link exists)
    recording_version_unlinked = 1                   the recording calls itself a remix/edit/remaster (MusicBrainz
                                                     disambiguation) but has no such link yet → MusicBrainz work list

`year`, `original_year` and the standard date tags (DATE/YEAR/ORIGINALDATE) stay exactly as beets writes them.
Players that should show the song year read ORIGINAL_RECORDING_FIRSTRELEASEDATE, else RECORDING_FIRSTRELEASEDATE
(Navidrome: Tags.RecordingDate.Aliases in this order – the first alias found wins).

Config (defaults):
    firstreleasedate:
        follow_versions: compilations   # compilations | all | no – one extra MusicBrainz request per track

Plausibility (never "corrects" anything, only drops impossible values and marks doubtful ones):
    * no date at MusicBrainz           → fields stay empty (player falls back to the album's original date)
    * later than the release you own   → dropped (impossible)
    * normal album (no compilation) and later than the album's first release → dropped: usually the same song as a
      separately listed recording (e.g. a 1993 CD track "first released" 1983); the player falls back to the album's
      original date. Side effect accepted: a bonus track first released on a deluxe edition shows the album year.
    * compilation and date == the compilation's own first release date → kept, but `recording_first_release_suspect`
      = 1 (often a recording that is not merged at MusicBrainz yet – a candidate for a MusicBrainz edit)

Commands
    beet firstreleasedate [-n] [QUERY]   fill existing albums: one MusicBrainz lookup per album (beets' rate limit),
                                         tracks matched by release track id; -n only shows what would change
    beet firstreleasedate --entfernen [-n] [QUERY]
                                         undo: remove all fields of this plugin from the database AND its tags from
                                         the files (beets' own `modify field!` leaves plugin tags in the files)
    beet firstreleasedate --kandidaten [QUERY]
                                         work list for MusicBrainz: for every doubtful track search MusicBrainz for
                                         the same song by the same artist with an EARLIER first release (same title,
                                         length within a few seconds) and print both links as evidence for a merge.
                                         Read-only – never edits MusicBrainz.
How it gets the data: event `mb_track_extract` (raw recording data, import + mbsync), checks in `albuminfo_received`,
version links on `import_task_apply` (after the match is chosen – never for every search candidate).
"""

from __future__ import annotations

import re
import time
from typing import ClassVar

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
ORIG_FIELDS = (ORIG_DATE_FIELD, ORIG_ID_FIELD, UNLINKED_FIELD)
STORED_FIELDS = (DATE_FIELD, SUSPECT_FIELD, *ORIG_FIELDS)
# the *_year fields are computed from the dates (never stored, so they can never disagree with the date or the file
# tag, e.g. after `beet update` of a file whose tag another program removed); stored copies came from early versions
COMPUTED_YEARS = {YEAR_FIELD: DATE_FIELD, ORIG_YEAR_FIELD: ORIG_DATE_FIELD}
VERSION_LINKS = {"remix", "edit", "remaster"}  # same performance, made later – "forward" = this one is derived
MAX_HOPS = 3
# disambiguation of a version of the same performance ("2007 remix", "radio edit", "2011 remaster", "single mix");
# deliberately not "live", "re-recorded", "version" alone (often a different performance)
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


def check_album(info) -> None:
    """Drop impossible dates, mark doubtful ones – on the AlbumInfo before it is applied to items."""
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
        if compilation and original[0] and date == original:
            track[SUSPECT_FIELD] = 1
        else:
            track.pop(SUSPECT_FIELD, None)


def _comparable(values: dict) -> dict:
    """Flex-Felder kommen aus der DB als Text zurück – für den Vergleich alles als Text, leere weglassen."""
    return {k: str(v) for k, v in values.items() if v not in (None, "", 0)}


def year_of(value) -> int:
    """Year of a date text; 0 when unknown – like beets' own `year` (and safe in numeric range queries)."""
    date = parse_date(value)
    return date[0] if date else 0


class YearType(types.Integer):
    """beets integer (0 = unknown, numeric queries) that formats an unknown year as empty text, not '0'."""

    def format(self, value) -> str:
        return str(value) if value else ""


def format_date(date: tuple[int, int, int]) -> str:
    year, month, day = date
    return f"{year:04d}" + (f"-{month:02d}" if month else "") + (f"-{day:02d}" if month and day else "")


def derived_from(recording: dict) -> list[str]:
    """Recording ids this recording was made from (remix/edit/remaster of), from beets' normalised lookup data."""
    return [rel["recording"]["id"] for rel in recording.get("recording_relations") or []
            if rel.get("type") in VERSION_LINKS and rel.get("direction") == "forward" and rel.get("recording")]


def find_original(lookup, recording_id: str, own) -> tuple[str, str] | None:
    """Follow version links (up to MAX_HOPS) → (recording id, date) of the earliest source recording that came out
    strictly earlier than `own` (the recording's own first release date); None if there is none."""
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
    if best is None or (own and earlier_or_same(own, best[1])):
        return None
    return best[0], format_date(best[1])


def is_compilation(item) -> bool:
    kinds = item.get("albumtypes") or []
    if isinstance(kinds, str):
        kinds = [k.strip() for k in kinds.split(";")]
    return bool(item.get("comp")) or "compilation" in [str(k).lower() for k in kinds]


BRACKETS_RE = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")
NON_WORD_RE = re.compile(r"[^\w]+")
LENGTH_TOLERANCE = 5  # seconds – remasters/edits of the same recording differ by a second or two
VERSION_LENGTH_TOLERANCE = 15  # a remix may be a little longer or shorter than its source
# a different performance or product – never a merge target (MusicBrainz Style/Recording: "different performances …
# always separate recordings"); only offered when the track itself is one of these
OTHER_PERFORMANCE_RE = re.compile(
    r"\b(live|karaoke|instrumental|a ?cappella|demo|re-?recorded|re-?recording|cover|acoustic|unplugged)\b",
    re.IGNORECASE)


EVIDENCE_LABELS = {
    "A": "gleiche ISRC wie eine Aufnahme aus einem früheren Jahr – fast sicher dieselbe Aufnahme, doppelt angelegt",
    "B1": "gleicher Künstler und Titel, Länge ±2 s, früheres Jahr – möglicherweise dieselbe Aufnahme, prüfen",
    "B2": "gleicher Künstler und Titel, früheres Jahr, Länge ±3–5 s oder unbekannt – schwacher Hinweis",
    "V": "Remix/Edit/Remaster ohne Verknüpfung zur Quelle",
    "C": "eigene Fassung (Live, Remix, Cover, Version …) – Datum ist richtig",
    "E": "frühere Fassung nur im selben Jahr (z. B. Vorab-Single) – fürs Song-Jahr egal",
    "D": "nichts Früheres bei MusicBrainz – meist wirklich zuerst auf diesem Album erschienen",
}
LISTED = {"A", "B1", "V"}
OWN_VERSION_RE = re.compile(r"\b(live|remix|remixed|mix|version|edit|cover|re-?recorded|re-?recording|acoustic|demo|"
                            r"dub|instrumental|unplugged|extended|rework|reprise|medley)\b", re.IGNORECASE)


def evidence_class(item, rec: dict, isrc_hits: list[dict], found: list, unlinked: bool) -> str:
    """How strong is the evidence that an earlier version of this recording exists at MusicBrainz?"""
    own = year_of(item.get(DATE_FIELD))
    if unlinked:
        return "V"
    if own and any(0 < year_of(h.get("first_release_date")) < own for h in isrc_hits):
        return "A"
    if OWN_VERSION_RE.search(f"{item.title} {rec.get('disambiguation') or ''}"):
        return "C"
    earlier = [c for c in found if own and 0 < year_of(c[1]) < own]
    if any(c[2] is not None and c[2] <= 2 for c in earlier):
        return "B1"
    if earlier:
        return "B2"
    if found or isrc_hits:
        return "E"
    return "D"


def case_of(unlinked: bool, disambiguation: str) -> tuple[str, str]:
    """(what the track probably is, what the MusicBrainz rules say to do) – Style/Recording, recording relationships."""
    text = (disambiguation or "").lower()
    if unlinked and "remaster" in text:
        return ("Remaster – bei MusicBrainz dieselbe Aufnahme wie das Original",
                "Zusammenführen prüfen (in die ältere Aufnahme), nur wenn identisch; „remaster of“ ist veraltet")
    if unlinked and re.search(r"\bedit\b", text):
        return ("Edit (gekürzte Fassung) – eigene Aufnahme",
                "Verknüpfung „edit of“ von dieser Aufnahme zur Quelle eintragen")
    if unlinked:
        return ("Remix/Mix – eigene Aufnahme",
                "Verknüpfung „remix of“ von dieser Aufnahme zur Quelle eintragen")
    return ("Sampler-Aufnahme, bei MusicBrainz nur hier bekannt – vermutlich Dublette des Originals",
            "Zusammenführen prüfen, NUR wenn identisch (AcoustID, Länge ±5 s, keine Neueinspielung/kein anderer Mix)")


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


def candidates(item, results, tolerance: int = LENGTH_TOLERANCE) -> list[tuple[str, str, int | None, str]]:
    """MusicBrainz search results → earlier recordings of the same song:
    [(recording id, date, length diff s, disambiguation)] – other performances (live, demo, …) left out."""
    own = parse_date(item.get(DATE_FIELD))
    own_kind = {m.lower() for m in OTHER_PERFORMANCE_RE.findall(item.title or "")}
    artists = artist_ids(item)
    found = []
    for rec in results:
        # MusicBrainz' search joins terms with OR: results may be the same title by someone else – keep only
        # recordings credited to (one of) the track's artists
        if artists and not artists & {c.get("artist", {}).get("id") for c in rec.get("artist_credit") or []
                                      if isinstance(c, dict)}:
            continue
        date = parse_date(rec.get("first_release_date"))
        if not date or rec.get("id") == item.mb_trackid or title_key(rec.get("title", "")) != title_key(item.title):
            continue
        kinds = {m.lower() for m in OTHER_PERFORMANCE_RE.findall(f"{rec.get('disambiguation') or ''} "
                                                                  f"{rec.get('title') or ''}")}
        if kinds - own_kind:
            continue
        if own and earlier_or_same(own, date):  # not earlier than the doubtful date → no help
            continue
        diff = None
        if rec.get("length") and item.length:
            diff = round(abs(rec["length"] / 1000 - item.length))
            if diff > tolerance:
                continue
        found.append((rec["id"], rec["first_release_date"], diff, rec.get("disambiguation") or ""))
    return sorted(found, key=lambda c: (c[2] is None, parse_date(c[1])))


class FirstReleaseDatePlugin(BeetsPlugin):
    # typed like beets' own year fields: numeric queries (`recording_first_release_year:1970..1979`), empty when unset
    item_types: ClassVar[dict[str, types.Type]] = {YEAR_FIELD: YearType(), SUSPECT_FIELD: types.NullInteger(),
                                                   ORIG_YEAR_FIELD: YearType(),
                                                   UNLINKED_FIELD: types.NullInteger()}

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

        Item._media_tag_fields = Item._media_tag_fields | {DATE_FIELD, ORIG_DATE_FIELD}
        self.config.add({"follow_versions": "compilations"})
        for year_field, date_field in COMPUTED_YEARS.items():
            self.template_fields[year_field] = lambda item, field=date_field: year_of(item.get(field))
        self._lookups: dict[str, dict] = {}
        self.register_listener("mb_track_extract", self.extract)
        self.register_listener("import_task_apply", self.imported)
        self.register_listener("albuminfo_received", self.checked)

    @staticmethod
    def extract(data) -> dict:
        """Raw MusicBrainz recording (keys in snake_case) → extra fields for TrackInfo."""
        date = parse_date((data or {}).get("first_release_date"))
        if date is None:
            return {}
        return {DATE_FIELD: format_date(date)}

    def checked(self, info) -> None:
        try:
            check_album(info)
        except Exception as exc:  # noqa: BLE001 – never break an import over an extra date
            self._log.warning("firstreleasedate: Prüfung übersprungen: {0}", exc)

    def _lookup(self, recording_id: str) -> dict:
        if recording_id not in self._lookups:
            from beetsplug._utils.musicbrainz import MusicBrainzAPI  # beets' own client: rate limit + user agent

            if not hasattr(self, "_api"):
                self._api = MusicBrainzAPI()
            try:
                self._lookups[recording_id] = self._api.get_recording(recording_id, includes=["recording-rels"])
            except Exception as exc:  # noqa: BLE001 – a failed lookup must not break an import
                self._log.warning("firstreleasedate: Aufnahme {0} nicht abrufbar: {1}", recording_id, exc)
                return {}
        return self._lookups[recording_id]

    def wants_versions(self, item) -> bool:
        mode = str(self.config["follow_versions"].get()).lower()
        if mode in ("no", "false", "0", "none"):
            return False
        return mode == "all" or is_compilation(item)

    def original_fields(self, item) -> dict:
        """{ORIG_*: value} for an item whose recording was made from an earlier one, else {}."""
        if not item.get("mb_trackid") or not self.wants_versions(item):
            return {}
        found = find_original(self._lookup, item.get("mb_trackid"), parse_date(item.get(DATE_FIELD)))
        if not found:
            own = self._lookup(item.get("mb_trackid"))
            if VERSION_WORDS_RE.search(own.get("disambiguation") or "") and not derived_from(own):
                return {UNLINKED_FIELD: 1}
            return {}
        rid, date = found
        return {ORIG_DATE_FIELD: date, ORIG_ID_FIELD: rid}

    def imported(self, session, task) -> None:
        try:
            for item in task.items if task.is_album else [task.item]:
                new = self.original_fields(item)
                for field in ORIG_FIELDS:
                    if new.get(field):
                        item[field] = new[field]
                    elif field in item.keys():
                        del item[field]
        except Exception as exc:  # noqa: BLE001
            self._log.warning("firstreleasedate: Original-Aufnahmen übersprungen: {0}", exc)

    def commands(self):
        command = ui.Subcommand("firstreleasedate",
                                help="Erstveröffentlichung je Aufnahme (MusicBrainz) für vorhandene Alben eintragen (Album-Abfrage)")
        command.parser.add_option("-n", "--pretend", action="store_true", default=False, help="nur anzeigen")
        command.parser.add_option("-k", "--kandidaten", action="store_true", default=False,
                                  help="Arbeitsliste: verdächtige Titel mit früheren Aufnahmen bei MusicBrainz")
        command.parser.add_option("--entfernen", action="store_true", default=False,
                                  help="Rückweg: alle Felder dieses Plugins und seine Tags aus den Dateien entfernen "
                                       "(Titel-Abfrage)")
        command.parser.add_option("--alle", action="store_true", default=False,
                                  help="mit --kandidaten: auch schwache Hinweise (B2) auflisten")
        command.func = lambda lib, opts, args: (self.worklist(lib, args, show_all=opts.alle) if opts.kandidaten
                                                else self.remove(lib, args, pretend=opts.pretend) if opts.entfernen
                                                else self.fill(lib, args, pretend=opts.pretend))
        return [command]

    def fill(self, lib, query, *, pretend: bool) -> dict:
        totals = {"alben": 0, "titel": 0, "geaendert": 0, "ohne_datum": 0, "verdaechtig": 0, "original": 0}
        for album in lib.albums(query):
            if not album.mb_albumid:
                continue
            info = metadata_plugins.album_for_id(album.mb_albumid, album.get("data_source") or "MusicBrainz")
            if info is None:
                self._log.warning("firstreleasedate: {0}: Release {1} nicht gefunden", album, album.mb_albumid)
                continue
            by_track = {t.release_track_id: t for t in info.tracks if t.release_track_id}
            totals["alben"] += 1
            for item in album.items():
                track = by_track.get(item.mb_releasetrackid)
                self._apply(item, {f: track.get(f) for f in (DATE_FIELD, SUSPECT_FIELD)} if track else {},
                            totals, pretend)
        # singletons (no album): one recording lookup each, no album context for plausibility checks
        for item in lib.items(list(query) + ["singleton:true"]):
            if item.album_id or not item.mb_trackid:  # "a , b" queries: the extra term only binds to the last part
                continue
            info = metadata_plugins.track_for_id(item.mb_trackid, item.get("data_source") or "MusicBrainz")
            if info is None:
                self._log.warning("firstreleasedate: {0}: Aufnahme {1} nicht gefunden", item, item.mb_trackid)
                continue
            self._apply(item, {DATE_FIELD: info.get(DATE_FIELD)}, totals, pretend)
        ui.print_("FIRSTRELEASEDATE-ERGEBNIS " + ", ".join(f"{k}={v}" for k, v in totals.items()))
        return totals

    def _apply(self, item, new: dict, totals: dict, pretend: bool) -> None:
        """Compare an item with freshly fetched MusicBrainz values; store and write only what changed."""
        totals["titel"] += 1
        probe = {"mb_trackid": item.mb_trackid, "comp": item.comp, "albumtypes": item.get("albumtypes"),
                 DATE_FIELD: new.get(DATE_FIELD)}
        new = {**new, **self.original_fields(probe)}
        if not new.get(DATE_FIELD):
            totals["ohne_datum"] += 1
        if new.get(SUSPECT_FIELD):
            totals["verdaechtig"] += 1
        if new.get(ORIG_DATE_FIELD):
            totals["original"] += 1
        old = {f: item.get(f) for f in STORED_FIELDS}
        stale = [f for f in COMPUTED_YEARS if f in item.keys()]  # stored by an early version
        if _comparable(old) == _comparable(new) and not stale:
            return
        totals["geaendert"] += 1
        ui.print_(f"{item.artist} - {item.title}: {old.get(DATE_FIELD) or '–'} -> {new.get(DATE_FIELD) or '–'}"
                  + (f" (Original {new[ORIG_DATE_FIELD]})" if new.get(ORIG_DATE_FIELD) else "")
                  + (" (Remix/Edit ohne Verknüpfung)" if new.get(UNLINKED_FIELD) else "")
                  + (" (verdächtig)" if new.get(SUSPECT_FIELD) else ""))
        if pretend:
            return
        for field in STORED_FIELDS:
            if new.get(field):
                item[field] = new[field]
            elif field in item.keys():
                del item[field]
        for field in stale:
            del item[field]
        item.store()
        if ui.should_write():
            item.try_write()

    def _search(self, item):
        if not hasattr(self, "_api"):
            from beetsplug._utils.musicbrainz import MusicBrainzAPI  # beets' own client: rate limit + user agent

            self._api = MusicBrainzAPI()
        for attempt in range(3):  # MusicBrainz answers 503 when busy – wait and try again
            try:
                return self._api.search("recording", {"arid": item.mb_artistid.split(";")[0].strip(),
                                                      "recording": base_title(item.title)}, limit=100)
            except Exception as exc:  # noqa: BLE001 – one failed search must not end the list
                if attempt == 2:
                    self._log.warning("firstreleasedate: Suche für {0} fehlgeschlagen: {1}", item, exc)
                else:
                    time.sleep(10 * (attempt + 1))
        return None

    def _isrc_hits(self, recording_id: str) -> tuple[dict, list[dict]]:
        """(recording with ISRCs, other recordings sharing one of its ISRCs)."""
        try:
            rec = self._api.get_recording(recording_id, includes=["isrcs"])
        except Exception:  # noqa: BLE001
            return {}, []
        hits = []
        for isrc in (rec.get("isrcs") or [])[:3]:
            try:
                data = self._api._get_resource(f"isrc/{isrc}")
            except Exception:  # noqa: BLE001
                continue
            hits += [r for r in data.get("recordings") or [] if r.get("id") != recording_id]
        return rec, hits

    def worklist(self, lib, query, *, show_all: bool = False) -> dict:
        """Compilation tracks only known from this compilation + unlinked remixes → MusicBrainz work list, sorted by
        evidence (read-only). Without evidence of an earlier version a track is counted, not listed: most of them
        really came out first on that compilation (new songs, soundtracks, covers, exclusive remixes)."""
        totals = {k: 0 for k in EVIDENCE_LABELS}
        totals["fehlgeschlagen"] = 0
        todo = {i.id: i for i in lib.items(list(query) + [f"{SUSPECT_FIELD}:1"])}
        todo.update({i.id: i for i in lib.items(list(query) + [f"{UNLINKED_FIELD}:1"])})
        for item in sorted(todo.values(), key=lambda i: (i.albumartist, i.album, i.disc, i.track)):
            if item.get(ORIG_DATE_FIELD) or not (item.mb_artistid and item.mb_trackid):
                continue
            unlinked = bool(item.get(UNLINKED_FIELD))
            results = self._search(item)
            if results is None:
                totals["fehlgeschlagen"] += 1
                continue
            found = candidates(item, results, tolerance=VERSION_LENGTH_TOLERANCE if unlinked else LENGTH_TOLERANCE)
            rec, isrc_hits = ({}, []) if unlinked else self._isrc_hits(item.mb_trackid)
            klass = evidence_class(item, rec, isrc_hits, found, unlinked)
            totals[klass] += 1
            if klass not in LISTED and not (show_all and klass == "B2"):
                continue
            own = self._lookup(item.mb_trackid) if unlinked else rec
            kind, action = case_of(unlinked, own.get("disambiguation") or "")
            ui.print_(f"[{klass}] {item.artist} - {item.title}  [{item.album}]  hier: {item.get(DATE_FIELD)}  "
                      f"https://musicbrainz.org/recording/{item.mb_trackid}")
            ui.print_(f"    Beleg: {EVIDENCE_LABELS[klass]}")
            ui.print_(f"    Fall: {kind}")
            ui.print_(f"    Aktion: {action}")
            for hit in isrc_hits[:3]:
                ui.print_(f"    gleiche ISRC: {hit.get('first_release_date') or '?'}  "
                          f"https://musicbrainz.org/recording/{hit['id']}")
            for rec_id, date, diff, disambiguation in found[:3]:
                ui.print_(f"    Kandidat: {date}  https://musicbrainz.org/recording/{rec_id}"
                          + (f"  (Länge ±{diff} s)" if diff is not None else "  (Länge unbekannt)")
                          + (f"  [{disambiguation}]" if disambiguation else ""))
        ui.print_("KANDIDATEN-ERGEBNIS " + ", ".join(f"{k}={v}" for k, v in totals.items()))
        return totals

    def remove(self, lib, query, *, pretend: bool) -> dict:
        """Undo: drop this plugin's fields and delete its tags from the files – nothing else is touched."""
        from beets.util import syspath
        from mediafile import MediaFile, UnreadableFileError

        fields = (*STORED_FIELDS, *COMPUTED_YEARS)
        totals = {"titel": 0, "felder_entfernt": 0, "tags_entfernt": 0, "fehler": 0}
        for item in lib.items(query):
            totals["titel"] += 1
            stored = [f for f in fields if f in item.keys()]
            try:
                media = MediaFile(syspath(item.path))
                tagged = [f for f in (DATE_FIELD, ORIG_DATE_FIELD) if getattr(media, f, None)]
            except (UnreadableFileError, OSError) as exc:
                self._log.warning("firstreleasedate: {0} nicht lesbar: {1}", item.path, exc)
                totals["fehler"] += 1
                continue
            if not stored and not tagged:
                continue
            totals["felder_entfernt"] += bool(stored)
            totals["tags_entfernt"] += bool(tagged)
            ui.print_(f"{item.artist} - {item.title}: Felder {', '.join(stored) or '–'}; Tags {', '.join(tagged) or '–'}")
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
        ui.print_("ENTFERNEN-ERGEBNIS " + ", ".join(f"{k}={v}" for k, v in totals.items())
                  + (" (nur Vorschau)" if pretend else ""))
        return totals
