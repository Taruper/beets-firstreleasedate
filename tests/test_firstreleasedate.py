"""Tests for firstreleasedate: take the date over, drop the impossible, mark the doubtful.

Run: `pip install -e .[dev]`, then `python -m pytest` (no network, no music library of your own;
`tests/conftest.py` sets an empty temporary BEETSDIR).
"""

import re
import wave

import pytest
from beets.autotag.hooks import AlbumInfo, TrackInfo
from beets.library import Item as BeetsItem
from beets.library import Library
from mediafile import MediaFile

from beetsplug import firstreleasedate as fr


def the_plugin():
    global _PLUGIN
    if _PLUGIN is None:
        _PLUGIN = fr.FirstReleaseDatePlugin()
    return _PLUGIN


_PLUGIN = None


@pytest.mark.parametrize("raw, expected", [
    ("1984-11-13", (1984, 11, 13)), ("1985-07", (1985, 7, 0)), ("1985", (1985, 0, 0)),
    ("", None), (None, None), ("1850", None), ("1984-13", None), ("whatever", None),
])
def test_parse_date(raw, expected):
    assert fr.parse_date(raw) == expected


def test_extract_takes_the_musicbrainz_field_and_nothing_else():
    assert fr.FirstReleaseDatePlugin.extract({"first_release_date": "1984-11-13", "title": "x"}) == {
        fr.DATE_FIELD: "1984-11-13"}
    assert fr.FirstReleaseDatePlugin.extract({"first_release_date": "1985"}) == {fr.DATE_FIELD: "1985"}
    assert fr.FirstReleaseDatePlugin.extract({"title": "no date"}) == {}
    assert fr.FirstReleaseDatePlugin.extract(None) == {}


def album(*dates, year=2000, original=2000, va=True):
    tracks = []
    for date in dates:
        track = TrackInfo(title="t")
        track.update(fr.FirstReleaseDatePlugin.extract({"first_release_date": date}))
        tracks.append(track)
    info = AlbumInfo(tracks=tracks, va=va, year=year, original_year=original)
    return info


def fields(track):
    return {k: track.get(k) for k in (fr.DATE_FIELD, fr.YEAR_FIELD, fr.SUSPECT_FIELD) if track.get(k) is not None}


def test_compilation_keeps_song_dates_and_marks_the_doubtful():
    info = album("1973-03-08", "2000", "2003", va=True)
    fr.check_album(info)
    assert fields(info.tracks[0]) == {fr.DATE_FIELD: "1973-03-08"}
    assert fields(info.tracks[1])[fr.SUSPECT_FIELD] == 1  # = year of the compilation: probably not merged
    assert fields(info.tracks[2]) == {}  # after the release itself: impossible


def test_normal_album_drops_dates_after_the_original_album():
    info = album("1983-05-21", "1973", "1972", year=1993, original=1973, va=False)
    fr.check_album(info)
    assert fields(info.tracks[0]) == {}  # CD track "first" released 1983 → fall back to the original album
    assert fields(info.tracks[1])[fr.DATE_FIELD] == "1973"
    assert fields(info.tracks[2])[fr.DATE_FIELD] == "1972"  # single before the album: kept


def test_month_precision_counts_as_possibly_the_same_day():
    assert fr.earlier_or_same((1973, 3, 0), (1973, 3, 24))
    assert fr.earlier_or_same((1973, 0, 0), (1973, 1, 1))
    assert not fr.earlier_or_same((1974, 0, 0), (1973, 12, 31))


def test_comparable_ignores_db_text_types():
    assert fr._comparable({fr.YEAR_FIELD: "1984", fr.SUSPECT_FIELD: None}) == fr._comparable({fr.YEAR_FIELD: 1984})


def test_base_title_strips_version_notes():
    assert fr.base_title("Cold as Ice (2008 Remaster)") == "Cold as Ice"
    assert fr.base_title("Hold the Line - Single Version") == "Hold the Line"
    assert fr.title_key("Don’t Stop Me Now [Live]") == fr.title_key("Don't Stop Me Now")


class Item(dict):
    def __getattr__(self, name):
        return self.get(name)


def test_candidates_need_same_title_earlier_date_and_similar_length():
    item = Item(title="Material Girl", mb_trackid="own", length=240.0, mb_artistid="madonna",
                **{fr.DATE_FIELD: "2019-06-28"})
    results = [
        {"id": "own", "title": "Material Girl", "first_release_date": "2019-06-28", "length": 240000},
        {"id": "orig", "title": "Material Girl", "first_release_date": "1984-11-12", "length": 241000},
        {"id": "live", "title": "Material Girl (live)", "first_release_date": "1987", "length": 300000},
        {"id": "other", "title": "Like a Virgin", "first_release_date": "1984", "length": 240000},
        {"id": "later", "title": "Material Girl", "first_release_date": "2020", "length": 240000},
        {"id": "nolen", "title": "Material Girl", "first_release_date": "1985"},
        {"id": "livever", "title": "Material Girl", "first_release_date": "1983", "length": 240000,
         "disambiguation": "live, 1983-05-01"},
        {"id": "demo", "title": "Material Girl (demo)", "first_release_date": "1983", "length": 240000},
        {"id": "otherartist", "title": "Material Girl", "first_release_date": "1979", "length": 240000,
         "artist_credit": [{"artist": {"id": "someone-else"}}]},
    ]
    for rec in results:
        rec.setdefault("artist_credit", [{"artist": {"id": "madonna"}}])
    found = [c[:4] for c in fr.candidates(item, results)]
    assert found == [("orig", "1984-11-12", 1, ""), ("nolen", "1985", None, "")]


def test_case_of_follows_the_musicbrainz_rules():
    assert "merge" in fr.case_of(True, "2011 remaster")[1]
    assert "edit of" in fr.case_of(True, "radio edit")[1]
    assert "remix of" in fr.case_of(True, "2007 remix")[1]
    assert "ONLY if identical" in fr.case_of(False, "")[1]


def rel(kind, target, direction="forward"):
    return {"type": kind, "direction": direction, "recording": {"id": target}}


DATA = {
    "remix2007": {"first_release_date": "2007-04-02", "recording_relations": [rel("remix", "orig")]},
    "orig": {"first_release_date": "1980-03-28", "recording_relations": [rel("remix", "remix2007", "backward")]},
    "radioedit": {"first_release_date": "1999", "recording_relations": [rel("edit", "remix2007")]},
    "live": {"first_release_date": "1990", "recording_relations": [rel("mashes up", "orig")]},
    "loop_a": {"first_release_date": "2001", "recording_relations": [rel("remix", "loop_b")]},
    "loop_b": {"first_release_date": "2002", "recording_relations": [rel("remix", "loop_a")]},
}


def test_find_original_follows_remix_and_edit_links_to_the_earliest_source():
    assert fr.find_original(DATA.get, "remix2007", (2007, 4, 2)) == ("orig", "1980-03-28")
    assert fr.find_original(DATA.get, "radioedit", (1999, 0, 0)) == ("orig", "1980-03-28")  # two hops


def test_find_original_ignores_other_links_backward_links_and_later_sources():
    assert fr.find_original(DATA.get, "orig", (1980, 3, 28)) is None  # backward = "has a remix"
    assert fr.find_original(DATA.get, "live", (1990, 0, 0)) is None
    assert fr.find_original(DATA.get, "loop_a", (2001, 0, 0)) is None  # source is later, the loop ends
    assert fr.find_original(lambda rid: None, "x", None) is None


def test_is_compilation_reads_comp_and_albumtypes():
    assert fr.is_compilation({"comp": True})
    assert fr.is_compilation({"albumtypes": ["album", "compilation"]})
    assert fr.is_compilation({"albumtypes": "album; compilation"})
    assert not fr.is_compilation({"albumtypes": ["album"], "comp": False})


def test_version_words_mark_remixes_and_edits_but_not_live_or_rerecordings():
    for text in ("2007 remix", "radio edit", "2011 remaster", "single mix", "Remastered"):
        assert fr.VERSION_WORDS_RE.search(text), text
    for text in ("live, 1987-06-20", "re-recorded", "album version", "", "demo"):
        assert not fr.VERSION_WORDS_RE.search(text), text


def test_unlinked_version_is_flagged_for_the_work_list():
    plugin = fr.FirstReleaseDatePlugin.__new__(fr.FirstReleaseDatePlugin)
    plugin.wants_versions = lambda item: True
    data = {"mama2007": {"first_release_date": "2007-10-01", "disambiguation": "2007 remix"},
            "mama1983": {"first_release_date": "1983-08-22", "disambiguation": ""}}
    plugin._lookup = lambda rid, strict=False: data.get(rid, {})
    assert plugin.original_fields({"mb_trackid": "mama2007", fr.DATE_FIELD: "2007-10-01"}) == {fr.UNLINKED_FIELD: 1}
    assert plugin.original_fields({"mb_trackid": "mama1983", fr.DATE_FIELD: "1983-08-22"}) == {}


def test_years_are_computed_from_the_dates():
    assert fr.year_of("1984-11-13") == 1984 and fr.year_of("1985") == 1985
    assert fr.year_of(None) == 0 and fr.year_of("") == 0
    assert fr.YearType().format(0) == "" and fr.YearType().format(1984) == "1984"
    plugin = the_plugin()
    item = {fr.DATE_FIELD: "1980-03-28", fr.ORIG_DATE_FIELD: "1975"}
    assert plugin.template_fields[fr.YEAR_FIELD](Item(item)) == 1980
    assert plugin.template_fields[fr.ORIG_YEAR_FIELD](Item(item)) == 1975
    assert plugin.template_fields[fr.YEAR_FIELD](Item({})) == 0


def test_evidence_classes_are_honest():
    item = Item(title="Never Surrender", **{fr.DATE_FIELD: "2019-07-05"})
    assert fr.evidence_class(item, {}, [{"first_release_date": "1985"}], [], False) == "A"
    assert fr.evidence_class(item, {}, [], [("x", "1985", 1, "")], False) == "B1"
    assert fr.evidence_class(item, {}, [], [("x", "1985", 4, "")], False) == "B2"
    assert fr.evidence_class(item, {}, [], [("x", "2019-05", 0, "")], False) == "E"  # single ahead of the album
    assert fr.evidence_class(item, {}, [], [], False) == "D"
    assert fr.evidence_class(Item(title="Song (live)", **{fr.DATE_FIELD: "2019"}), {}, [], [("x", "1985", 1, "")],
                             False) == "C"
    assert fr.evidence_class(item, {}, [], [], True) == "V"


# --- 0.2.0 -----------------------------------------------------------------------------------------------------------

class FakeAPI:
    """Stand-in for beets' MusicBrainz client: counts requests, returns prepared answers, never uses the network."""

    def __init__(self, recordings=None, works=None, releases=None, searches=None, counts=None, search_fails=False):
        self.recordings, self.works = recordings or {}, works or {}
        self.releases, self.searches = releases or {}, searches or {}
        self.counts = counts or {}  # adoption phrase search: the `count` MusicBrainz reports (default: all results)
        self.search_fails = search_fails  # every search request fails (503)
        self.calls, self.queries = [], []

    def get_recording(self, rid, includes=None):
        self.calls.append(("recording", rid))
        rec = self.recordings.get(rid, {})
        if "isrcs" in rec and "isrcs" not in (includes or []):  # like MusicBrainz: ISRCs only when asked for
            rec = {k: v for k, v in rec.items() if k != "isrcs"}
        return rec

    def search(self, entity, filters, limit=None, offset=0):
        self.calls.append(("search", filters.get("recording")))
        if self.search_fails:
            raise OSError("503")
        return self.searches.get(filters.get("recording"), [])[offset:offset + (limit or 25)]

    def _get_resource(self, resource, includes=None, **kwargs):
        offset, limit = kwargs.get("offset", 0), kwargs.get("limit", 25)
        if kwargs.get("query"):  # the adoption's phrase search: answers like MusicBrainz, with `count`
            recording = kwargs["query"].split(" AND recording:", 1)[1]
            titles = [re.sub(r"\\(.)", r"\1", q) for q in re.findall(r'"((?:[^"\\]|\\.)*)"', recording)]
            title = titles[0]
            self.calls.append(("phrase-search", title, offset))
            self.queries.append(kwargs["query"])
            if self.search_fails:
                raise OSError("503")
            data = list({rec["id"]: rec for t in titles for rec in self.searches.get(t, [])}.values())
            count = self.counts.get(title, len(data))  # None: MusicBrainz sent no count
            return {**({} if count is None else {"count": count}), "recordings": data[offset:offset + limit]}
        self.calls.append((resource, kwargs.get("work") or kwargs.get("recording"), kwargs.get("offset")))
        if resource == "recording":
            data = self.works.get(kwargs["work"], [])
            return {"recording_count": len(data), "recordings": data[offset:offset + limit]}
        if resource == "release":
            data = self.releases.get(kwargs["recording"], [])
            return {"release_count": len(data), "releases": data[offset:offset + limit]}
        return {}


def plugin_with(api=None, acoustid=None, **config):
    """There is only one plugin instance (beets registers its tag fields globally); configured afresh per test."""
    plugin = the_plugin()
    for key, value in {"follow_versions": "compilations", "max_work_recordings": 200, "acoustid": "list",
                       "retry_pause": 0, "retry_on_import": False, **config}.items():
        if key == "acoustid_mode":
            key = "acoustid"
        plugin.config[key] = value
    plugin._lookups, plugin._works, plugin._release_lists = {}, {}, {}
    for replaced in ("_lookup", "wants_versions", "_mb"):  # replaced by an earlier test
        plugin.__dict__.pop(replaced, None)
    plugin._api = api or FakeAPI()
    plugin._searches, plugin._credited, plugin._adoption_searches = {}, {}, {}
    plugin._transient, plugin._search_failures = [], {}
    plugin._breaker, plugin._down, plugin._outage = False, None, None
    plugin._acoustid = fr.AcoustIDClient(plugin._log, get=acoustid or no_acoustid, interval=0)
    return plugin


def no_acoustid(url, **kwargs):
    pytest.fail(f"unexpected AcoustID request {kwargs.get('params')}")  # BaseException: not swallowed by the client


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """No test may reach the internet: AcoustID and MusicBrainz are replaced by fakes."""
    import requests

    monkeypatch.setattr(requests, "get", lambda *a, **k: pytest.fail(f"network request {a}"))


@pytest.fixture
def lib(tmp_path):
    return Library(str(tmp_path / "library.db"), str(tmp_path))


def wav(path):
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"\0\0" * 800)
    return path


class Task:
    def __init__(self, items, tracks):
        self.is_album, self.items = True, items
        self.match = type("Match", (), {"mapping": dict(zip(items, tracks))})()


# 1. other data sources (Discogs & co. also store their ids in mb_trackid/mb_albumid)

@pytest.mark.parametrize("source, expected", [
    ("MusicBrainz", True), ("musicbrainz", True), ("MusicBrainzPseudoRelease", True), ("", True), (None, True),
    ("Discogs", False), ("Spotify", False), ("Deezer", False),
])
def test_only_musicbrainz_matches_count(source, expected):
    assert fr.from_musicbrainz({"data_source": source}) is expected


def test_discogs_ids_are_never_sent_to_musicbrainz():
    plugin = plugin_with(follow_versions="all")
    plugin._lookup = lambda rid, strict=False: pytest.fail(f"MusicBrainz request for {rid}")
    discogs = Item(mb_trackid="123456", data_source="Discogs", **{fr.DATE_FIELD: "1999"})
    assert plugin.original_fields(discogs) == {}


def test_import_leaves_discogs_items_alone():
    plugin = plugin_with(follow_versions="all")
    plugin._lookup = lambda rid, strict=False: pytest.fail(f"MusicBrainz request for {rid}")
    item = BeetsItem(mb_trackid="123456", data_source="Discogs", title="t")
    item[fr.DATE_FIELD] = "1984"  # e.g. from a Picard tag in the file
    plugin.imported(None, Task([item], [TrackInfo(title="t")]))
    assert item[fr.DATE_FIELD] == "1984"


def test_fill_skips_albums_from_other_sources(lib, monkeypatch):
    monkeypatch.setattr(fr.metadata_plugins, "album_for_id", lambda *a: pytest.fail("request for another data source"))
    album = lib.add_album([BeetsItem(title="t", mb_albumid="999", mb_trackid="1", path=b"/x.flac")])
    album.data_source = "Discogs"
    album.store()
    totals = plugin_with().fill(lib, [], pretend=True)
    assert totals["other_source"] == 1 and totals["albums"] == 0


# 2. compilations: the same as OR later than the compilation's own first release date → suspect

def test_compilation_marks_same_or_later_dates_with_partial_precision():
    info = album("2000", "2000-05-12", "2000-08", "2000-03-01", "1999-12", year=2001, original=2000)
    info.original_month, info.original_day = 5, 12
    fr.check_album(info)
    marks = [t.get(fr.SUSPECT_FIELD) for t in info.tracks]
    # "2000" may be 12 May, "2000-08" came later (only on this edition) – both doubtful
    assert marks == [1, 1, 1, None, None]


def test_regular_album_keeps_its_own_rules():
    info = album("1973", "1973-06", "1974", year=1993, original=1973, va=False)
    fr.check_album(info)
    assert [t.get(fr.DATE_FIELD) for t in info.tracks] == ["1973", "1973-06", None]
    assert all(t.get(fr.SUSPECT_FIELD) is None for t in info.tracks)


# 3. deprecated relationship "first track release" (MusicBrainz: identical recordings, merge them)

LEGACY = {
    "later_copy": {"first_release_date": "1995",
                   "recording_relations": [rel("first track release", "earliest", "backward")]},
    "earliest": {"first_release_date": "1979-06", "recording_relations": [rel("first track release", "later_copy")]},
}


def test_first_track_release_is_a_merge_hint_not_a_date_source():
    # deprecated at MusicBrainz: two entries of one identical recording → merge them there; once merged, the normal
    # first release date is right. The plugin never takes a date over such a link.
    assert fr.find_original(LEGACY.get, "later_copy", (1995, 0, 0)) is None
    assert fr.find_original(LEGACY.get, "earliest", (1979, 6, 0)) is None
    assert fr.duplicates_of(LEGACY["later_copy"]) == ["earliest"]
    assert fr.duplicates_of(LEGACY["earliest"]) == []  # forward = "has later copies"
    assert fr.duplicates_of(DATA["remix2007"]) == []  # a remix is a recording of its own, nothing to merge


def test_remaster_link_still_gives_the_original_date():
    data = {"remaster2011": {"first_release_date": "2011-03", "recording_relations": [rel("remaster", "orig1977")]},
            "orig1977": {"first_release_date": "1977-02-04"}}
    assert fr.find_original(data.get, "remaster2011", (2011, 3, 0)) == ("orig1977", "1977-02-04")
    assert fr.duplicates_of(data["remaster2011"]) == ["orig1977"]  # and it is listed for a merge (class M)


def test_recording_linked_as_identical_is_not_flagged_unlinked():
    copy = {"first_release_date": "2011", "disambiguation": "2011 remaster",
            "recording_relations": [rel("first track release", "earliest", "backward")]}
    plugin = plugin_with(FakeAPI(recordings={"copy": copy}), follow_versions="all")
    assert plugin.original_fields({"mb_trackid": "copy", fr.DATE_FIELD: "2011"}) == {}


# 4. work check in --candidates

def work_rec(rid, date, artists=("artist",), attributes=(), length=200000, title="Song", disambiguation="",
             video=False, work="w1"):
    return {"id": rid, "title": title, "first_release_date": date, "length": length, "video": video,
            "disambiguation": disambiguation, "artist_credit": [{"artist": {"id": a}} for a in artists],
            "work_relations": [{"type": "performance", "direction": "forward", "attributes": list(attributes),
                                "work": {"id": work}}]}


WORK = [
    work_rec("own", "2000"),
    work_rec("orig", "1975-03", title="Song (single version)", length=202000),
    work_rec("live", "1974", attributes=["live"]),
    work_rec("cover", "1960", artists=("someone",), attributes=["cover"]),
    work_rec("samecover", "1961", attributes=["cover"]),
    work_rec("duet", "1976", artists=("artist", "guest")),
    work_rec("video", "1975", video=True),
    work_rec("longer", "1977", length=260000),
    work_rec("later", "2003"),
    work_rec("partial", "1978", attributes=["partial"]),
    work_rec("rerecord", "1990", title="Song (Taylor's Version)"),
    work_rec("demo", "1973", disambiguation="demo"),
]


def suspect_item(**extra):
    return Item(title="Song", mb_trackid="own", mb_artistid="artist", length=200.0,
                **{fr.DATE_FIELD: "2000", **extra})


def test_work_candidates_only_same_artist_same_kind_of_performance():
    assert [c[:4] for c in fr.work_candidates(suspect_item(), WORK, "w1")] == [
        ("orig", "1975-03", 2, "Song (single version)")]


def test_work_candidates_accept_the_same_kind_when_the_track_is_one_too():
    work = [work_rec("own", "2000", attributes=["live"]), *WORK[1:]]
    found = [c[0] for c in fr.work_candidates(suspect_item(), work, "w1")]
    assert "live" in found and "samecover" not in found


def test_work_hit_is_its_own_evidence_class():
    item = suspect_item()
    assert fr.evidence_class(item, {}, [], [], False, [("orig", "1975-03", 2, "")]) == "W"
    assert fr.evidence_class(item, {}, [], [("x", "1985", 1, "")], False, [("orig", "1975", 2, "")]) == "B1"
    assert fr.evidence_class(item, {}, [], [], False, [("pre", "2000-01", 0, "")]) == "E"


def test_music_videos_are_no_search_candidates():
    item = Item(title="Song", mb_trackid="own", mb_artistid="artist", length=200.0, **{fr.DATE_FIELD: "2000"})
    results = [work_rec("video", "1985", video=True), work_rec("audio", "1985")]
    assert [c[0] for c in fr.candidates(item, results)] == ["audio"]


def test_huge_works_are_capped():
    api = FakeAPI(works={"w1": [work_rec(f"r{i}", "1990") for i in range(450)]})
    plugin = plugin_with(api)
    recordings, total = plugin._work_recordings("w1")
    assert (len(recordings), total) == (200, 450)
    assert len(api.calls) == 2  # two pages of 100 – not all 450
    plugin._work_recordings("w1")
    assert len(api.calls) == 2  # cached
    unlimited = plugin_with(FakeAPI(works=api.works), max_work_recordings=0)
    assert len(unlimited._work_recordings("w1")[0]) == 450


def compilation_track(lib, **extra):
    item = BeetsItem(title="Song", artist="Artist", album="Hits 2000", mb_trackid="own", mb_artistid="artist",
                     length=200.0, comp=True, mb_workid="w1", data_source="MusicBrainz", path=b"/x.flac")
    item.update({fr.DATE_FIELD: "2000", fr.SUSPECT_FIELD: 1, **extra})
    lib.add_album([item])
    return item


def test_worklist_lists_work_evidence_with_links_and_changes_nothing(lib, capsys):
    item = compilation_track(lib)
    plugin = plugin_with(FakeAPI(works={"w1": WORK}))
    totals = plugin.worklist(lib, [])
    out = capsys.readouterr().out
    assert totals["W"] == 1
    assert "[W]" in out and "https://musicbrainz.org/recording/orig" in out and "https://musicbrainz.org/work/w1" in out
    fresh = lib.get_item(item.id)
    assert fresh[fr.DATE_FIELD] == "2000" and int(fresh[fr.SUSPECT_FIELD]) == 1
    assert fr.ORIG_DATE_FIELD not in fresh.keys() and fr.UNLINKED_FIELD not in fresh.keys()


def test_worklist_skips_other_sources(lib):
    compilation_track(lib, data_source="Discogs")
    api = FakeAPI(works={"w1": WORK})
    plugin_with(api).worklist(lib, [])
    assert api.calls == []


def test_worklist_lists_deprecated_duplicate_links(lib, capsys):
    compilation_track(lib, **{fr.ORIG_ID_FIELD: "earliest", fr.ORIG_DATE_FIELD: "1979-06"})
    plugin = plugin_with(FakeAPI(recordings={"own": LEGACY["later_copy"]}))
    assert plugin.worklist(lib, [])["M"] == 1
    assert "https://musicbrainz.org/recording/earliest" in capsys.readouterr().out


def test_first_track_release_sets_no_original_but_is_listed_as_class_m(lib, capsys):
    item = compilation_track(lib)
    plugin = plugin_with(FakeAPI(recordings={"own": LEGACY["later_copy"], "earliest": LEGACY["earliest"]}))
    plugin.imported(None, Task([item], [TrackInfo(title="Song", **{fr.DATE_FIELD: "2000", fr.SUSPECT_FIELD: 1})]))
    assert not any(field in item.keys() for field in fr.ORIG_FIELDS)
    assert plugin.worklist(lib, [])["M"] == 1
    out = capsys.readouterr().out
    assert "[M]" in out and "merge at MusicBrainz" in out and "https://musicbrainz.org/recording/earliest" in out


# 5. Bootleg / Promotion / Pseudo-Release as the earliest release (MusicBrainz only leaves out "Cancelled")

def release(rid, status, date=None, events=()):
    return {"id": rid, "status": status, "date": date, "title": rid,
            "release_events": [{"date": d} for d in events]}


def test_status_hint_when_only_a_bootleg_explains_the_date():
    releases = [release("boot", "Bootleg", "1981"), release("lp", "Official", "1982-11-30")]
    earliest, other = fr.status_hint("1981", releases)
    assert [r["id"] for r in earliest] == ["boot"] and other == "1982-11-30"


@pytest.mark.parametrize("releases", [
    [release("lp", "Official", "1981"), release("boot", "Bootleg", "1983")],  # official release first
    [release("boot", "Bootleg", "1981"), release("lp", "Official", "1981")],  # just as early: the official one counts
    [release("lp", "Official", "1982")],  # does not explain the date (list incomplete/outdated)
    [release("boot", "Bootleg", "1982"), release("lp", "Official", "1983")],  # the 1981 release is missing from the list
    [release("none", None, "1981")],  # no status: cannot be judged
])
def test_no_status_hint_without_clear_evidence(releases):
    assert fr.status_hint("1981", releases) is None


def test_status_hint_reads_release_events_and_ignores_cancelled():
    releases = [release("promo", "Promotion", "1984-02", events=["1983-12-01"]),
                release("cancel", "Cancelled", "1980"), release("single", "Official", "1984-01-10")]
    earliest, other = fr.status_hint("1983-12-01", releases)
    assert earliest[0]["id"] == "promo" and other == "1984-01-10"
    # MusicBrainz sorts a missing month/day last: "1983-12-01" is earlier than "1983"
    assert fr.status_hint("1983-12-01", [release("p", "Promotion", "1983"), *releases]) is not None


def test_releases_must_be_complete():
    many = [release(f"r{i}", "Official", "1990") for i in range(350)]
    assert plugin_with(FakeAPI(releases={"rec": many}))._releases("rec") is None  # no hint based on half the data
    assert len(plugin_with(FakeAPI(releases={"rec": many[:150]}))._releases("rec")) == 150


def test_status_is_checked_for_tracks_older_than_their_regular_album():
    assert fr.needs_status_check(Item(original_year=1984, album_id=1, **{fr.DATE_FIELD: "1983-10"}))
    assert not fr.needs_status_check(Item(original_year=1984, album_id=1, **{fr.DATE_FIELD: "1984-01"}))
    assert not fr.needs_status_check(Item(original_year=1984, album_id=1, comp=True, **{fr.DATE_FIELD: "1960"}))
    assert not fr.needs_status_check(Item(original_year=1984, **{fr.DATE_FIELD: "1983"}))  # singleton


def test_worklist_prints_status_hint(lib, capsys):
    item = BeetsItem(title="Song", artist="Artist", album="LP", mb_trackid="rec", original_year=1982,
                     data_source="MusicBrainz", path=b"/x.flac")
    item[fr.DATE_FIELD] = "1981"
    lib.add_album([item])
    api = FakeAPI(releases={"rec": [release("boot", "Bootleg", "1981"), release("lp", "Official", "1982")]})
    assert plugin_with(api).worklist(lib, [])["S"] == 1
    out = capsys.readouterr().out
    assert "https://musicbrainz.org/release/boot" in out and "Official" not in out


# 6. no stale values: re-import and tag in the file

def test_reimport_removes_a_date_the_new_match_does_not_back():
    plugin = plugin_with(follow_versions="no")
    item = BeetsItem(title="t", mb_trackid="new", data_source="MusicBrainz")
    item.update({fr.DATE_FIELD: "1999", fr.SUSPECT_FIELD: 1})  # from the file or an earlier import
    kept = BeetsItem(title="u", mb_trackid="other", data_source="MusicBrainz")
    kept[fr.DATE_FIELD] = "1971"
    tracks = [TrackInfo(title="t"), TrackInfo(title="u", **{fr.DATE_FIELD: "1971"})]
    plugin.imported(None, Task([item, kept], tracks))
    assert fr.DATE_FIELD not in item.keys() and fr.SUSPECT_FIELD not in item.keys()
    assert kept[fr.DATE_FIELD] == "1971"


def test_failed_musicbrainz_request_never_removes_stored_originals():
    # review 2026-11-28: a network error counted as "no original" – stored values (and, since 0.2.0, the tag in the
    # file) would have been deleted. Now everything stays as it is; the next run tries again.
    plugin = plugin_with(follow_versions="all")
    plugin._mb = lambda: (_ for _ in ()).throw(OSError("MusicBrainz not reachable"))
    plugin._lookups = {}
    item = BeetsItem(title="t", mb_trackid="remix2007", data_source="MusicBrainz")
    item.update({fr.ORIG_DATE_FIELD: "1983-08-22", fr.ORIG_ID_FIELD: "mama1983"})
    plugin.imported(None, Task([item], [TrackInfo(title="t", **{fr.DATE_FIELD: "2007-10-01"})]))
    assert item[fr.ORIG_DATE_FIELD] == "1983-08-22" and item[fr.ORIG_ID_FIELD] == "mama1983"
    assert fr.PENDING_FIELD not in item.keys()  # no tag deletion on the next write


def test_removed_date_is_also_removed_from_the_file(lib, tmp_path):
    plugin = plugin_with()
    path = wav(tmp_path / "song.wav")
    item = BeetsItem.from_path(str(path))
    lib.add(item)
    item[fr.DATE_FIELD] = "1984-11-13"
    item.write()
    assert MediaFile(str(path)).recording_first_release_date == "1984-11-13"
    plugin._remove(item, [fr.DATE_FIELD])
    item.write()
    assert MediaFile(str(path)).recording_first_release_date is None
    item.read()  # like `beet update`: nothing comes back
    assert not item.get(fr.DATE_FIELD)


def test_tags_of_untouched_items_are_never_deleted():
    plugin = plugin_with()
    tags = {"title": "t"}
    plugin.writing(item=BeetsItem(title="t"), path=b"/x", tags=tags)  # e.g. a Picard tag, never removed by us
    assert tags == {"title": "t"}


# --- second review 2026-11-28 ------------------------------------------------------------------------------------------

import datetime  # noqa: E402
import os  # noqa: E402

from beets import config as beets_config  # noqa: E402
from beets import plugins as beets_plugins  # noqa: E402
from beets.autotag import AlbumMatch, Recommendation  # noqa: E402
from beets.autotag.distance import Distance  # noqa: E402
from beets.importer import tasks as import_tasks  # noqa: E402
from beets.test.helper import ImportSessionFixture  # noqa: E402
from mediafile import UnreadableFileError  # noqa: E402

IMPORT_CONFIG = {"autotag": True, "copy": False, "move": False, "link": False, "hardlink": False, "reflink": False,
                 "write": True, "resume": False, "incremental": False, "quiet": True, "timid": False,
                 "singletons": False, "group_albums": False, "from_scratch": False, "pretend": False}


@pytest.fixture
def run_import(lib, monkeypatch):
    """Run beets' real import pipeline (read/query tasks, apply, add with its re-import bookkeeping, plugin stages,
    write) with a prepared MusicBrainz match instead of a search - no network."""
    plugin = plugin_with(follow_versions="no")
    saved = {key: beets_config["import"][key].get() for key in [*IMPORT_CONFIG, "delete"]}
    threaded = beets_config["threaded"].get()
    for key, value in IMPORT_CONFIG.items():
        beets_config["import"][key] = value
    beets_config["threaded"] = False
    monkeypatch.setattr(beets_plugins, "_instances", [plugin])  # import stages come from the loaded plugins

    def run(info, paths=None, query=None):
        def tag_album(source, *args, **kwargs):
            plugin.checked(info)  # albuminfo_received
            return [AlbumMatch(Distance(), info, dict(zip(source.items, info.tracks)))], Recommendation.strong

        monkeypatch.setattr(import_tasks, "tag_album", tag_album)
        ImportSessionFixture(lib, None, paths, query).run()
        return lib.items().get()

    yield run
    for key, value in saved.items():
        beets_config["import"][key] = value
    beets_config["threaded"] = threaded


def release_info(date=None, source="MusicBrainz"):
    track = TrackInfo(title="Song", track_id="newrec", release_track_id="newtrack", index=1, medium=1,
                      medium_index=1, length=0.1)
    if date:
        track[fr.DATE_FIELD] = date
    return AlbumInfo(tracks=[track], album="Hits", album_id="newrel", artist="Artist", artist_id="a", va=True,
                     year=2000, original_year=2000, data_source=source)


def library_track(lib, tmp_path):
    """A track imported earlier: date, suspect mark and version source in the database, tags in the file."""
    folder = tmp_path / "album"
    folder.mkdir()
    item = BeetsItem.from_path(str(wav(folder / "01.wav")))
    item.update({"title": "Song", "artist": "Artist", "album": "Hits", "mb_trackid": "oldrec",
                 "mb_albumid": "oldrel", "data_source": "MusicBrainz", fr.DATE_FIELD: "1999", fr.SUSPECT_FIELD: 1,
                 fr.ORIG_DATE_FIELD: "1990", fr.ORIG_ID_FIELD: "src"})
    lib.add_album([item])
    item.write()
    assert file_tags(item) == ("1999", "1990")
    return item, os.fsencode(str(folder))


def file_tags(item):
    media = MediaFile(item.path)
    return media.recording_first_release_date, media.original_recording_first_release_date


@pytest.mark.parametrize("mode", ["import -L", "same path again"])
@pytest.mark.parametrize("date", ["1971", None])
def test_reimport_through_the_pipeline_takes_new_values_and_removals(lib, tmp_path, run_import, mode, date):
    # review: beets' reimport_metadata() copied the old flexible fields back after import_task_apply - new values
    # and removals were undone in the database
    _, folder = library_track(lib, tmp_path)
    info = release_info(date)
    new = run_import(info, query=[]) if mode == "import -L" else run_import(info, paths=[folder])
    assert len(lib.items()) == 1 and new.mb_trackid == "newrec"
    assert new.get(fr.DATE_FIELD) == date
    assert fr.SUSPECT_FIELD not in new.keys()  # 1971 is no doubtful date on a 2000 compilation; None: no date
    assert fr.ORIG_DATE_FIELD not in new.keys() and fr.ORIG_ID_FIELD not in new.keys()  # follow_versions: no
    assert file_tags(new) == (date, None)
    assert fr.PENDING_FIELD not in new.keys()  # the write succeeded


def test_reimport_with_another_data_source_removes_musicbrainz_values(lib, tmp_path, run_import):
    # review: an item re-matched from MusicBrainz to Discogs kept this plugin's (stale) MusicBrainz values
    _, folder = library_track(lib, tmp_path)
    new = run_import(release_info(source="Discogs"), paths=[folder])
    assert new.data_source == "Discogs"
    assert not any(field in new.keys() for field in fr.STORED_FIELDS)
    assert file_tags(new) == (None, None)


def test_fresh_discogs_import_keeps_a_picard_tag(tmp_path, run_import):
    folder = tmp_path / "album"
    folder.mkdir()
    media = MediaFile(str(wav(folder / "01.wav")))
    media.recording_first_release_date = "1984"  # written by Picard
    media.save()
    new = run_import(release_info(source="Discogs"), paths=[os.fsencode(str(folder))])
    assert new.get(fr.DATE_FIELD) == "1984" and file_tags(new) == ("1984", None)


def test_fill_maps_tracks_like_mbsync_and_never_empties_an_unmatched_track(lib, tmp_path, monkeypatch):
    # review: a track whose release track id is not (or no longer) on the release counted as "no date" - its date
    # and tag were deleted
    moved = BeetsItem(title="a", mb_trackid="rec1", mb_releasetrackid="OLDTRACK", **{fr.DATE_FIELD: "1973-03-01"})
    copy2 = BeetsItem(title="b", mb_trackid="twice", disc=1, track=2, **{fr.DATE_FIELD: "1970"})
    gone = BeetsItem(title="c", mb_trackid="rec9", **{fr.DATE_FIELD: "1972"})
    items = [moved, copy2, gone]
    for number, item in enumerate(items):
        item.path = os.fsencode(str(wav(tmp_path / f"{number}.wav")))
        item.update({"mb_albumid": "rel", "data_source": "MusicBrainz"})
    lib.add_album(items)
    for item in items:
        item.write()
    tracks = [TrackInfo(title="a", track_id="rec1", release_track_id="NEWTRACK", **{fr.DATE_FIELD: "1973-03-01"}),
              TrackInfo(title="b", track_id="twice", release_track_id="t1", medium=1, medium_index=1),
              TrackInfo(title="b", track_id="twice", release_track_id="t2", medium=1, medium_index=2,
                        **{fr.DATE_FIELD: "1971"})]
    info = AlbumInfo(tracks=tracks, album_id="rel", year=1973, original_year=1973, va=False,
                     data_source="MusicBrainz")
    monkeypatch.setattr(fr.metadata_plugins, "album_for_id", lambda *a: info)
    totals = plugin_with(follow_versions="no").fill(lib, [], pretend=False)
    assert {i.title: i.get(fr.DATE_FIELD) for i in lib.items()} == {"a": "1973-03-01", "b": "1971", "c": "1972"}
    assert totals["unmatched"] == 1 and totals["changed"] == 1  # b: the copy on disc 1, track 2
    assert file_tags(lib.items("title:c").get())[0] == "1972"


def test_mbsync_drops_values_the_new_data_no_longer_has(lib):
    # review: mbsync only applies values that exist - a suspect mark and an original date contradicted by the new
    # (merged, earlier) date stayed, and the player showed the "original" 1990 instead of 1973
    plugin = plugin_with()
    merged = BeetsItem(title="t", mb_trackid="r", mb_releasetrackid="rt", data_source="MusicBrainz")
    merged.update({fr.DATE_FIELD: "2000", fr.SUSPECT_FIELD: 1, fr.ORIG_DATE_FIELD: "1990", fr.ORIG_ID_FIELD: "x"})
    dropped = BeetsItem(title="u", mb_trackid="q", mb_releasetrackid="qt", data_source="MusicBrainz")
    dropped[fr.DATE_FIELD] = "1999"
    lib.add_album([merged, dropped])
    tracks = [TrackInfo(title="t", track_id="r", release_track_id="rt", **{fr.DATE_FIELD: "1973"}),
              TrackInfo(title="u", track_id="q", release_track_id="qt", **{fr.DATE_FIELD: "2005"})]
    info = AlbumInfo(tracks=tracks, va=True, year=2000, original_year=2000, data_source="MusicBrainz",
                     album_id="a")
    plugin.checked(info)  # albuminfo_received: 2005 is later than the release -> dropped
    AlbumMatch(Distance(), info, {merged: tracks[0], dropped: tracks[1]}).apply_metadata(from_scratch=False)
    assert {f: merged.get(f) for f in fr.STORED_FIELDS if merged.get(f)} == {fr.DATE_FIELD: "1973"}
    assert dropped.get(fr.DATE_FIELD) is None
    assert fr.pending_tags(merged) == {fr.ORIG_DATE_FIELD} and fr.pending_tags(dropped) == {fr.DATE_FIELD}


def test_import_candidates_are_not_touched_by_the_mbsync_check():
    plugin_with()
    item = BeetsItem(title="t", mb_trackid="r", data_source="MusicBrainz", **{fr.DATE_FIELD: "1999"})  # not stored
    info = AlbumInfo(tracks=[TrackInfo(title="t", track_id="r")], data_source="MusicBrainz", album_id="a")
    AlbumMatch(Distance(), info, {item: info.tracks[0]})
    assert item[fr.DATE_FIELD] == "1999"


@pytest.mark.parametrize("own, original, earlier", [
    ("2007-04-02", "1980-03-28", True), ("1980-05-01", "1980", False), ("1980", "1980", False),
    ("1979", "1980", False), (None, "1980", False), ("1981", "1980", True),
])
def test_an_original_must_be_strictly_earlier_than_the_own_date(own, original, earlier):
    assert fr.original_is_earlier(own, original) is earlier


def test_original_not_earlier_than_the_own_date_is_never_stored_or_written(lib, tmp_path):
    plugin = plugin_with(follow_versions="all")
    plugin._mb = lambda: (_ for _ in ()).throw(OSError("MusicBrainz not reachable"))  # keeps the stored original
    item = BeetsItem(title="t", mb_trackid="rec", data_source="MusicBrainz", comp=True,
                     path=os.fsencode(str(wav(tmp_path / "a.wav"))))
    item.update({fr.DATE_FIELD: "2007", fr.ORIG_DATE_FIELD: "1990", fr.ORIG_ID_FIELD: "src"})
    lib.add(item)
    totals = {"tracks": 0, "changed": 0, "no_date": 0, "suspect": 0, "original": 0}
    plugin._apply(item, {fr.DATE_FIELD: "1985"}, totals, pretend=False)  # MusicBrainz now: 1985 (merged)
    fresh = lib.get_item(item.id)
    assert fresh[fr.DATE_FIELD] == "1985" and fr.ORIG_DATE_FIELD not in fresh.keys() and totals["original"] == 0
    assert file_tags(fresh) == ("1985", None)
    # and a value that slipped into the database (e.g. by hand) never reaches the file
    fresh[fr.ORIG_DATE_FIELD] = "1985"
    fresh.write()
    assert file_tags(fresh) == ("1985", None)


def test_no_original_without_an_own_date():
    # review: with an unknown own date any source date was taken - even one later than the release you own
    data = {"remix": {"first_release_date": None, "recording_relations": [rel("remix", "src")]},
            "src": {"first_release_date": "2015"}}
    asked = []
    assert fr.find_original(lambda rid: asked.append(rid) or data.get(rid), "remix", None) is None
    assert asked == []  # not even a request


def test_write_deletes_only_the_tag_this_plugin_removed(tmp_path):
    # review: the write listener deleted every plugin tag the item lacked - a Picard RECORDING_FIRSTRELEASEDATE too
    plugin = plugin_with()
    path = wav(tmp_path / "c.wav")
    media = MediaFile(str(path))
    media.recording_first_release_date = "1984"  # Picard
    media.original_recording_first_release_date = "1980"
    media.save()
    item = BeetsItem(path=os.fsencode(str(path)), title="x")
    item[fr.ORIG_DATE_FIELD] = "1980"
    plugin._remove(item, [fr.ORIG_DATE_FIELD])
    item.write()
    assert file_tags(item) == ("1984", None)
    assert fr.PENDING_FIELD not in item.keys()


def test_failed_write_keeps_the_tag_removal_pending_until_a_write_succeeds(lib, tmp_path, monkeypatch):
    # review: a locked file (or import.write: no) left the removed tag in the file for good; later refreshes saw
    # database == MusicBrainz and never tried again
    plugin = plugin_with(follow_versions="no")
    item = BeetsItem(title="t", mb_trackid="rec", mb_releasetrackid="rt", mb_albumid="rel", data_source="MusicBrainz",
                     path=os.fsencode(str(wav(tmp_path / "a.wav"))), **{fr.DATE_FIELD: "1999"})
    lib.add_album([item])
    item.write()
    original_save = MediaFile.save

    def locked(self, **kwargs):
        raise UnreadableFileError(self.filename, "locked")

    monkeypatch.setattr(MediaFile, "save", locked)
    info = AlbumInfo(tracks=[TrackInfo(title="t", track_id="rec", release_track_id="rt")], album_id="rel", va=False,
                     data_source="MusicBrainz")  # MusicBrainz no longer has a date
    monkeypatch.setattr(fr.metadata_plugins, "album_for_id", lambda *a: info)
    plugin.fill(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert fr.DATE_FIELD not in stored.keys() and file_tags(stored)[0] == "1999"  # file locked
    assert fr.pending_tags(stored) == {fr.DATE_FIELD}  # remembered in the database, not only in memory
    monkeypatch.setattr(MediaFile, "save", original_save)
    totals = plugin.fill(lib, [], pretend=False)  # database == MusicBrainz, but the removal is still pending
    stored = lib.get_item(item.id)
    assert totals["tag_retry"] == 1 and totals["changed"] == 0
    assert file_tags(stored)[0] is None and fr.PENDING_FIELD not in stored.keys()
    assert "tag_retry" not in plugin.fill(lib, [], pretend=False)  # idempotent


def test_fill_writes_only_its_own_tags_and_leaves_every_other_tag_alone(lib, tmp_path, monkeypatch):
    # twin test 2026-11-29 on real files: `item.try_write()` rewrote ALL tags from the database - lyrics kept only in
    # the file were deleted, composers split, genre separators changed. The plugin's commands must touch only its tags.
    plugin = plugin_with(follow_versions="no")
    path = wav(tmp_path / "b.wav")
    media = MediaFile(str(path))
    media.lyrics, media.composer, media.genre = "[Instrumental]", "A, B, C", "Pop; Indie Pop"
    media.save()
    item = BeetsItem.from_path(str(path))
    item.update({"title": "t", "mb_trackid": "rec", "mb_releasetrackid": "rt", "mb_albumid": "rel",
                 "data_source": "MusicBrainz", "lyrics": "", "composer": "A", "genre": "Rock"})  # database differs
    lib.add_album([item])
    info = AlbumInfo(tracks=[TrackInfo(title="t", track_id="rec", release_track_id="rt",
                                       **{fr.DATE_FIELD: "1977-02-04"})], album_id="rel", va=False,
                     data_source="MusicBrainz")
    monkeypatch.setattr(fr.metadata_plugins, "album_for_id", lambda *a: info)
    assert plugin.fill(lib, [], pretend=False)["changed"] == 1
    after = MediaFile(str(path))
    assert after.recording_first_release_date == "1977-02-04"
    assert (after.lyrics, after.composer, after.genre) == ("[Instrumental]", "A, B, C", "Pop; Indie Pop")
    stored = lib.get_item(item.id)
    assert stored.mtime == stored.current_mtime()  # `beet update` sees no stray change


class FailingAPI(FakeAPI):
    """FakeAPI whose requests fail for the given kinds ("get_recording" or a resource such as "isrc")."""

    def __init__(self, fail=(), **kwargs):
        super().__init__(**kwargs)
        self.fail = set(fail)

    def get_recording(self, rid, includes=None):
        if "get_recording" in self.fail:
            raise OSError("503")
        return super().get_recording(rid, includes)

    def _get_resource(self, resource, includes=None, **kwargs):
        if resource.split("/")[0] in self.fail:
            raise OSError("503")
        return super()._get_resource(resource, includes, **kwargs)


@pytest.mark.parametrize("fail", ["isrc", "recording", "get_recording"])
def test_candidates_count_failed_lookups(lib, fail):
    # review: a failed ISRC/work/recording lookup looked like "no evidence" (class D, or nothing at all)
    compilation_track(lib)
    api = FailingAPI(fail=[fail], works={"w1": WORK}, recordings={"own": {"isrcs": ["SEAYD7415011"]}})
    totals = plugin_with(api).worklist(lib, [])
    assert totals["failed"] >= 1 and totals["D"] == 0 and totals["W"] == 0


def test_failed_work_lookups_are_not_cached():
    api = FailingAPI(fail=["recording"], works={"w1": WORK})
    plugin = plugin_with(api)
    with pytest.raises(fr.LookupFailed):
        plugin._work_recordings("w1")
    api.fail.clear()
    assert len(plugin._work_recordings("w1")[0]) == len(WORK)


def test_recordings_with_too_many_releases_are_reported_separately(lib, capsys):
    item = BeetsItem(title="Song", artist="Artist", album="LP", mb_trackid="rec", original_year=1982,
                     data_source="MusicBrainz", path=b"/x.flac", **{fr.DATE_FIELD: "1981"})
    lib.add_album([item])
    many = [release(f"r{i}", "Official", "1990") for i in range(350)]
    totals = plugin_with(FakeAPI(releases={"rec": many})).worklist(lib, [])
    assert totals["too_many_releases"] == 1 and totals["failed"] == 0
    assert "more than 300 releases" in capsys.readouterr().out


def test_console_output_has_no_en_dash(lib, capsys, monkeypatch):
    # review: "–" shows as "?" on Windows consoles
    compilation_track(lib, isrc="SEAYD7415011")
    plugin_with(FakeAPI(works={"w1": WORK}, recordings={"own": LEGACY["later_copy"]})).worklist(lib, [])
    for album_ in lib.albums():
        album_.mb_albumid = "x"
        album_.store()
    info = AlbumInfo(tracks=[TrackInfo(title="Song", track_id="own")], album_id="x", data_source="MusicBrainz")
    monkeypatch.setattr(fr.metadata_plugins, "album_for_id", lambda *a: info)
    plugin_with(follow_versions="no").fill(lib, [], pretend=True)
    out = capsys.readouterr().out
    assert "[W]" in out and "[M]" in out and "[I]" in out and "2000 -> -" in out
    assert "–" not in out and "…" not in out
    printed = [*fr.EVIDENCE_LABELS.values(),
               *(text for unlinked in (True, False) for disambiguation in ("2011 remaster", "radio edit", "remix", "")
                 for text in fr.case_of(unlinked, disambiguation))]
    assert not [text for text in printed if "–" in text or "…" in text]


# class I: ISRC assigned in an earlier year than the stored first release

@pytest.mark.parametrize("isrc, year", [
    ("SEAYD7415011", 1974), ("SE-AYD-74-15011", 1974), ("seayd7415011", 1974), ("USRC19900001", 1999),
    ("GBAYE3100001", 1931), ("GBAYE0000001", 2000), ("GBAYE2600001", 2026),
    ("GBAYE3000001", 2030 if datetime.date.today().year >= 2030 else None),  # 30 -> 2030: no future years
    ("", None), (None, None), ("SEAYD741501", None), ("SEAYD74150111", None), ("S1AYD7415011", None),
    ("SEAYD74A5011", None), ("SEAYDX415011", None),
])
def test_isrc_year(isrc, year):
    assert fr.isrc_year(isrc) == year


def test_earlier_isrcs_reads_several_codes_and_needs_a_stored_date():
    item = Item(isrc="USABC0512345; SEAYD7415011;bad", **{fr.DATE_FIELD: "1992-06-01"})
    assert fr.earlier_isrcs(item) == [(1974, "SEAYD7415011")]
    assert fr.earlier_isrcs(Item(isrc="SEAYD7415011", **{fr.DATE_FIELD: "1974"})) == []  # same year: fine
    assert fr.earlier_isrcs(Item(isrc="SEAYD7415011")) == []  # no stored date
    assert fr.earlier_isrcs(Item(isrc="", **{fr.DATE_FIELD: "1992"})) == []


def test_worklist_lists_isrc_year_for_every_track_without_requests(lib, capsys):
    # the owner's library: ABBA "Waterloo (German version)", ISRC SEAYD7415011, stored 1992 - released 1974
    item = BeetsItem(title="Waterloo (German version)", artist="ABBA", album="Gold", mb_trackid="rec",
                     data_source="MusicBrainz", isrc="SEAYD7415011", path=b"/x.flac", **{fr.DATE_FIELD: "1992"})
    later = BeetsItem(title="Other", artist="ABBA", album="Gold", mb_trackid="rec2", data_source="MusicBrainz",
                      isrc="SEAYD9200001", path=b"/y.flac", **{fr.DATE_FIELD: "1992"})
    lib.add_album([item, later])
    api = FakeAPI()
    totals = plugin_with(api, follow_versions="no").worklist(lib, [])
    out = capsys.readouterr().out
    assert totals["I"] == 1 and api.calls == []  # not suspect, not a compilation: no request at all
    assert "[I] ABBA - Waterloo (German version)" in out and "assigned 1974" in out
    assert "https://musicbrainz.org/isrc/SEAYD7415011" in out and "SEAYD9200001" not in out
    assert "not a release date" in out
    assert lib.get_item(item.id)[fr.DATE_FIELD] == "1992"  # read-only


# --- 0.3.0 -----------------------------------------------------------------------------------------------------------
# Cases from a real library (2026-11-29, 37 compilation tracks with a later year): MusicBrainz ids as found there.

def search_rec(rid, date, title="Song", length=200000, artists=("artist",), disambiguation="", video=False):
    return {"id": rid, "title": title, "first_release_date": date, "length": length, "video": video,
            "disambiguation": disambiguation, "artist_credit": [{"artist": {"id": a}} for a in artists]}


# detection gap a: version words in the title count for "remix/edit/remaster without a link"

@pytest.mark.parametrize("title, disambiguation, unlinked", [
    ("America (2020 remastered)", "", True),  # Dusty Kid, 2020 compilation
    ("Rock Me Amadeus (The Gold mix - rough)", "", True),  # Falco, Stranger Things 4
    ("Hold the Line - Radio Edit", "", True),
    ("Song", "2007 remix", True),
    ("Mix It Up", "", False),  # a song name, no version note
    ("Remix to Ignition", "", False),
    ("Song (live)", "", False),
    ("Song (demo)", "", False),
])
def test_version_words_in_the_title_flag_unlinked_versions(title, disambiguation, unlinked):
    plugin = plugin_with(FakeAPI(recordings={"rec": {"title": title, "disambiguation": disambiguation,
                                                      "first_release_date": "2020"}}), follow_versions="all")
    expected = {fr.UNLINKED_FIELD: 1} if unlinked else {}
    assert plugin.original_fields({"mb_trackid": "rec", "title": title, fr.DATE_FIELD: "2020"}) == expected


def test_title_version_part_ignores_the_base_title():
    assert fr.title_version_part("America (2020 remastered)") == "(2020 remastered)"
    assert fr.title_version_part("Mix It Up") == ""
    assert "Radio Edit" in fr.title_version_part("Hold the Line - Radio Edit")


# detection gap b: a candidate of the same kind comes before "a version of its own"

def test_same_kind_candidate_beats_own_version_class():
    # Dusty Kid "Nemur (Walls of Guitars) (acoustic)" 2020: the identical acoustic recording 4071ed58 came out 2010
    item = Item(title="Nemur (Walls of Guitars) (acoustic)", mb_trackid="own", mb_artistid="dk", length=300.0,
                **{fr.DATE_FIELD: "2020-03-27"})
    results = [search_rec("4071ed58", "2010-11-08", title="Nemur (Walls of Guitars acoustic)", length=300000,
                          artists=("dk",)),
               search_rec("7e352d2b", "2009-04-21", title="Nemur (Walls of Guitars)", length=301000,
                          artists=("dk",))]
    found = fr.candidates(item, results)
    assert {c.id: c.label for c in found}["4071ed58"] == "Nemur (Walls of Guitars acoustic)"
    assert fr.evidence_class(item, {}, [], found, False) == "B1"
    # the electric recording (2009, ±1 s) alone is another kind of performance: no evidence for this one
    assert fr.evidence_class(item, {}, [], [c for c in found if c.id == "7e352d2b"], False) == "C"


def test_other_kind_candidate_still_gives_own_version_class():
    item = Item(title="Song (acoustic)", **{fr.DATE_FIELD: "2019"})
    assert fr.evidence_class(item, {}, [], [fr.Candidate("x", "1985", 0, "", "Song ")], False) == "C"
    assert fr.evidence_class(item, {}, [], [fr.Candidate("x", "1985", 0, "", "Song (live acoustic)")], False) == "C"
    remix = Item(title="Song", **{fr.DATE_FIELD: "2019"})
    assert fr.evidence_class(remix, {"disambiguation": "2007 remix"}, [], [], False) == "C"


# detection gap c: B1 ignores candidates whose date only comes from a Bootleg/Promotion/Pseudo-Release

def test_b1_ignores_candidates_dated_only_by_a_bootleg():
    item = Item(title="La La 69", **{fr.DATE_FIELD: "2025"})
    found = [fr.Candidate("21e57a34", "2008", 2, "")]  # Calvin Marshall, "Studio One Archives" (Bootleg)
    assert fr.evidence_class(item, {}, [], found, False) == "B1"
    assert fr.evidence_class(item, {}, [], found, False, not_for_b1={"21e57a34"}) == "B2"


def soul_jamaica_track(lib, title="La La 69", rid="own", **extra):
    item = BeetsItem(title=title, artist="Calvin Marshall", album="Soul Jamaica", mb_trackid=rid, mb_artistid="cm",
                     length=180.0, comp=True, data_source="MusicBrainz", path=b"/x.flac")
    item.update({fr.DATE_FIELD: "2025", fr.SUSPECT_FIELD: 1, **extra})
    lib.add_album([item])
    return item


def test_worklist_downgrades_a_bootleg_only_candidate(lib, capsys):
    soul_jamaica_track(lib)
    api = FakeAPI(searches={"La La 69": [search_rec("21e57a34", "2008", title="La La 69", length=178000,
                                                    artists=("cm",))]},
                  releases={"21e57a34": [release("soa", "Bootleg", "2008")]})
    totals = plugin_with(api, acoustid_mode="off").worklist(lib, [])
    assert totals["B1"] == 0 and totals["B2"] == 1
    assert "[B2]" not in capsys.readouterr().out  # weak hints only with --all
    plugin_with(api, acoustid_mode="off").worklist(lib, [], show_all=True)
    out = capsys.readouterr().out
    assert "[B2]" in out and "date only from a Bootleg/Promotion/Pseudo-Release" in out


def test_worklist_keeps_b1_for_an_official_candidate(lib, capsys):
    soul_jamaica_track(lib, title="Can't You See")
    api = FakeAPI(searches={"Can't You See": [search_rec("d6f65017", "1996-03-19", title="Can't You See",
                                                         length=179000, artists=("cm",))]},
                  releases={"d6f65017": [release("toughest", "Official", "1996-03-19")]})
    assert plugin_with(api, acoustid_mode="off").worklist(lib, [])["B1"] == 1
    assert "[B1]" in capsys.readouterr().out
    assert ("release", "d6f65017", 0) in api.calls


def test_status_checks_per_track_are_capped():
    item = Item(**{fr.DATE_FIELD: "2025"})
    found = [fr.Candidate(f"c{i}", "2000", 1, "") for i in range(8)]
    api = FakeAPI()
    doubtful, unchecked = plugin_with(api)._not_for_b1(item, {}, found)
    assert doubtful == set() and unchecked == {"c5", "c6", "c7"}
    assert len(api.calls) == fr.MAX_STATUS_CHECKS


def test_official_first_release():
    assert fr.official_first_release("2011-10-14", [release("mixtape", "Official", "2011-10-14")]) is True
    assert fr.official_first_release("2011", [release("boot", "Bootleg", "2011"),
                                              release("lp", "Official", "2022")]) is False
    assert fr.official_first_release("2011", [release("lp", "Official", "2022")]) is None  # not explained
    assert fr.official_first_release("2011", None) is None  # too many releases to tell


# AcoustID: key-free track/list_by_mbid, optional evidence (class F)

class FakeResponse:
    def __init__(self, status=200, data=None):
        self.status_code, self.data = status, data

    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


def acoustid_server(links, status=200, answer=None, fail=None, omit=()):
    """Fake AcoustID: `links` {recording id: [AcoustID track ids]}; like the real service it lists every requested
    id (unknown ones with "tracks": []), except those in `omit`; `fail`: exception to raise (timeout & co.)."""
    calls = []

    def get(url, params=None, timeout=None, headers=None):
        mbids = [value for key, value in params if key == "mbid"]
        calls.append({"url": url, "params": list(params), "timeout": timeout, "mbids": mbids})
        if fail is not None:
            raise fail
        data = answer if answer is not None else {
            "status": "ok", "mbids": [{"mbid": m, "tracks": [{"id": t} for t in links.get(m, ())]}
                                      for m in mbids if m not in omit]}
        return FakeResponse(status, data)

    get.calls = calls
    return get


# Mac Miller "Cold Feet": the 2022 recording on "I Love Life, Thank You" (2022 compilation of the 2011 mixtape) is
# the 2011 mixtape audio trimmed by 17 s - they share AcoustID 01fb091e. a61d5e4d is a 2011 bootleg recording.
COLD_FEET = "561a41f8-c04a-452c-a145-62cd9f77f0cc"
COLD_FEET_2011 = "4783238a-c783-42fa-b965-77028eff1396"
COLD_FEET_BOOTLEG = "a61d5e4d-21ad-4edb-883d-7c3491a54f12"
MAC_MILLER = "a0e8a1b1-5f8f-475a-a253-17415c17d0ff"
SHARED = "01fb091e-14a7-4b3a-b300-ff5bc5d55005"
COLD_FEET_ACOUSTIDS = {COLD_FEET: [SHARED], COLD_FEET_2011: ["dfb2c962-f485-4286-adf3-cad16abc7db6", SHARED],
                       COLD_FEET_BOOTLEG: ["dfb2c962-f485-4286-adf3-cad16abc7db6"]}


def cold_feet_api(**extra_searches):
    return FakeAPI(
        searches={"Cold Feet": [search_rec(COLD_FEET, "2022-07-22", "Cold Feet", 95000, (MAC_MILLER,)),
                                search_rec(COLD_FEET_2011, "2011-10-14", "Cold Feet", 113000, (MAC_MILLER,)),
                                search_rec(COLD_FEET_BOOTLEG, "2011", "Cold Feet", None, (MAC_MILLER,))],
                  **extra_searches},
        releases={COLD_FEET_2011: [release("mixtape", "Official", "2011-10-14"),
                                   release("reissue", "Official", "2025-07-11")],
                  COLD_FEET_BOOTLEG: [release("mac-yellow", "Bootleg", "2011")]},
        recordings={COLD_FEET: {"title": "Cold Feet", "disambiguation": "", "first_release_date": "2022-07-22"}})


def cold_feet(lib, **extra):
    item = BeetsItem(title="Cold Feet", artist="Mac Miller", album="I Love Life, Thank You", mb_trackid=COLD_FEET,
                     mb_artistid=MAC_MILLER, mb_albumid="b0893d3c-2d6b-4a12-b1fe-341f594485d5", mb_releasetrackid="rt",
                     length=96.0, comp=True, data_source="MusicBrainz", path=b"/cold-feet.mp3")
    item.update({fr.DATE_FIELD: "2022-07-22", fr.SUSPECT_FIELD: 1, **extra})
    lib.add_album([item])
    return item


def test_acoustid_client_asks_key_free_in_batches_and_caches():
    server = acoustid_server({"a": ["t1"], "b": ["t1", "t2"]})
    client = fr.AcoustIDClient(None, get=server, interval=0)
    assert client.tracks(["a", "b", "c"]) == {"a": frozenset({"t1"}), "b": frozenset({"t1", "t2"}), "c": frozenset()}
    call = server.calls[0]
    assert call["url"] == "https://api.acoustid.org/v2/track/list_by_mbid"
    assert ("format", "json") in call["params"] and ("batch", "1") in call["params"]
    assert call["mbids"] == ["a", "b", "c"] and not [k for k, _ in call["params"] if k in ("client", "meta")]
    assert call["timeout"] == fr.ACOUSTID_TIMEOUT
    client.tracks(["b", "a"])
    assert len(server.calls) == 1  # cached for the run
    client.tracks([f"m{i}" for i in range(12)])
    assert [len(c["mbids"]) for c in server.calls[1:]] == [10, 2]  # batches of ACOUSTID_BATCH


def test_acoustid_client_waits_a_second_between_requests(monkeypatch):
    now, sleeps = [100.0], []
    monkeypatch.setattr(fr.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(fr.time, "sleep", lambda s: sleeps.append(s) or now.__setitem__(0, now[0] + s))
    client = fr.AcoustIDClient(None, get=acoustid_server({}))
    client.tracks(["a"])
    now[0] += 0.25
    client.tracks(["b"])
    assert sleeps == [pytest.approx(0.75)]


class ListLog:
    def __init__(self):
        self.warnings = []

    def warning(self, *args):
        self.warnings.append(args)


@pytest.mark.parametrize("server", [
    acoustid_server({}, fail=OSError("timed out")),
    acoustid_server({}, status=429, answer={"status": "error", "error": {"message": "rate limit"}}),
    acoustid_server({}, status=503, answer={}),
    acoustid_server({}, answer=ValueError("not JSON")),
    acoustid_server({}, answer={"status": "error", "error": {"code": 3}}),
    acoustid_server({}, answer={"status": "ok", "mbids": "nonsense"}),
], ids=["timeout", "429", "503", "no-json", "error", "unexpected"])
def test_acoustid_failures_are_unknown_not_empty(server):
    log = ListLog()
    client = fr.AcoustIDClient(log, get=server, interval=0)
    assert client.tracks(["a"]) is None
    assert client.tracks(["b"]) is None and client.tracks(["c"]) is None
    assert client.tracks(["d"]) is None
    assert len(server.calls) == fr.ACOUSTID_MAX_FAILURES  # then the run goes on without AcoustID
    assert len(log.warnings) == 1  # warned once


def test_worklist_shows_shared_acoustid_as_class_f(lib, capsys):
    cold_feet(lib)
    server = acoustid_server(COLD_FEET_ACOUSTIDS)
    totals = plugin_with(cold_feet_api(), acoustid=server).worklist(lib, [])
    out = capsys.readouterr().out
    assert totals["F"] == 1 and totals["failed"] == 0
    assert f"same AcoustID: 2011-10-14  https://musicbrainz.org/recording/{COLD_FEET_2011}  (length ±17 s)" in out
    assert f"https://acoustid.org/track/{SHARED}" in out
    assert '"edit of"' in out  # 17 s shorter: a link, not a merge
    assert COLD_FEET_BOOTLEG not in out.split("same AcoustID")[1]  # shares an AcoustID with the 2011 one, not ours
    assert len(server.calls) == 1 and set(server.calls[0]["mbids"]) == {COLD_FEET, COLD_FEET_2011, COLD_FEET_BOOTLEG}
    assert fr.ORIG_DATE_FIELD not in lib.items().get().keys()  # list mode: read-only


def test_worklist_without_acoustid_stays_as_before(lib):
    cold_feet(lib)
    totals = plugin_with(cold_feet_api(), acoustid_mode="off").worklist(lib, [])  # no_acoustid fails on a request
    assert totals["F"] == 0 and totals["B2"] == 1  # the 2011 bootleg, length unknown


def test_worklist_with_acoustid_down_is_not_a_failed_check(lib):
    cold_feet(lib)
    server = acoustid_server({}, fail=OSError("timed out"))
    totals = plugin_with(cold_feet_api(), acoustid=server).worklist(lib, [])
    assert totals["F"] == 0 and totals["B2"] == 1 and totals["failed"] == 0


def test_shared_acoustid_with_big_length_difference_is_found():
    # Mac Miller "Willie Dynamite": 31 s shorter than the 2011 recording - no length rule sees it, AcoustID does
    item = Item(title="Willie Dynamite", mb_trackid="own", mb_artistid="mm", length=150.0, **{fr.DATE_FIELD: "2022"})
    results = [search_rec("e5161e8f", "2011-10-14", "Willie Dynamite", 181000, ("mm",))]
    assert fr.candidates(item, results) == []
    plugin = plugin_with(acoustid=acoustid_server({"own": ["58f3eeea"], "e5161e8f": ["58f3eeea"]}))
    hits = plugin._acoustid_evidence(item, results)
    assert [(c.id, c.diff, shared) for c, shared in hits] == [("e5161e8f", 31, ["58f3eeea"])]
    assert fr.evidence_class(item, {}, [], [], False, (), hits) == "F"


def test_acoustid_mode_values():
    plugin = plugin_with()
    for value, mode in [("list", "list"), ("adopt", "adopt"), ("off", "off"), (False, "off"), ("no", "off"),
                        (True, "list"), ("ADOPT", "adopt"), ("whatever", "list")]:
        plugin.config["acoustid"] = value
        assert plugin.acoustid_mode() == mode, value


def test_acoustid_answer_missing_a_requested_recording_is_malformed():
    client = fr.AcoustIDClient(ListLog(), get=acoustid_server({"a": ["t"]}, omit={"b"}), interval=0)
    assert client.tracks(["a", "b"]) is None  # unknown - never "b has no AcoustID"
    assert client.failures == 1


def test_recorded_real_acoustid_answer():
    # tests/fixtures/acoustid_list_by_mbid.json: the live answer of 2026-11-29 for the two Mac Miller "Cold Feet"
    # recordings plus a made-up id (AcoustID lists it with "tracks": [])
    import json
    import pathlib

    answer = json.loads((pathlib.Path(__file__).parent / "fixtures" / "acoustid_list_by_mbid.json").read_text("utf-8"))
    unknown = "00000000-0000-4000-8000-000000000000"
    client = fr.AcoustIDClient(None, get=lambda url, **kwargs: FakeResponse(200, answer), interval=0)
    tracks = client.tracks([COLD_FEET, COLD_FEET_2011, unknown])
    assert tracks[COLD_FEET] == {SHARED} and len(tracks[COLD_FEET_2011]) == 2 and tracks[unknown] == frozenset()
    assert tracks[COLD_FEET] & tracks[COLD_FEET_2011] == {SHARED}


# opt-in adoption (acoustid: adopt): two independent signals, Official release, same length, all candidates agree
#
# The Heptones "Young, Gifted and Black" on "Soul Jamaica" (2025): the 1995 recording on "Sea of Love" (Official) is
# 3 s shorter and shares AcoustID fda9c998 - the one research case where adoption is right.
HEPTONES_2025 = "be10ff3c-83ec-468a-bd10-52f689974aa1"
HEPTONES_1995 = "044b56fb-1465-4866-82b3-1f431eed6b34"
HEPTONES_NODATE = "5f39669b-6029-462a-82a6-c6d401d3029d"
HEPTONES = "01bdd90c-59b7-4e18-8934-7db4ac00d094"
HEPTONES_FP = "fda9c998-656b-4874-9cf7-6fd86b201cc6"
HEPTONES_ACOUSTIDS = {HEPTONES_2025: [HEPTONES_FP], HEPTONES_1995: [HEPTONES_FP]}
YGB = "Young, Gifted and Black"
ADOPTED = {fr.ORIG_DATE_FIELD: "1995", fr.ORIG_ID_FIELD: HEPTONES_1995, fr.ORIG_SOURCE_FIELD: "acoustid"}
CHECKED = {fr.CHECKED_FIELD: fr.CHECKED_REASON}  # v0.5.0: the complete search found nothing earlier


def heptones_1995_rec():
    return search_rec(HEPTONES_1995, "1995", "Young, Gifted, and Black", 151000, (HEPTONES,))


def heptones_api(search=True):
    return FakeAPI(
        searches={YGB: [search_rec(HEPTONES_2025, "2025", YGB, 154000, (HEPTONES,)),
                        *([heptones_1995_rec()] if search else []),
                        search_rec(HEPTONES_NODATE, None, "Young Gifted And Black", None, (HEPTONES,))]},
        releases={HEPTONES_1995: [release("sea-of-love", "Official", "1995")]},
        recordings={HEPTONES_2025: {"title": YGB, "disambiguation": "", "first_release_date": "2025"},
                    HEPTONES_1995: heptones_1995_rec()})


def adopt_item(**extra):
    values = {"title": YGB, "artist": "The Heptones", "mb_trackid": HEPTONES_2025, "mb_artistid": HEPTONES,
              "length": 154.0, fr.DATE_FIELD: "2025", fr.SUSPECT_FIELD: 1}
    values.update(extra)
    return Item(values)


def acoustids(**links):
    return {k: frozenset(v) for k, v in links.items()}


def always(answer):
    return lambda rid, date: answer


def own_and(*recs, item=None, **links):
    """adoption_choice for a track 'own' (2025, 200 s) and the given recordings."""
    item = item or adopt_item(mb_trackid="own", title="Song", length=200.0)
    return fr.adoption_choice(item, {}, list(recs), acoustids(own=["t"], **links), always(True))


def test_adoption_takes_the_official_recording_with_the_same_audio_and_length():
    pool = fr.adoption_pool(adopt_item(), heptones_api().searches[YGB])
    assert [r["id"] for r in pool] == [HEPTONES_1995]  # own recording and the undated one left out
    choice = fr.adoption_choice(adopt_item(), {}, pool, acoustids(**HEPTONES_ACOUSTIDS),
                                lambda rid, date: {HEPTONES_1995: True}[rid])
    assert choice == ("adopt", HEPTONES_1995, "1995")


def test_trimmed_rerelease_stays_list_only():
    # Mac Miller "Cold Feet": the same audio (shared AcoustID), but 17 s shorter - class F, never adopted
    item = adopt_item(title="Cold Feet", mb_trackid=COLD_FEET, mb_artistid=MAC_MILLER, length=96.0,
                      **{fr.DATE_FIELD: "2022-07-22"})
    pool = fr.adoption_pool(item, cold_feet_api().searches["Cold Feet"])
    verdict, _, _ = fr.adoption_choice(item, {}, pool, acoustids(**COLD_FEET_ACOUSTIDS), always(True))
    assert verdict == "no"
    plugin = plugin_with(cold_feet_api(), acoustid=acoustid_server(COLD_FEET_ACOUSTIDS), acoustid_mode="adopt")
    assert plugin.original_fields(item) == {}


def test_rerecording_without_version_words_but_another_length_is_not_adopted():
    # a single mis-submitted fingerprint links a same-artist re-recording: same title, no version words, 12 s longer
    rerecording = search_rec("rerec", "1984", "Song", 212000, ("artist",))
    assert own_and(rerecording, rerec=["t"])[0] == "no"
    assert own_and(search_rec("unknown-length", "1984", "Song", None, ("artist",)), **{"unknown-length": ["t"]})[0] \
        == "no"


@pytest.mark.parametrize("disambiguation", ["1962 recording", "recorded 1975", "new recording", "studio version",
                                            "remake", "with orchestra", "mono"])
def test_rerecording_disambiguation_is_not_adopted(disambiguation):
    other = search_rec("other", "1962", "Song", 200000, ("artist",), disambiguation=disambiguation)
    assert own_and(other, other=["t"])[0] == "no"
    plain = search_rec("plain", "1962", "Song", 200000, ("artist",))
    assert own_and(other, plain, other=["t"], plain=["t"])[0] == "no"  # conflicting evidence
    assert own_and(other, plain, plain=["t"]) == ("adopt", "plain", "1962")


def test_disambiguations_must_be_the_same():
    item = adopt_item(mb_trackid="own", title="Song", length=200.0)
    rec = search_rec("old", "1990", "Song", 200000, ("artist",), disambiguation="Album Version")
    links = acoustids(own=["t"], old=["t"])
    assert fr.adoption_choice(item, {"disambiguation": "album version"}, [rec], links, always(True))[0] == "adopt"
    assert fr.adoption_choice(item, {"disambiguation": ""}, [rec], links, always(True))[0] == "no"


def test_adoption_needs_a_shared_acoustid_and_an_acoustid_of_its_own():
    old = search_rec("old", "2011", "Song", 200000, ("artist",))
    item = adopt_item(mb_trackid="own", title="Song", length=200.0)
    assert fr.adoption_choice(item, {}, [old], acoustids(own=["x"], old=["y"]), always(True))[0] == "no"
    assert fr.adoption_choice(item, {}, [old], acoustids(own=[], old=["y"]), always(True))[0] == "no"
    assert own_and(old, old=["t"]) == ("adopt", "old", "2011")


def test_disagreeing_candidates_are_only_listed():
    a = search_rec("a", "2009-05", "Song", 200000, ("artist",))
    b = search_rec("b", "2011-10-14", "Song", 201000, ("artist",))
    assert own_and(a, b, a=["t"], b=["t"])[0] == "no"
    a["first_release_date"] = "2011"  # the same year with different precision: only the year is adopted
    assert own_and(a, b, a=["t"], b=["t"]) == ("adopt", "b", "2011")


@pytest.mark.parametrize("date, verdict, adopted", [
    ("1994", "no", None),  # an earlier year: conflicting evidence
    ("1995", "adopt", "1995"),  # the same year, maybe earlier in it: only the year is certain
    ("1995-12-31", "adopt", "1995-06-01"), ("2000", "adopt", "1995-06-01"),  # later: no matter
])
def test_an_earlier_bootleg_sharing_the_acoustid_is_conflicting_evidence(date, verdict, adopted):
    official = search_rec("lp", "1995-06-01", "Song", 200000, ("artist",))
    bootleg = search_rec("boot", date, "Song", 200000, ("artist",))
    status = {"lp": True, "boot": False}
    item = adopt_item(mb_trackid="own", title="Song", length=200.0)
    choice = fr.adoption_choice(item, {}, [official, bootleg], acoustids(own=["t"], lp=["t"], boot=["t"]),
                                lambda rid, d: status[rid])
    assert choice[0] == verdict and (choice[2] if verdict == "adopt" else None) == adopted


def test_an_earlier_recording_of_another_length_sharing_the_acoustid_is_conflicting_evidence():
    official = search_rec("lp", "1995", "Song", 200000, ("artist",))
    trimmed = search_rec("trim", "1990", "Song", 170000, ("artist",))
    assert own_and(official, trimmed, lp=["t"], trim=["t"])[0] == "no"
    assert own_and(official, trimmed, lp=["t"]) == ("adopt", "lp", "1995")


@pytest.mark.parametrize("disambiguation", ["live", "demo", "acoustic", "instrumental", "re-recording",
                                            "2011 remaster", "radio edit", "single version", "Taylor's Version"])
def test_other_version_words_never_adopt(disambiguation):
    other = search_rec("other", "2011", "Song", 200000, ("artist",), disambiguation=disambiguation)
    plain = search_rec("plain", "2011", "Song", 200000, ("artist",))
    # sharing an AcoustID with another version is conflicting evidence: not even the plain one is adopted
    assert own_and(other, plain, other=["t"], plain=["t"])[0] == "no"
    assert own_and(other, plain, plain=["t"]) == ("adopt", "plain", "2011")


def test_same_version_words_may_adopt():
    item = adopt_item(mb_trackid="own", title="Nemur (Walls of Guitars) (acoustic)", mb_artistid="dk", length=300.0)
    pool = fr.adoption_pool(item, [search_rec("4071ed58", "2010-11-08", "Nemur (Walls of Guitars acoustic)", 300000,
                                              ("dk",)),
                                   search_rec("7e352d2b", "2009-04-21", "Nemur (Walls of Guitars)", 301000, ("dk",))])
    assert [r["id"] for r in pool] == ["4071ed58"]  # the whole title counts
    assert fr.adoption_choice(item, {}, pool, acoustids(own=["t"], **{"4071ed58": ["t"]}), always(True)) == (
        "adopt", "4071ed58", "2010-11-08")


@pytest.mark.parametrize("status, verdict", [(False, "no"), (None, "unknown")])
def test_adoption_needs_an_official_release(status, verdict):
    old = search_rec("old", "2011", "Song", 200000, ("artist",))
    item = adopt_item(mb_trackid="own", title="Song", length=200.0)
    assert fr.adoption_choice(item, {}, [old], acoustids(own=["t"], old=["t"]), always(status))[0] == verdict


@pytest.mark.parametrize("rec", [
    search_rec("same-year", "2025-01", YGB, 154000, (HEPTONES,)),  # not a year earlier
    search_rec("feat", "1995", YGB, 154000, (HEPTONES, "guest")),  # other artists
    search_rec("other-artist", "1995", YGB, 154000, ("someone",)),
    search_rec("other-title", "1995", f"{YGB} (Part II)", 154000, (HEPTONES,)),
    search_rec("live-title", "1995", f"{YGB} (live)", 154000, (HEPTONES,)),
    search_rec("video", "1995", YGB, 154000, (HEPTONES,), video=True),
    search_rec("nodate", "", YGB, 154000, (HEPTONES,)),
])
def test_adoption_pool_needs_same_artists_same_title_and_an_earlier_year(rec):
    assert fr.adoption_pool(adopt_item(), [rec]) == []


def test_gladiators_rerecording_trap_is_not_adopted():
    # The Gladiators "Fling It Gimme" (Soul Jamaica 2025): the 1984 "Serious Thing" recording is the Nighthawk
    # re-recording (length ±1 s - B1 in the work list). It shares an AcoustID with a 2022 Nighthawk best-of, not
    # with the Soul Jamaica recording: nothing to adopt.
    item = Item(title="Fling It Gimme", mb_trackid="soul", mb_artistid="gladiators", length=170.0,
                **{fr.DATE_FIELD: "2025", fr.SUSPECT_FIELD: 1})
    pool = fr.adoption_pool(item, [search_rec("4e6d27ce", "1984", "Fling It Gimme", 171000, ("gladiators",)),
                                   search_rec("23323fa9", "2006", "Fling It Gimme", 167000, ("gladiators",))])
    assert len(pool) == 2
    links = acoustids(soul=["soul-fp"], **{"4e6d27ce": ["nighthawk-fp"], "23323fa9": ["other-fp"]})
    assert fr.adoption_choice(item, {}, pool, links, always(True))[0] == "no"


def test_versions_of_their_own_are_never_adopted():
    assert fr.own_is_version(Item(title="America (2020 remastered)"), {})
    assert fr.own_is_version(Item(title="Song"), {"disambiguation": "2007 remix"})
    assert not fr.own_is_version(Item(title="Cold Feet"), {"title": "Cold Feet", "disambiguation": ""})
    plugin = plugin_with(FakeAPI(recordings={"own": {"title": "America (2020 remastered)"}}),
                         acoustid_mode="adopt", follow_versions="no")
    item = adopt_item(mb_trackid="own", title="America (2020 remastered)")
    assert plugin.acoustid_fields(item) == {}  # no search, no AcoustID request (no_acoustid would fail)


# "Original Mix" / "Original Version" are the plain version, never a remix

def test_original_mix_is_no_version():
    assert not fr.own_is_version(Item(title="Klin (Original Mix)"), {"title": "Klin (Original Mix)"})
    assert fr.own_is_version(Item(title="Klin (Dub Mix)"), {})
    plugin = plugin_with(FakeAPI(recordings={"rec": {"title": "Klin (Original Mix)", "first_release_date": "2020"}}),
                         follow_versions="all")
    assert plugin.original_fields({"mb_trackid": "rec", "title": "Klin (Original Mix)", fr.DATE_FIELD: "2020"}) == {}
    item = Item(title="Klin (Original Version)", **{fr.DATE_FIELD: "2020"})
    assert fr.evidence_class(item, {}, [], [fr.Candidate("x", "2009", 1, "", "Klin ")], False) == "B1"  # not C


def test_status_checks_skip_candidates_of_another_kind():
    # an acoustic track: the electric candidates are no B1 anyway - no release browse is spent on them
    item = Item(title="Nemur (acoustic)", **{fr.DATE_FIELD: "2020"})
    found = [fr.Candidate(f"electric{i}", "2009", 1, "", "Nemur ") for i in range(6)]
    found.append(fr.Candidate("acoustic", "2010", 0, "", "Nemur (acoustic) "))
    api = FakeAPI()
    doubtful, unchecked = plugin_with(api)._not_for_b1(item, {}, found)
    assert api.calls == [("release", "acoustic", 0)] and unchecked == set()


@pytest.mark.parametrize("mode", ["list", "off"])
def test_without_adopt_nothing_is_adopted_and_acoustid_not_asked(mode):
    plugin = plugin_with(heptones_api(), acoustid_mode=mode, follow_versions="no")
    assert plugin.original_fields(adopt_item()) == {}
    assert not [c for c in plugin._api.calls if c[0] == "search"]


def test_only_suspect_tracks_are_adopted():
    plugin = plugin_with(heptones_api(), acoustid_mode="adopt", follow_versions="no")
    assert plugin.original_fields(adopt_item(**{fr.SUSPECT_FIELD: None})) == {}
    assert plugin._api.calls == []


def test_original_fields_adopt_marks_the_source():
    server = acoustid_server(HEPTONES_ACOUSTIDS)
    plugin = plugin_with(heptones_api(), acoustid=server, acoustid_mode="adopt", follow_versions="all")
    assert plugin.original_fields(adopt_item()) == ADOPTED


def test_a_musicbrainz_link_comes_before_acoustid():
    api = heptones_api()
    api.recordings[HEPTONES_2025] = {"first_release_date": "2025", "recording_relations": [rel("edit", "src")]}
    api.recordings["src"] = {"first_release_date": "1970"}
    plugin = plugin_with(api, acoustid_mode="adopt", follow_versions="all")
    assert plugin.original_fields(adopt_item()) == {fr.ORIG_DATE_FIELD: "1970", fr.ORIG_ID_FIELD: "src"}


@pytest.mark.parametrize("server", [acoustid_server({}, fail=OSError("timed out")),
                                    acoustid_server({}, status=429, answer={"status": "error"}),
                                    acoustid_server(HEPTONES_ACOUSTIDS, omit={HEPTONES_1995})],
                         ids=["timeout", "429", "incomplete"])
def test_acoustid_down_while_adopting_is_unknown(server):
    plugin = plugin_with(heptones_api(), acoustid=server, acoustid_mode="adopt", follow_versions="no")
    with pytest.raises(fr.AdoptionUnknown):
        plugin.original_fields(adopt_item())


def test_no_musicbrainz_requests_once_acoustid_gave_up():
    api = heptones_api()
    plugin = plugin_with(api, acoustid=acoustid_server({}, fail=OSError("down")), acoustid_mode="adopt",
                         follow_versions="no")
    plugin._acoustid.failures = fr.ACOUSTID_MAX_FAILURES
    with pytest.raises(fr.AdoptionUnknown):
        plugin.original_fields(adopt_item())
    assert api.calls == []


def test_too_many_candidates_are_not_decided():
    api = heptones_api()
    api.searches[YGB] += [search_rec(f"r{i}", "1990", YGB, 154000, (HEPTONES,)) for i in range(fr.ACOUSTID_MAX_POOL)]
    plugin = plugin_with(api, acoustid_mode="adopt", follow_versions="no")
    with pytest.raises(fr.AdoptionUnknown):
        plugin.original_fields(adopt_item())


def test_unexpected_error_in_the_adoption_is_unknown(monkeypatch):
    monkeypatch.setattr(fr, "adoption_choice", lambda *a: 1 / 0)
    plugin = plugin_with(heptones_api(), acoustid=acoustid_server(HEPTONES_ACOUSTIDS), acoustid_mode="adopt",
                         follow_versions="no")
    with pytest.raises(fr.AdoptionUnknown):
        plugin.original_fields(adopt_item())


def test_failed_searches_are_cached_and_not_waited_for(monkeypatch):
    monkeypatch.setattr(fr.time, "sleep", lambda s: pytest.fail("extra waiting"))

    class SearchDown(FakeAPI):
        def search(self, entity, filters, limit=None, offset=0):
            self.calls.append(("search", filters.get("recording")))
            raise OSError("503")

    api = SearchDown()
    plugin = plugin_with(api)
    assert plugin._search(adopt_item()) is None
    with pytest.raises(fr.LookupFailed):
        plugin._search(adopt_item(), strict=True)
    assert api.calls == [("search", YGB)]  # asked once in this run


def test_a_stored_source_the_search_missed_is_looked_up_directly():
    api = heptones_api(search=False)  # the search does not return the 1995 recording this time
    plugin = plugin_with(api, acoustid=acoustid_server(HEPTONES_ACOUSTIDS), acoustid_mode="adopt",
                         follow_versions="no")
    assert plugin.original_fields(adopt_item(**ADOPTED)) == ADOPTED  # no flip-flop
    assert ("recording", HEPTONES_1995) in api.calls
    assert plugin_with(heptones_api(search=False), acoustid=acoustid_server(HEPTONES_ACOUSTIDS),
                       acoustid_mode="adopt", follow_versions="no").original_fields(adopt_item()) == CHECKED


def test_an_adopted_date_must_be_a_calendar_year_earlier():
    values = {fr.DATE_FIELD: "2011-12", **ADOPTED, fr.ORIG_DATE_FIELD: "2011-03"}
    assert fr.drop_invalid_original(values) and values[fr.ORIG_SOURCE_FIELD] is None
    linked = {fr.DATE_FIELD: "2011-12", fr.ORIG_DATE_FIELD: "2011-03", fr.ORIG_ID_FIELD: "src"}
    assert not fr.drop_invalid_original(linked)  # a remix source may be from the same year
    assert fr.original_allowed("2011-12", "2010", "acoustid") and not fr.original_allowed("2011-12", "2011-03",
                                                                                          "acoustid")


# adoption in `beet firstreleasedate` (fill)

def heptones(lib, **extra):
    item = BeetsItem(title=YGB, artist="The Heptones", album="Soul Jamaica", mb_trackid=HEPTONES_2025,
                     mb_artistid=HEPTONES, mb_albumid="soul-jamaica", mb_releasetrackid="rt", length=154.0, comp=True,
                     data_source="MusicBrainz", path=b"/ygb.flac")
    item.update({fr.DATE_FIELD: "2025", fr.SUSPECT_FIELD: 1, **extra})
    lib.add_album([item])
    return item


def heptones_release(date="2025"):
    track = TrackInfo(title=YGB, track_id=HEPTONES_2025, release_track_id="rt", **{fr.DATE_FIELD: date})
    info = AlbumInfo(tracks=[track], album_id="soul-jamaica", va=True, albumtypes=["compilation"], year=2025,
                     original_year=2025, data_source="MusicBrainz")
    fr.check_album(info)  # albuminfo_received
    return info


@pytest.fixture
def heptones_file(lib, tmp_path, monkeypatch):
    def make(date="2025", **extra):
        item = heptones(lib, path=os.fsencode(str(wav(tmp_path / "ygb.wav"))), **extra)
        item.write()
        monkeypatch.setattr(fr.metadata_plugins, "album_for_id", lambda *a: heptones_release(date))
        return item
    return make


def adopting(api=None, links=HEPTONES_ACOUSTIDS, **config):
    return plugin_with(api or heptones_api(), acoustid=acoustid_server(links), acoustid_mode="adopt", **config)


def test_fill_adopts_writes_the_tag_and_a_second_run_changes_nothing(lib, heptones_file, capsys):
    item = heptones_file()
    totals = adopting().fill(lib, [], pretend=False)
    assert totals["changed"] == 1 and totals["adopted"] == 1 and totals["suspect"] == 1
    assert "(original 1995 adopted via AcoustID)" in capsys.readouterr().out
    stored = lib.get_item(item.id)
    assert stored[fr.DATE_FIELD] == "2025"  # MusicBrainz' own value stays
    assert {f: stored.get(f) for f in ADOPTED} == ADOPTED
    assert file_tags(stored) == ("2025", "1995")
    totals = adopting().fill(lib, [], pretend=False)
    assert totals["changed"] == 0 and totals["adopted"] == 1


def test_fill_pretend_adopts_nothing(lib, heptones_file):
    item = heptones_file()
    adopting().fill(lib, [], pretend=True)
    assert fr.ORIG_DATE_FIELD not in lib.get_item(item.id).keys()


@pytest.mark.parametrize("server", [acoustid_server({}, fail=OSError("timed out")),
                                    acoustid_server({}, status=429, answer={"status": "error"}),
                                    acoustid_server({}, status=503, answer={})], ids=["timeout", "429", "503"])
def test_fill_keeps_an_adopted_date_when_acoustid_is_down(lib, heptones_file, server):
    item = heptones_file(**ADOPTED)
    item.write()
    totals = plugin_with(heptones_api(), acoustid=server, acoustid_mode="adopt").fill(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert totals["changed"] == 0 and totals["lookup_failed"] == 1
    assert {f: stored.get(f) for f in ADOPTED} == ADOPTED
    assert file_tags(stored) == ("2025", "1995") and fr.PENDING_FIELD not in stored.keys()


def test_fill_keeps_an_adopted_date_when_the_search_fails(lib, heptones_file):
    item = heptones_file(**ADOPTED)

    totals = plugin_with(FakeAPI(search_fails=True), acoustid_mode="adopt").fill(lib, [], pretend=False)
    assert totals["lookup_failed"] == 1 and lib.get_item(item.id)[fr.ORIG_SOURCE_FIELD] == "acoustid"


def test_fill_goes_on_after_an_unexpected_error_in_the_adoption(lib, heptones_file, monkeypatch):
    item = heptones_file(**ADOPTED)
    monkeypatch.setattr(fr, "adoption_choice", lambda *a: 1 / 0)
    totals = adopting().fill(lib, [], pretend=False)
    assert totals["lookup_failed"] == 1 and totals["tracks"] == 1
    assert lib.get_item(item.id)[fr.ORIG_SOURCE_FIELD] == "acoustid"


def test_acoustid_failure_keeps_only_adopted_values_not_relationship_ones(lib, heptones_file):
    # MusicBrainz answered "no relationship" (any more): a stored remix source goes even though AcoustID is down
    item = heptones_file(**{fr.ORIG_DATE_FIELD: "1970", fr.ORIG_ID_FIELD: "src", fr.UNLINKED_FIELD: 1})
    totals = plugin_with(heptones_api(), acoustid=acoustid_server({}, fail=OSError("down")), acoustid_mode="adopt",
                         follow_versions="all").fill(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert totals["lookup_failed"] == 1
    assert not any(f in stored.keys() for f in fr.ORIG_FIELDS)


def test_fill_drops_an_adopted_date_that_is_no_longer_backed(lib, heptones_file):
    item = heptones_file(**ADOPTED)
    item.write()
    totals = adopting(links={HEPTONES_2025: [HEPTONES_FP], HEPTONES_1995: ["other"]}).fill(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert totals["changed"] == 1 and not any(f in stored.keys() for f in ADOPTED)
    assert file_tags(stored) == ("2025", None)


@pytest.mark.parametrize("mode", ["list", "off"])
def test_turning_adopt_off_removes_adopted_dates_on_the_next_refresh(lib, heptones_file, mode):
    item = heptones_file(**ADOPTED)
    plugin_with(heptones_api(), acoustid_mode=mode).fill(lib, [], pretend=False)  # no AcoustID request
    assert not any(f in lib.get_item(item.id).keys() for f in ADOPTED)


def test_merged_at_musicbrainz_replaces_the_adopted_date(lib, heptones_file):
    # after the merge the recording's own date is 1995: not suspect, nothing adopted, the guard drops the old value
    item = heptones_file(date="1995", **ADOPTED)
    totals = adopting().fill(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert totals["changed"] == 1 and stored[fr.DATE_FIELD] == "1995"
    assert fr.SUSPECT_FIELD not in stored.keys() and not any(f in stored.keys() for f in ADOPTED)


@pytest.mark.parametrize("date", ["1995-05", "1995-12-31"])
def test_kept_adopted_date_still_has_to_be_a_year_earlier(lib, heptones_file, date):
    # AcoustID down, but MusicBrainz now dates the recording in 1995 itself: the kept "1995" is not a year earlier
    item = heptones_file(date=date, **ADOPTED)
    plugin_with(heptones_api(), acoustid=acoustid_server({}, fail=OSError("down")),
                acoustid_mode="adopt").fill(lib, [], pretend=False)
    assert not any(f in lib.get_item(item.id).keys() for f in ADOPTED)


def test_worklist_lists_adopted_tracks_without_searching(lib, capsys):
    heptones(lib, **ADOPTED)
    api = FakeAPI()
    totals = plugin_with(api, acoustid_mode="adopt", follow_versions="no").worklist(lib, [])
    out = capsys.readouterr().out
    assert totals["FA"] == 1 and api.calls == [("recording", HEPTONES_2025)]  # only the class M check
    assert f"[FA] The Heptones - {YGB}" in out and "adopted via AcoustID - merge/link at MusicBrainz" in out
    assert f"adopted: 1995  https://musicbrainz.org/recording/{HEPTONES_1995}" in out
    assert "–" not in out


def test_remove_clears_the_source_marker(lib, heptones_file):
    item = heptones_file(**ADOPTED)
    item.write()
    totals = plugin_with().remove(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert totals["fields_removed"] == 1
    assert not any(f in stored.keys() for f in (*fr.STORED_FIELDS, fr.ORIG_SOURCE_FIELD))
    assert file_tags(stored) == (None, None)


def test_remove_cleans_the_database_even_when_the_file_is_missing(lib, tmp_path, capsys):
    item = heptones(lib, path=os.fsencode(str(tmp_path / "gone.flac")), **ADOPTED)
    totals = plugin_with().remove(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert totals["errors"] == 1 and totals["fields_removed"] == 1
    assert not any(f in stored.keys() for f in fr.STORED_FIELDS)
    assert fr.pending_tags(stored) == {fr.DATE_FIELD, fr.ORIG_DATE_FIELD}  # deleted on the next successful write
    assert "tags pending (file not readable)" in capsys.readouterr().out


# adoption on import, re-import and mbsync

def test_import_adopts_for_a_suspect_track():
    plugin = adopting()
    item = BeetsItem(title=YGB, mb_trackid=HEPTONES_2025, mb_artistid=HEPTONES, length=154.0, comp=True,
                     data_source="MusicBrainz")
    plugin.imported(None, Task([item], [TrackInfo(title=YGB, **{fr.DATE_FIELD: "2025", fr.SUSPECT_FIELD: 1})]))
    assert {f: item.get(f) for f in ADOPTED} == ADOPTED


def test_import_with_acoustid_down_keeps_what_is_stored():
    plugin = plugin_with(heptones_api(), acoustid=acoustid_server({}, fail=OSError("down")), acoustid_mode="adopt")
    item = BeetsItem(title=YGB, mb_trackid=HEPTONES_2025, mb_artistid=HEPTONES, length=154.0, comp=True,
                     data_source="MusicBrainz", **ADOPTED)
    plugin.imported(None, Task([item], [TrackInfo(title=YGB, **{fr.DATE_FIELD: "2025", fr.SUSPECT_FIELD: 1})]))
    assert {f: item.get(f) for f in ADOPTED} == ADOPTED and fr.PENDING_FIELD not in item.keys()


def adopted_library_track(lib, tmp_path):
    item, folder = library_track(lib, tmp_path)  # "oldrec": date 1999 suspect, original 1990 from "src"
    item[fr.ORIG_SOURCE_FIELD] = "acoustid"
    item.store()
    return item, folder


def reimport_api():
    song = {"title": "Song", "first_release_date": "2000"}
    return FakeAPI(searches={"Song": [search_rec("cand", "1985-02", "Song", 100, ("a",))]},
                   releases={"cand": [release("lp", "Official", "1985-02")]},
                   recordings={"newrec": song, "oldrec": song})


@pytest.mark.parametrize("links, expected, tag", [
    ({"newrec": ["fp"], "cand": ["fp"]}, ("1985-02", "cand", "acoustid"), "1985-02"),  # adopted afresh
    ({"newrec": ["fp"], "cand": ["other"]}, (None, None, None), None),  # no longer backed: removed
], ids=["adopted", "removed"])
def test_reimport_recomputes_adopted_dates(lib, tmp_path, run_import, links, expected, tag):
    _, folder = adopted_library_track(lib, tmp_path)
    plugin_with(reimport_api(), acoustid=acoustid_server(links), acoustid_mode="adopt", follow_versions="no")
    new = run_import(release_info("2000"), paths=[folder])
    assert len(lib.items()) == 1 and new.get(fr.DATE_FIELD) == "2000" and int(new[fr.SUSPECT_FIELD]) == 1
    assert (new.get(fr.ORIG_DATE_FIELD), new.get(fr.ORIG_ID_FIELD), new.get(fr.ORIG_SOURCE_FIELD)) == expected
    assert file_tags(new) == ("2000", tag)


def reimport_down(kind):
    """A plugin whose AcoustID ("acoustid") or MusicBrainz ("musicbrainz") is not reachable during a re-import."""
    if kind == "acoustid":
        return plugin_with(reimport_api(), acoustid=acoustid_server({}, fail=OSError("down")), acoustid_mode="adopt",
                           follow_versions="no")
    return plugin_with(FailingAPI(fail=["get_recording"]), acoustid_mode="adopt", follow_versions="all")


@pytest.mark.parametrize("mode", ["import -L", "same path again"])
@pytest.mark.parametrize("down", ["acoustid", "musicbrainz"])
def test_reimport_onto_another_recording_drops_an_adopted_date_when_it_cannot_decide(lib, tmp_path, run_import,
                                                                                      mode, down):
    # review: the old adopted date (for "oldrec") stayed on the newly matched recording "newrec"
    _, folder = adopted_library_track(lib, tmp_path)
    reimport_down(down)
    info = release_info("2000")
    new = run_import(info, query=[]) if mode == "import -L" else run_import(info, paths=[folder])
    assert new.mb_trackid == "newrec"
    assert not any(new.get(f) for f in fr.ORIG_LINK_FIELDS)
    assert file_tags(new) == ("2000", None)


@pytest.mark.parametrize("down", ["acoustid", "musicbrainz"])
def test_reimport_of_the_same_recording_keeps_an_adopted_date_when_it_cannot_decide(lib, tmp_path, run_import, down):
    _, folder = adopted_library_track(lib, tmp_path)
    reimport_down(down)
    info = release_info("2000")
    info.tracks[0].track_id = "oldrec"
    new = run_import(info, paths=[folder])
    assert new.mb_trackid == "oldrec"
    assert (new.get(fr.ORIG_DATE_FIELD), new.get(fr.ORIG_ID_FIELD), new.get(fr.ORIG_SOURCE_FIELD)) == (
        "1990", "src", "acoustid")
    assert file_tags(new) == ("2000", "1990")


def mbsync(item, track):
    info = AlbumInfo(tracks=[track], va=True, year=2025, original_year=2025, data_source="MusicBrainz", album_id="a")
    fr.check_album(info)
    AlbumMatch(Distance(), info, {item: track}).apply_metadata(from_scratch=False)


@pytest.mark.parametrize("date, track_id, kept", [
    ("2025", HEPTONES_2025, True),  # still the same doubtful date of the same recording
    ("1995", HEPTONES_2025, False),  # merged at MusicBrainz: no longer suspect (and not earlier)
    ("2025", "other-recording", False),  # matched with another recording
])
def test_mbsync_keeps_adopted_dates_only_while_they_are_backed(lib, date, track_id, kept):
    plugin_with(acoustid_mode="adopt")
    item = BeetsItem(title=YGB, mb_trackid=HEPTONES_2025, mb_releasetrackid="rt", comp=True,
                     data_source="MusicBrainz", **{fr.DATE_FIELD: "2025", fr.SUSPECT_FIELD: 1, **ADOPTED})
    lib.add_album([item])
    mbsync(item, TrackInfo(title=YGB, track_id=track_id, release_track_id="rt", **{fr.DATE_FIELD: date}))
    assert ({f: item.get(f) for f in ADOPTED} == ADOPTED) is kept
    if not kept:
        assert not any(item.get(f) for f in ADOPTED) and fr.pending_tags(item) == {fr.ORIG_DATE_FIELD}


def test_mbsync_leaves_relationship_originals_alone_when_not_suspect(lib):
    plugin_with()
    item = BeetsItem(title="t", mb_trackid="r", mb_releasetrackid="rt", data_source="MusicBrainz",
                     **{fr.DATE_FIELD: "2007", fr.ORIG_DATE_FIELD: "1980", fr.ORIG_ID_FIELD: "src"})
    lib.add_album([item])
    mbsync(item, TrackInfo(title="t", track_id="r", release_track_id="rt", **{fr.DATE_FIELD: "2007"}))
    assert item[fr.ORIG_DATE_FIELD] == "1980"


# second review (regression tests ported from the reviewer's scratch tests)

@pytest.mark.parametrize("rerec", [
    search_rec("rerec", "1998", "Song (1998 re-recording)", 200000, ("a",)),  # notes in the title
    search_rec("rerec", "2005", "Song", 200000, ("a",), disambiguation="re-recording"),  # same year as the track
], ids=["title-notes", "same-year"])
def test_rerecording_outside_the_pool_is_conflicting_evidence(rerec):
    # T (2005 compilation) shares an AcoustID with the 1975 original AND with a re-recording that is not in the pool
    # (other title notes, or not earlier): one of the links is wrong - nothing is adopted
    def run(links):
        api = FakeAPI(searches={"Song": [search_rec("orig", "1975", "Song", 201000, ("a",)), dict(rerec)]},
                      releases={"orig": [release("lp", "Official", "1975")]},
                      recordings={"T": {"title": "Song", "first_release_date": "2005"}})
        plugin = plugin_with(api, acoustid=acoustid_server(links), acoustid_mode="adopt", follow_versions="no")
        item = BeetsItem(title="Song", mb_trackid="T", mb_artistid="a", length=200.0, comp=True,
                         data_source="MusicBrainz")
        plugin.imported(None, Task([item], [TrackInfo(title="Song", **{fr.DATE_FIELD: "2005", fr.SUSPECT_FIELD: 1})]))
        return item.get(fr.ORIG_DATE_FIELD), item.get(fr.ORIG_SOURCE_FIELD)

    assert run({"T": ["fp"], "orig": ["fp", "orig-audio"], "rerec": ["fp"]}) == (None, None)
    assert run({"T": ["fp"], "orig": ["fp", "orig-audio"], "rerec": ["other"]}) == ("1975", "acoustid")


def related_over_cap_api():
    api = heptones_api()
    api.searches[YGB] += [search_rec(f"r{i}", "2030", f"{YGB} (take {i})", 154000, (HEPTONES,))
                          for i in range(fr.ACOUSTID_MAX_POOL)]
    return api


def test_related_recordings_are_capped():
    # over the cap only the pool is compared: sharing an AcoustID is no decision (unknown, never adopted) ...
    plugin = plugin_with(related_over_cap_api(), acoustid=acoustid_server(HEPTONES_ACOUSTIDS), acoustid_mode="adopt",
                         follow_versions="no")
    with pytest.raises(fr.AdoptionUnknown):
        plugin.original_fields(adopt_item())
    assert len(plugin._acoustid._cache) == 2  # the track and the one pool recording, not the 30 others
    # ... while "nothing in the pool shares an AcoustID" is a definite answer
    plugin = plugin_with(related_over_cap_api(), acoustid=acoustid_server({HEPTONES_2025: [HEPTONES_FP]}),
                         acoustid_mode="adopt", follow_versions="no")
    assert plugin.original_fields(adopt_item()) == {}


def missed_source_api(search_fails=False):
    """Re-import of "oldrec" (adopted from "src", 1990): the search does not return "src" this time."""
    song = {"title": "Song", "first_release_date": "2000"}
    src = {"id": "src", "title": "Song", "first_release_date": "1990", "length": 100,
           "artist_credit": [{"artist": {"id": "a"}}]}

    return FakeAPI(searches={"Song": [search_rec("cand", "1985-02", "Song", 100, ("a",))]},
                   releases={"cand": [release("lp", "Official", "1985-02")],
                             "src": [release("lp0", "Official", "1990")]},
                   recordings={"newrec": song, "oldrec": song, "src": src}, search_fails=search_fails)


@pytest.mark.parametrize("mode", ["import -L", "same path again"])
def test_reimport_keeps_an_adopted_source_the_search_misses(lib, tmp_path, run_import, mode):
    # review: on a path re-import `imported` could not see the stored source (beets copies it back later), the
    # search missed it, and the adopted value was removed
    _, folder = adopted_library_track(lib, tmp_path)
    plugin_with(missed_source_api(), acoustid=acoustid_server({"oldrec": ["fp"], "src": ["fp"], "cand": ["x"]}),
                acoustid_mode="adopt", follow_versions="no")
    info = release_info("2000")
    info.tracks[0].track_id = "oldrec"
    new = run_import(info, query=[]) if mode == "import -L" else run_import(info, paths=[folder])
    assert (new.get(fr.ORIG_DATE_FIELD), new.get(fr.ORIG_ID_FIELD), new.get(fr.ORIG_SOURCE_FIELD)) == (
        "1990", "src", "acoustid")
    assert file_tags(new) == ("2000", "1990")


@pytest.mark.parametrize("down", ["acoustid", "search"])
def test_fresh_import_of_a_tagged_file_keeps_a_value_of_unknown_origin(lib, tmp_path, run_import, down):
    # review: a rebuilt library (the file keeps its tags, the database has no source) while AcoustID or the search
    # is down - the original date of unknown origin was removed
    item, folder = adopted_library_track(lib, tmp_path)
    item.remove(delete=False)
    assert not lib.items().get()
    plugin_with(missed_source_api(search_fails=down == "search"),
                acoustid=acoustid_server({}, fail=OSError("down")) if down == "acoustid" else no_acoustid,
                acoustid_mode="adopt", follow_versions="no")
    info = release_info("2000")
    info.tracks[0].track_id = "oldrec"
    new = run_import(info, paths=[folder])
    assert new.get(fr.ORIG_DATE_FIELD) == "1990" and file_tags(new) == ("2000", "1990")


def test_relationship_original_still_goes_when_the_acoustid_step_cannot_decide(lib, tmp_path, run_import):
    _, folder = library_track(lib, tmp_path)  # original 1990 from "src" over a MusicBrainz relationship
    plugin_with(missed_source_api(), acoustid=acoustid_server({}, fail=OSError("down")), acoustid_mode="adopt",
                follow_versions="all")
    info = release_info("2000")
    info.tracks[0].track_id = "oldrec"
    new = run_import(info, paths=[folder])  # MusicBrainz: no relationship any more
    assert not any(new.get(f) for f in fr.ORIG_LINK_FIELDS) and file_tags(new) == ("2000", None)


def test_fill_drops_an_adopted_value_when_no_longer_suspect_although_musicbrainz_is_down(lib, heptones_file,
                                                                                         monkeypatch):
    item = heptones_file(**ADOPTED)
    regular = heptones_release()
    regular.va, regular.albumtypes = False, ["album"]
    fr.check_album(regular)  # a regular album now: 2025 is no doubtful date any more
    monkeypatch.setattr(fr.metadata_plugins, "album_for_id", lambda *a: regular)
    totals = plugin_with(FailingAPI(fail=["get_recording"]), acoustid_mode="adopt", follow_versions="all").fill(
        lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert totals["lookup_failed"] == 1 and fr.SUSPECT_FIELD not in stored.keys()
    assert not any(f in stored.keys() for f in ADOPTED)


def test_import_drops_an_adopted_value_when_no_longer_suspect_although_musicbrainz_is_down(lib):
    plugin = plugin_with(FailingAPI(fail=["get_recording"]), acoustid_mode="adopt", follow_versions="all")
    item = BeetsItem(title=YGB, mb_trackid=HEPTONES_2025, mb_artistid=HEPTONES, length=154.0, comp=True,
                     data_source="MusicBrainz", **{fr.DATE_FIELD: "2025", fr.SUSPECT_FIELD: 1, **ADOPTED})
    lib.add(item)
    task = Task([item], [TrackInfo(title=YGB, **{fr.DATE_FIELD: "2025"})])  # not suspect any more
    plugin.imported(None, task)
    plugin.reapply(None, task)
    assert not any(item.get(f) for f in ADOPTED)


def test_acoustid_entry_without_tracks_is_malformed():
    server = acoustid_server({}, answer={"status": "ok", "mbids": [{"mbid": "a"}]})
    assert fr.AcoustIDClient(ListLog(), get=server, interval=0).tracks(["a"]) is None


def not_found():
    from beetsplug._utils.requests import HTTPNotFoundError

    return HTTPNotFoundError(response=FakeResponse(404))


@pytest.mark.parametrize("error, expected", [(not_found, CHECKED), (lambda: OSError("timed out"), "unknown")],
                         ids=["404", "network"])
def test_a_deleted_stored_source_is_a_definite_answer(error, expected):
    class Gone(FakeAPI):
        def get_recording(self, rid, includes=None):
            if rid == HEPTONES_1995:
                raise error()
            return super().get_recording(rid, includes)

    api = heptones_api(search=False)  # the search does not return the stored source either
    api.__class__ = Gone
    plugin = plugin_with(api, acoustid=acoustid_server(HEPTONES_ACOUSTIDS), acoustid_mode="adopt",
                         follow_versions="no")
    if expected == "unknown":
        with pytest.raises(fr.AdoptionUnknown):
            plugin.original_fields(adopt_item(**ADOPTED))
    else:
        assert plugin.original_fields(adopt_item(**ADOPTED)) == expected  # removed: MusicBrainz says it is gone


def test_a_merged_stored_source_is_followed():
    api = heptones_api(search=False)
    merged = {**heptones_1995_rec(), "id": "merge-target"}
    api.recordings[HEPTONES_1995] = merged  # MusicBrainz answers the old id with the merge target
    api.releases["merge-target"] = api.releases[HEPTONES_1995]
    links = {HEPTONES_2025: [HEPTONES_FP], "merge-target": [HEPTONES_FP]}
    plugin = plugin_with(api, acoustid=acoustid_server(links), acoustid_mode="adopt", follow_versions="no")
    assert plugin.original_fields(adopt_item(**ADOPTED)) == {**ADOPTED, fr.ORIG_ID_FIELD: "merge-target"}


# third review

def film_case(other=None, **links):
    """Reviewer's probe (gap.py): T (2000) shares an AcoustID with the 1990 album recording "Song" and with
    "Song (From the film X)" - no version words, other title notes, so outside the pool."""
    item = adopt_item(mb_trackid="own", title="Song", mb_artistid="artist-1", length=200.0,
                      **{fr.DATE_FIELD: "2000"})
    cred = ("artist-1",)
    results = [search_rec("album", "1990-05-01", "Song", 200000, cred),
               other or search_rec("film", "1985", "Song (From the film X)", 200000, cred)]
    related = fr.adoption_related(item, results)
    pool = fr.adoption_pool(item, related)
    return fr.adoption_choice(item, {"id": "own", "title": "Song"}, pool, acoustids(own=["t1"], **links),
                              always(True), related)


def test_an_earlier_related_recording_sharing_the_acoustid_is_conflicting_evidence():
    assert film_case(album=["t1"], film=["t1"])[0] == "no"  # the film recording (1985) may be the first release
    assert film_case(album=["t1"], film=["other"]) == ("adopt", "album", "1990-05-01")
    later = search_rec("film", "1995", "Song (From the film X)", 200000, ("artist-1",))
    assert film_case(later, album=["t1"], film=["t1"]) == ("adopt", "album", "1990-05-01")  # later: no matter
    undated = search_rec("film", None, "Song (From the film X)", 200000, ("artist-1",))
    assert film_case(undated, album=["t1"], film=["t1"]) == ("adopt", "album", "1990-05-01")  # no date to compare


def test_feat_rerecording_sharing_the_acoustid_is_conflicting_evidence():
    feat = search_rec("feat", "2010", "Song (re-recording)", 200000, ("artist-1", "guest"))
    assert film_case(feat, album=["t1"], feat=["t1"])[0] == "no"  # other artists, other version words
    earlier_feat = search_rec("feat", "1980", "Song", 200000, ("artist-1", "guest"))
    assert film_case(earlier_feat, album=["t1"], feat=["t1"])[0] == "no"  # same audio, earlier, other credit
    assert film_case(earlier_feat, album=["t1"], feat=["x"]) == ("adopt", "album", "1990-05-01")
    item = adopt_item(mb_trackid="own", title="Song", mb_artistid="artist-1")
    assert fr.adoption_pool(item, [earlier_feat]) == []  # never adopted from: not exactly the same artists
    assert fr.adoption_related(item, [earlier_feat, search_rec("x", "1980", "Song", 1, ("other",))]) == [earlier_feat]


def test_nothing_to_adopt_is_decided_before_the_cap():
    api = heptones_api()
    api.searches[YGB] = [search_rec(f"r{i}", "2030", f"{YGB} (take {i})", 154000, (HEPTONES,))
                         for i in range(fr.ACOUSTID_MAX_POOL + 5)]  # many later takes, nothing earlier
    plugin = plugin_with(api, acoustid_mode="adopt", follow_versions="no")  # no_acoustid: no request allowed
    assert plugin.original_fields(adopt_item()) == CHECKED


def test_fill_keeps_an_original_of_unknown_origin_when_the_acoustid_step_cannot_decide(lib, heptones_file):
    item = heptones_file(**{fr.ORIG_DATE_FIELD: "1970"})  # e.g. read back from the file tag, no source id
    totals = plugin_with(heptones_api(), acoustid=acoustid_server({}, fail=OSError("down")),
                         acoustid_mode="adopt").fill(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert totals["lookup_failed"] == 1 and totals["changed"] == 0
    assert stored[fr.ORIG_DATE_FIELD] == "1970" and file_tags(stored) == ("2025", "1970")


# final review: the adoption's own phrase search, same-year partial dates, incomplete searches

def test_adoption_uses_its_own_phrase_query_and_the_work_list_search_is_unchanged():
    api = heptones_api()
    plugin = adopting(api, follow_versions="no")
    assert plugin.original_fields(adopt_item()) == ADOPTED
    assert api.queries == [f'arid:"{HEPTONES}" AND recording:"{YGB}"']
    assert ("phrase-search", YGB, 0) in api.calls and not [c for c in api.calls if c[0] == "search"]
    assert [r["id"] for r in plugin._search(adopt_item())] == [HEPTONES_2025, HEPTONES_1995, HEPTONES_NODATE]
    assert api.calls[-1] == ("search", YGB)  # the work list keeps beets' search and its own cache


def test_lucene_phrase_escapes_quotes_and_backslashes_only():
    title = 'Say "Hi" \\ AC/DC & (x) [y] {z} ~ ^ * ? : ! + - || &&'
    assert fr.lucene_phrase(title) == '"Say \\"Hi\\" \\\\ AC/DC & (x) [y] {z} ~ ^ * ? : ! + - || &&"'
    plain = 'Say "Hi" \\ AC/DC & ~ ^ * ? : ! + || &&'  # what base_title leaves of such a title is searched
    api = FakeAPI(searches={plain: [search_rec("r", "1990", plain, 1, ("a",))]})
    plugin = plugin_with(api)
    assert plugin._adoption_search(Item(title=plain, mb_artistid="a"))[0][0]["id"] == "r"  # the phrase round-trips
    assert api.queries == ['arid:"a" AND recording:("Say \\"Hi\\" \\\\ AC/DC & ~ ^ * ? : ! + || &&" OR '
                           '"Say \\"Hi\\" \\\\ ACDC & ~ ^ * ? : ! + || &&" OR '
                           '"Say \\"Hi\\" \\\\ AC DC & ~ ^ * ? : ! + || &&")']


def phrase_api(count, read=None):
    """A phrase search for which MusicBrainz counts `count` recordings and returns `read` of them (default: all)."""
    api = heptones_api()
    api.searches[YGB] = api.searches[YGB] + [search_rec(f"o{i}", "1990", f"{YGB} {i}", 1000, ("someone",))
                                             for i in range(min(count, read or count) - len(api.searches[YGB]))]
    api.counts[YGB] = count
    return api


@pytest.mark.parametrize("count, read, requests, complete", [
    (3, None, 1, True), (100, None, 1, True), (205, None, 3, True), (350, None, 3, False),
    (150, 50, 2, False),  # MusicBrainz counts more than it delivers (an empty page): incomplete
])
def test_adoption_search_completeness_comes_from_the_count(count, read, requests, complete):
    # live 2026-11-29: Heptones "Young, Gifted and Black" count=3, Queen "Bohemian Rhapsody" count=205
    api = phrase_api(count, read)
    plugin = plugin_with(api)
    results, done = plugin._adoption_search(adopt_item())
    assert len(results) == min(count, read or count, 300) and done is complete
    assert len(api.calls) == requests and api.calls[0][2] == 0  # no extra request for exactly 100
    plugin._adoption_search(adopt_item())
    assert len(api.calls) == requests  # cached


def test_adoption_search_failures():
    api = phrase_api(150)

    class SecondPageDown(FakeAPI):
        def _get_resource(self, resource, includes=None, **kwargs):
            if kwargs.get("offset"):
                raise OSError("503")
            return super()._get_resource(resource, includes, **kwargs)

    api.__class__ = SecondPageDown
    results, complete = plugin_with(api)._adoption_search(adopt_item())
    assert len(results) == 100 and not complete  # a failed later page: incomplete
    down = FakeAPI(search_fails=True)
    plugin = plugin_with(down)
    for _ in range(2):
        with pytest.raises(fr.LookupFailed):
            plugin._adoption_search(adopt_item())
    assert len(down.calls) == 1  # a failed first page is not repeated in this run


def incomplete_case(extra=(), releases=None, **links):
    """The Heptones case, but MusicBrainz counts 500 results for the phrase and only the usual 3 were read."""
    api = heptones_api()
    api.searches[YGB] = api.searches[YGB] + list(extra)
    api.counts[YGB] = 500
    api.releases.update(releases or {})
    plugin = plugin_with(api, acoustid=acoustid_server({**HEPTONES_ACOUSTIDS, **links}), acoustid_mode="adopt",
                         follow_versions="no")
    try:
        return plugin.original_fields(adopt_item())
    except fr.AdoptionUnknown:
        return "unknown"


def test_an_incomplete_search_still_decides_conflicts_but_never_adopts():
    assert incomplete_case() == "unknown"  # would adopt: more results could add a conflict
    live = search_rec("live", "1997", YGB, 154000, (HEPTONES,), disambiguation="live")
    assert incomplete_case([live], live=[HEPTONES_FP]) == {}  # another version shares: a conflict either way
    film = search_rec("film", "1990", f"{YGB} (From the film X)", 154000, (HEPTONES,))
    assert incomplete_case([film], film=[HEPTONES_FP]) == {}  # earlier year, does not qualify
    other_year = search_rec("other", "1993", YGB, 153000, (HEPTONES,))
    assert incomplete_case([other_year], {"other": [release("o", "Official", "1993")]}, other=[HEPTONES_FP]) == {}
    assert incomplete_case(**{HEPTONES_1995: ["x"]}) == {}  # nothing shares an AcoustID
    bootleg = {HEPTONES_1995: [release("boot", "Bootleg", "1995")]}
    assert incomplete_case(releases=bootleg) == "unknown"  # nothing qualifies (yet)


@pytest.mark.parametrize("film_date, expected", [
    ("1990", ("adopt", "album", "1990")),  # the same year, maybe earlier: the year only
    ("1990-05", ("adopt", "album", "1990")),
    ("1990-03-01", ("adopt", "album", "1990")),
    ("1989", "no"),  # an earlier year: conflicting evidence
    ("1990-05-01", ("adopt", "album", "1990-05-01")),  # the same date
    (None, ("adopt", "album", "1990-05-01")),  # no date to compare
    ("1990-06", ("adopt", "album", "1990-05-01")),  # later in the year
])
def test_same_year_partial_dates_only_reduce_the_date_to_the_year(film_date, expected):
    film = search_rec("film", film_date, "Song (From the film X)", 200000, ("artist-1",))
    choice = film_case(film, album=["t1"], film=["t1"])
    assert (choice[0] if expected == "no" else choice) == expected
    other_length = search_rec("film", film_date, "Song", 260000, ("artist-1",))  # in the pool, does not qualify
    choice = film_case(other_length, album=["t1"], film=["t1"])
    assert (choice[0] if expected == "no" else choice) == expected



# review of the phrase search: spelling variants, valid counts

def test_adoption_query_adds_spellings_without_in_word_punctuation():
    # live 2026-11-29, The Beatles: "Don't Let Me Down" count 404, "Dont Let Me Down" 2, the OR of all three 406
    assert fr.adoption_query("b", "Don't Let Me Down") == (
        'arid:"b" AND recording:("Don\'t Let Me Down" OR "Dont Let Me Down" OR "Don t Let Me Down")')
    assert fr.adoption_query("b", "Young, Gifted and Black") == 'arid:"b" AND recording:"Young, Gifted and Black"'
    assert fr.title_variants("Don’t Stop") == ["Don’t Stop", "Dont Stop", "Don t Stop"]
    assert fr.title_variants("AC/DC Re-Make") == ["AC/DC Re-Make", "ACDC ReMake", "AC DC Re Make"]
    assert fr.adoption_query("b", 'Say "Don\'t"') == (
        'arid:"b" AND recording:("Say \\"Don\'t\\"" OR "Say \\"Dont\\"" OR "Say \\"Don t\\"")')


def beatles_case(variant_disambiguation, variant_date="1970"):
    """The track "Don't Let Me Down" (2000 compilation), the 1969 single (Official, same length, same audio), and a
    "Dont Let Me Down" recording sharing the AcoustID - only found through the spelling variant."""
    title = "Don't Let Me Down"
    api = FakeAPI(searches={title: [search_rec("single", "1969-04-11", title, 214000, ("beatles",))],
                            "Dont Let Me Down": [search_rec("variant", variant_date, "Dont Let Me Down", 214000,
                                                            ("beatles",), disambiguation=variant_disambiguation)]},
                  releases={"single": [release("get-back", "Official", "1969-04-11")],
                            "variant": [release("v", "Official", variant_date)]},
                  recordings={"own": {"title": title, "first_release_date": "2000"}})
    plugin = plugin_with(api, acoustid=acoustid_server({"own": ["t"], "single": ["t"], "variant": ["t"]}),
                         acoustid_mode="adopt", follow_versions="no")
    item = adopt_item(mb_trackid="own", title=title, mb_artistid="beatles", length=214.0,
                      **{fr.DATE_FIELD: "2000"})
    return plugin.original_fields(item)


def test_a_conflicting_spelling_variant_is_found():
    assert beatles_case("live") == {}  # "Dont Let Me Down" (live) shares the AcoustID: conflicting evidence
    assert beatles_case("") == {}  # the same version from 1970 is a candidate too: the years disagree
    assert beatles_case("", "2005") == {fr.ORIG_DATE_FIELD: "1969-04-11", fr.ORIG_ID_FIELD: "single",
                                        fr.ORIG_SOURCE_FIELD: "acoustid"}  # the same version, later: no matter


@pytest.mark.parametrize("count, complete", [
    (None, False),  # MusicBrainz sent no count
    (2, False),  # fewer counted than delivered: the data changed between requests
    (0, False),  # a zero count with results
    (-1, False), ("3", False), (True, False),  # not a usable count
    (3, True),
])
def test_only_a_valid_count_read_in_full_is_complete(count, complete):
    api = heptones_api()
    api.counts[YGB] = count
    results, done = plugin_with(api)._adoption_search(adopt_item())
    assert len(results) == 3 and done is complete


def test_a_zero_count_without_results_is_complete():
    api = FakeAPI(counts={"Nothing": 0})
    assert plugin_with(api)._adoption_search(Item(title="Nothing", mb_artistid="a")) == ([], True)


# --- 0.4.0: tracks pending because MusicBrainz was not reachable -----------------------------------------------------

import requests  # noqa: E402

# what beets' client raised on 05.12.2026 while MusicBrainz was overloaded (after its own retries)
OVERLOADED = requests.exceptions.RetryError(
    "HTTPSConnectionPool(host='musicbrainz.org', port=443): Max retries exceeded with url: /ws/2/recording "
    "(Caused by ResponseError('too many 503 error responses'))")


class Flaky:
    """Wraps a FakeAPI: the first `failures` requests of the given kinds ("phrase-search", "recording" lookups,
    "search", or a browsed resource such as "release") raise `error` (default: MusicBrainz overloaded)."""

    def __init__(self, api, failures=1, kinds=("phrase-search",), error=OVERLOADED):
        self.api, self.failures, self.kinds, self.error = api, failures, set(kinds), error
        self.calls = api.calls

    def _maybe_fail(self, kind):
        if kind in self.kinds and self.failures:
            self.failures -= 1
            self.calls.append(("failed", kind))
            raise self.error

    def get_recording(self, rid, includes=None):
        self._maybe_fail("recording")
        return self.api.get_recording(rid, includes)

    def search(self, *args, **kwargs):
        self._maybe_fail("search")
        return self.api.search(*args, **kwargs)

    def _get_resource(self, resource, includes=None, **kwargs):
        self._maybe_fail("phrase-search" if kwargs.get("query") else resource)
        return self.api._get_resource(resource, includes, **kwargs)


@pytest.fixture
def sleeps(monkeypatch):
    calls = []
    monkeypatch.setattr(fr.time, "sleep", calls.append)
    return calls


def http_error(status):
    return requests.exceptions.HTTPError(f"HTTP {status}", response=FakeResponse(status))


def chained(error):
    try:
        try:
            raise error
        except Exception as exc:
            raise fr.LookupFailed("rec") from exc
    except fr.LookupFailed as wrapped:
        return wrapped


@pytest.mark.parametrize("error, reason", [
    (OVERLOADED, "MusicBrainz HTTP 503"),
    (requests.exceptions.ConnectionError("Max retries exceeded (Caused by NameResolutionError)"),
     "MusicBrainz unreachable"),
    (requests.exceptions.ReadTimeout("read timed out"), "MusicBrainz timeout"),
    (requests.exceptions.ConnectTimeout("connect timed out"), "MusicBrainz timeout"),
    (TimeoutError(), "MusicBrainz timeout"),
    (ConnectionResetError(), "MusicBrainz unreachable"),
    (http_error(503), "MusicBrainz HTTP 503"),
    (http_error(429), "MusicBrainz HTTP 429"),
    (chained(http_error(502)), "MusicBrainz HTTP 502"),
    (fr.ServiceHTTPError(503), "MusicBrainz HTTP 503"),
    # a definite answer, or an error that asking again cannot fix: never pending
    (http_error(404), None),
    (http_error(400), None),
    (OSError("503"), None),
    (ValueError("unexpected answer"), None),
    (fr.LookupFailed("rec"), None),
    (None, None),
])
def test_transient_reason_tells_temporary_failures_from_definite_answers(error, reason):
    assert fr.transient_reason(error) == reason


def test_not_found_from_beets_is_never_transient():
    from beetsplug._utils.requests import HTTPNotFoundError

    assert fr.transient_reason(HTTPNotFoundError()) is None


def test_pending_summary():
    assert fr.pending_summary(["MusicBrainz HTTP 503"] * 3) == (
        "3 tracks still pending (MusicBrainz unreachable) - run again later: beet firstreleasedate --pending")
    assert fr.pending_summary(["AcoustID HTTP 503", "MusicBrainz timeout"]).startswith(
        "2 tracks still pending (AcoustID / MusicBrainz unreachable)")


def raw_tag_names(item):
    return [str(key).upper() for key in (MediaFile(item.path).mgfile.tags or {}).keys()]


def test_fill_retries_a_failed_search_once_after_the_pause(lib, heptones_file, sleeps, capsys):
    # 05.12.2026: "search for Anitta - Touch & Go failed: ... Max retries exceeded" - the track silently stayed
    # without a date. Now the album's failed tracks are asked once more after `retry_pause` seconds.
    item = heptones_file()
    api = Flaky(heptones_api(), failures=1)
    totals = adopting(api, retry_pause=7).fill(lib, [], pretend=False)
    assert sleeps == [7]
    assert totals["tracks"] == 1 and totals["changed"] == 1 and totals["pending"] == 0
    assert "lookup_failed" not in totals  # the first, failed attempt is not counted
    stored = lib.get_item(item.id)
    assert {f: stored.get(f) for f in ADOPTED} == ADOPTED
    assert fr.RETRY_FIELD not in stored.keys() and fr.RETRY_REASON_FIELD not in stored.keys()
    assert "still pending" not in capsys.readouterr().out


def test_fill_marks_a_track_pending_and_a_later_run_with_pending_fills_it(lib, heptones_file, sleeps, capsys):
    item = heptones_file()
    plugin = adopting(Flaky(heptones_api(), failures=99))
    totals = plugin.fill(lib, [], pretend=False)
    assert sleeps == [0] or sleeps == []  # retry_pause 0 in the tests: no real waiting
    assert totals["pending"] == 1 and totals["lookup_failed"] == 1 and totals["changed"] == 0
    out = capsys.readouterr().out
    assert "pending=1" in out
    assert "1 track still pending (MusicBrainz unreachable) - run again later" in out
    stored = lib.get_item(item.id)
    assert int(stored[fr.RETRY_FIELD]) == 1 and stored[fr.RETRY_REASON_FIELD] == "MusicBrainz HTTP 503"
    assert fr.ORIG_DATE_FIELD not in stored.keys()  # unknown, not "no original": nothing invented, nothing removed
    assert stored[fr.DATE_FIELD] == "2025"
    assert [i.id for i in lib.items(f"{fr.RETRY_FIELD}:1")] == [item.id]  # query-friendly
    assert not any("PENDING" in name for name in raw_tag_names(stored))  # database only, never a file tag
    assert any("RECORDING_FIRSTRELEASEDATE" in name for name in raw_tag_names(stored))
    # MusicBrainz is back: `beet firstreleasedate --pending`
    plugin = adopting()
    command = plugin.commands()[0]
    opts, args = command.parser.parse_args(["--pending"])
    totals = command.func(lib, opts, args)
    assert totals["tracks"] == 1 and totals["changed"] == 1 and totals["pending"] == 0
    stored = lib.get_item(item.id)
    assert {f: stored.get(f) for f in ADOPTED} == ADOPTED
    assert fr.RETRY_FIELD not in stored.keys() and fr.RETRY_REASON_FIELD not in stored.keys()
    assert file_tags(stored) == ("2025", "1995")


def test_a_pending_track_keeps_its_adopted_date(lib, heptones_file):
    item = heptones_file(**ADOPTED)
    totals = adopting(Flaky(heptones_api(), failures=99)).fill(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert totals["pending"] == 1 and totals["changed"] == 0
    assert {f: stored.get(f) for f in ADOPTED} == ADOPTED and int(stored[fr.RETRY_FIELD]) == 1


def test_a_failure_that_asking_again_cannot_fix_is_not_pending(lib, heptones_file, sleeps):
    item = heptones_file()
    totals = plugin_with(FakeAPI(search_fails=True), acoustid_mode="adopt").fill(lib, [], pretend=False)
    assert totals["lookup_failed"] == 1 and totals["pending"] == 0 and sleeps == []
    assert fr.RETRY_FIELD not in lib.get_item(item.id).keys()


def test_a_failure_that_asking_again_cannot_fix_keeps_an_old_pending_mark(lib, heptones_file, sleeps):
    # review: an undecided track (unexpected answer, not an outage) must not lose its mark - it is still unknown
    item = heptones_file(**{fr.RETRY_FIELD: 1, fr.RETRY_REASON_FIELD: "MusicBrainz HTTP 503"})
    totals = plugin_with(FakeAPI(search_fails=True), acoustid_mode="adopt").fill(lib, [], pretend=False)
    assert totals["lookup_failed"] == 1 and totals["pending"] == 0 and sleeps == []
    stored = lib.get_item(item.id)
    assert int(stored[fr.RETRY_FIELD]) == 1 and stored[fr.RETRY_REASON_FIELD] == "MusicBrainz HTTP 503"


def test_a_definite_answer_clears_an_old_pending_mark(lib, heptones_file):
    item = heptones_file(**{fr.RETRY_FIELD: 1, fr.RETRY_REASON_FIELD: "MusicBrainz HTTP 503"})
    totals = adopting().fill(lib, [], pretend=False)
    assert totals["pending"] == 0
    assert fr.RETRY_FIELD not in lib.get_item(item.id).keys()
    assert fr.RETRY_REASON_FIELD not in lib.get_item(item.id).keys()


def test_pretend_counts_pending_tracks_but_stores_nothing(lib, heptones_file):
    item = heptones_file()
    totals = adopting(Flaky(heptones_api(), failures=99)).fill(lib, [], pretend=True)
    assert totals["pending"] == 1 and fr.RETRY_FIELD not in lib.get_item(item.id).keys()


def test_acoustid_down_with_adopt_is_pending_too(lib, heptones_file):
    item = heptones_file()
    server = acoustid_server({}, status=503, answer={})
    totals = plugin_with(heptones_api(), acoustid=server, acoustid_mode="adopt").fill(lib, [], pretend=False)
    assert totals["pending"] == 1
    assert lib.get_item(item.id)[fr.RETRY_REASON_FIELD] == "AcoustID HTTP 503"
    assert len(server.calls) == 2  # asked again in the retry, although a failed AcoustID is not asked twice per run


class Source:
    """Stand-in for beets' MusicBrainz source plugin (metadata_plugins.get_metadata_source)."""

    def __init__(self, info, failures=0, error=OVERLOADED):
        self.info, self.failures, self.error, self.calls = info, failures, error, 0

    def album_for_id(self, album_id):
        self.calls += 1
        if self.failures:
            self.failures -= 1
            raise self.error
        return self.info

    track_for_id = album_for_id


def test_fill_retries_an_unreachable_release_lookup_once(lib, heptones_file, sleeps, monkeypatch):
    item = heptones_file()
    source = Source(heptones_release(), failures=1)
    monkeypatch.setattr(fr.metadata_plugins, "get_metadata_source", lambda name: source)
    totals = adopting(retry_pause=5).fill(lib, [], pretend=False)
    assert source.calls == 2 and sleeps == [5]
    assert totals["albums"] == 1 and totals["changed"] == 1 and totals["pending"] == 0
    assert lib.get_item(item.id)[fr.ORIG_DATE_FIELD] == "1995"


def test_fill_marks_the_tracks_of_an_unreachable_release_pending(lib, heptones_file, monkeypatch, capsys):
    item = heptones_file()
    source = Source(heptones_release(), failures=99)
    monkeypatch.setattr(fr.metadata_plugins, "get_metadata_source", lambda name: source)
    totals = adopting().fill(lib, [], pretend=False)
    assert source.calls == 2 and totals["albums"] == 0 and totals["pending"] == 1
    assert "not found" not in capsys.readouterr().out
    stored = lib.get_item(item.id)
    assert int(stored[fr.RETRY_FIELD]) == 1 and stored[fr.DATE_FIELD] == "2025"  # nothing removed


def test_a_release_deleted_at_musicbrainz_is_not_pending(lib, heptones_file, monkeypatch):
    item = heptones_file(**{fr.RETRY_FIELD: 1, fr.RETRY_REASON_FIELD: "MusicBrainz HTTP 503"})
    source = Source(None)  # beets' source plugin answers None for a 404
    monkeypatch.setattr(fr.metadata_plugins, "get_metadata_source", lambda name: source)
    totals = adopting().fill(lib, [], pretend=False)
    assert source.calls == 1 and totals["pending"] == 0
    assert fr.RETRY_FIELD not in lib.get_item(item.id).keys()


def test_a_track_query_refreshes_only_the_matching_tracks_of_an_album(lib, tmp_path, monkeypatch):
    items = [BeetsItem(title=title, mb_trackid=title, mb_releasetrackid=title, mb_albumid="rel",
                       data_source="MusicBrainz", path=os.fsencode(str(wav(tmp_path / f"{title}.wav"))))
             for title in ("a", "b")]
    items[1].update({fr.RETRY_FIELD: 1, fr.RETRY_REASON_FIELD: "MusicBrainz timeout"})
    lib.add_album(items)
    info = AlbumInfo(tracks=[TrackInfo(title=t, track_id=t, release_track_id=t, **{fr.DATE_FIELD: "1977"})
                             for t in ("a", "b")], album_id="rel", va=False, data_source="MusicBrainz")
    monkeypatch.setattr(fr.metadata_plugins, "album_for_id", lambda *a: info)
    totals = plugin_with(follow_versions="no").fill(lib, [f"{fr.RETRY_FIELD}:1"], pretend=False)
    assert totals["albums"] == 1 and totals["tracks"] == 1 and totals["changed"] == 1
    assert {i.title: i.get(fr.DATE_FIELD) for i in lib.items()} == {"a": None, "b": "1977"}
    assert not lib.items(f"{fr.RETRY_FIELD}:1")


def import_api(failures):
    data = {"newrec": {"first_release_date": "2007", "recording_relations": [rel("remix", "orig")]},
            "orig": {"first_release_date": "1983-08-22"}}
    return Flaky(FakeAPI(recordings=data), failures=failures, kinds=("recording",),
                 error=requests.exceptions.ConnectionError("Max retries exceeded"))


def test_import_retries_the_failed_tracks_at_the_end_of_the_album_when_asked_to(sleeps):
    plugin = plugin_with(import_api(failures=1), follow_versions="all", retry_pause=3, retry_on_import=True)
    item = BeetsItem(title="t", mb_trackid="newrec", data_source="MusicBrainz")
    plugin.imported(None, Task([item], [TrackInfo(title="t", **{fr.DATE_FIELD: "2007"})]))
    assert sleeps == [3]
    assert item[fr.ORIG_DATE_FIELD] == "1983-08-22" and fr.RETRY_FIELD not in item.keys()


def test_import_without_failures_does_not_wait(sleeps):
    plugin = plugin_with(import_api(failures=0), follow_versions="all", retry_pause=3)
    item = BeetsItem(title="t", mb_trackid="newrec", data_source="MusicBrainz")
    plugin.imported(None, Task([item], [TrackInfo(title="t", **{fr.DATE_FIELD: "2007"})]))
    assert sleeps == [] and item[fr.ORIG_DATE_FIELD] == "1983-08-22"


def test_import_marks_pending_keeps_stored_values_and_never_writes_the_mark(lib, tmp_path, run_import):
    _, folder = library_track(lib, tmp_path)  # 1999 / original 1990 from an earlier import
    plugin_with(import_api(failures=99), follow_versions="all")  # the plugin instance of run_import
    new = run_import(release_info("1999"), paths=[folder])
    assert int(new[fr.RETRY_FIELD]) == 1 and new[fr.RETRY_REASON_FIELD] == "MusicBrainz unreachable"
    assert new[fr.DATE_FIELD] == "1999" and new[fr.ORIG_DATE_FIELD] == "1990"  # kept, not taken as "no original"
    assert file_tags(new) == ("1999", "1990")
    assert not any("PENDING" in name for name in raw_tag_names(new))  # import writes all tags: the mark is not one
    # MusicBrainz is back: a re-import decides, and beets' re-import bookkeeping cannot bring the mark back
    plugin_with(import_api(failures=0), follow_versions="all")
    new = run_import(release_info("1999"), query=[])
    assert new[fr.ORIG_DATE_FIELD] == "1983-08-22"
    assert fr.RETRY_FIELD not in new.keys() and fr.RETRY_REASON_FIELD not in new.keys()


def test_remove_also_drops_the_pending_mark(lib, tmp_path):
    item = BeetsItem(title="t", path=os.fsencode(str(wav(tmp_path / "t.wav"))),
                     **{fr.RETRY_FIELD: 1, fr.RETRY_REASON_FIELD: "MusicBrainz timeout"})
    lib.add(item)
    plugin_with().remove(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert fr.RETRY_FIELD not in stored.keys() and fr.RETRY_REASON_FIELD not in stored.keys()


def test_a_singleton_whose_recording_lookup_fails_is_retried_then_pending(lib, tmp_path, sleeps, monkeypatch):
    item = BeetsItem(title="t", mb_trackid="rec", data_source="MusicBrainz",
                     path=os.fsencode(str(wav(tmp_path / "t.wav"))), **{fr.DATE_FIELD: "1980"})
    lib.add(item)
    source = Source(TrackInfo(title="t", track_id="rec", **{fr.DATE_FIELD: "1979"}), failures=99)
    monkeypatch.setattr(fr.metadata_plugins, "get_metadata_source", lambda name: source)
    totals = plugin_with(follow_versions="no", retry_pause=2).fill(lib, [], pretend=False)
    assert source.calls == 2 and sleeps == [2] and totals["pending"] == 1 and totals["tracks"] == 0
    stored = lib.get_item(item.id)
    assert stored[fr.DATE_FIELD] == "1980" and int(stored[fr.RETRY_FIELD]) == 1
    source.failures = 1
    totals = plugin_with(follow_versions="no").fill(lib, [], pretend=False)
    assert totals["pending"] == 0 and totals["changed"] == 1
    stored = lib.get_item(item.id)
    assert stored[fr.DATE_FIELD] == "1979" and fr.RETRY_FIELD not in stored.keys()


# review of 0397de9: circuit breaker, listener errors, undecided answers, beets 2.14.1 query semantics

def test_beets_matches_no_album_for_an_item_flexible_attribute(lib):
    # beets 2.14.1 (the version on the NAS): an album query does not look at item flexible attributes - the reason
    # why fill also collects the albums of the matching tracks
    item = BeetsItem(title="t", path=b"/t.wav")
    lib.add_album([item, BeetsItem(title="u", path=b"/u.wav")])
    item[fr.RETRY_FIELD] = 1
    item.store()
    assert list(lib.albums(f"{fr.RETRY_FIELD}:1")) == []
    assert [i.title for i in lib.items(f"{fr.RETRY_FIELD}:1")] == ["t"]


def failed_requests(api):
    return sum(1 for call in api.calls if call[0] == "failed")


def compilation_album(lib, tmp_path, album_id, titles):
    items = [BeetsItem(title=t, mb_trackid=t, mb_releasetrackid=t, mb_albumid=album_id, comp=True,
                       data_source="MusicBrainz", path=os.fsencode(str(wav(tmp_path / f"{album_id}-{t}.wav"))))
             for t in titles]
    lib.add_album(items)
    return AlbumInfo(tracks=[TrackInfo(title=t, track_id=t, release_track_id=t, **{fr.DATE_FIELD: "1999"})
                             for t in titles], album_id=album_id, va=True, year=2000, original_year=2000,
                     data_source="MusicBrainz")


def two_compilations(lib, tmp_path, monkeypatch):
    infos = {"rel1": compilation_album(lib, tmp_path, "rel1", ["a", "b", "c"]),
             "rel2": compilation_album(lib, tmp_path, "rel2", ["d", "e"])}
    monkeypatch.setattr(fr.metadata_plugins, "album_for_id", lambda album_id, source: infos[album_id])


def recordings_down(failures=99):
    data = {t: {"first_release_date": "1999"} for t in "abcde"}
    return Flaky(FakeAPI(recordings=data), failures=failures, kinds=("recording",))


def test_the_circuit_breaker_asks_once_per_album_and_once_in_the_retry(lib, tmp_path, monkeypatch, sleeps):
    infos = compilation_album(lib, tmp_path, "rel1", ["a", "b", "c"])
    monkeypatch.setattr(fr.metadata_plugins, "album_for_id", lambda *a: infos)
    api = recordings_down()
    totals = plugin_with(api, follow_versions="all", retry_pause=4).fill(lib, [], pretend=False)
    assert totals["pending"] == 3 and sleeps == [4]
    assert failed_requests(api) == 2  # one request in the first pass, one in the retry - not one per track
    assert {i.get(fr.RETRY_REASON_FIELD) for i in lib.items()} == {"MusicBrainz HTTP 503"}


def test_after_a_failed_retry_the_next_album_is_not_retried(lib, tmp_path, monkeypatch, sleeps):
    two_compilations(lib, tmp_path, monkeypatch)
    api = recordings_down()
    totals = plugin_with(api, follow_versions="all", retry_pause=4).fill(lib, [], pretend=False)
    assert totals["pending"] == 5
    assert sleeps == [4]  # only the first album waits
    assert failed_requests(api) == 3  # album 1: first pass + retry; album 2: first pass only


def test_an_album_that_goes_through_ends_the_outage(lib, tmp_path, monkeypatch, sleeps):
    two_compilations(lib, tmp_path, monkeypatch)
    api = recordings_down(failures=2)  # album 1 fails twice (first pass + retry), then MusicBrainz is back
    totals = plugin_with(api, follow_versions="all", retry_pause=4).fill(lib, [], pretend=False)
    assert totals["pending"] == 3 and sleeps == [4]
    assert not lib.items("mb_albumid:rel2").get().get(fr.RETRY_FIELD)


def test_import_by_default_marks_pending_without_waiting_and_asks_once(sleeps):
    api = import_api(failures=99)
    plugin = plugin_with(api, follow_versions="all", retry_pause=3)
    items = [BeetsItem(title=t, mb_trackid="newrec", data_source="MusicBrainz") for t in ("t", "u")]
    items[1].mb_trackid = "orig"
    plugin.imported(None, Task(items, [TrackInfo(title="t", **{fr.DATE_FIELD: "2007"}),
                                       TrackInfo(title="u", **{fr.DATE_FIELD: "1983-08-22"})]))
    assert sleeps == [] and failed_requests(api) == 1
    assert all(i[fr.RETRY_FIELD] == 1 for i in items)
    assert not plugin._breaker and plugin._down is None  # the breaker never outlives the album


class ListenerError(Exception):
    pass


def test_an_error_in_an_albuminfo_listener_skips_the_album_and_keeps_the_mark(lib, heptones_file, monkeypatch):
    # review: beets wraps the source lookup and the listeners; a failing third-party listener must not end the run
    item = heptones_file(**{fr.RETRY_FIELD: 1, fr.RETRY_REASON_FIELD: "MusicBrainz HTTP 503"})
    monkeypatch.setattr(fr.metadata_plugins, "get_metadata_source", lambda name: Source(heptones_release()))
    import beets.plugins

    monkeypatch.setattr(beets.plugins, "send", lambda *a, **k: (_ for _ in ()).throw(ListenerError("boom")))
    totals = adopting().fill(lib, [], pretend=False)
    assert totals["albums"] == 0 and totals["pending"] == 0
    assert int(lib.get_item(item.id)[fr.RETRY_FIELD]) == 1
    beets_config["raise_on_error"] = True
    try:
        with pytest.raises(ListenerError):
            adopting().fill(lib, [], pretend=False)
    finally:
        beets_config["raise_on_error"] = False


def test_an_unexpected_release_answer_is_neither_pending_nor_not_found(lib, heptones_file, monkeypatch, sleeps):
    item = heptones_file(**{fr.RETRY_FIELD: 1, fr.RETRY_REASON_FIELD: "MusicBrainz HTTP 503"})
    source = Source(heptones_release(), failures=99, error=ValueError("Expecting value: line 1 column 1"))
    monkeypatch.setattr(fr.metadata_plugins, "get_metadata_source", lambda name: source)
    totals = adopting().fill(lib, [], pretend=False)
    assert source.calls == 1 and sleeps == [] and totals["pending"] == 0
    stored = lib.get_item(item.id)
    assert int(stored[fr.RETRY_FIELD]) == 1 and stored[fr.DATE_FIELD] == "2025"


# v0.5.0: a date of which only the year is known is never written as a day date

@pytest.mark.parametrize("date, stored", [
    ((2010, 1, 1), (2010, 0, 0)), ((2010, 7, 23), (2010, 7, 23)), ((2010, 1, 2), (2010, 1, 2)),
    ((2010, 1, 0), (2010, 1, 0)), ((2010, 0, 0), (2010, 0, 0)),
])
def test_january_first_is_stored_as_the_year(date, stored):
    assert fr.stored_date(date) == stored


def test_extract_writes_a_january_first_placeholder_as_the_year():
    # Katy Perry "Teenage Dream" (8cf81f4a): 2010-01-01 from a withdrawn compilation - the first Official release is
    # 2010-07-23; the year is right, the day was never known
    assert fr.FirstReleaseDatePlugin.extract({"first_release_date": "2010-01-01"}) == {fr.DATE_FIELD: "2010"}
    assert fr.FirstReleaseDatePlugin.extract({"first_release_date": "2010-07-23"}) == {fr.DATE_FIELD: "2010-07-23"}


def test_an_adopted_january_first_is_adopted_as_the_year():
    old = search_rec("old", "1995-01-01")
    assert own_and(old, old=["t"]) == ("adopt", "old", "1995")


# v0.5.0: an earlier recording sharing an ISRC is the same audio, like a shared AcoustID

ISRC_1995 = "JMA019500001"


def test_isrc_codes_normalise_and_drop_malformed_codes():
    assert fr.isrc_codes("jm-a01-95-00001; GBAYE0601498/xx") == {ISRC_1995, "GBAYE0601498"}
    assert fr.isrc_codes(["GBAYE0601498", None, ""]) == {"GBAYE0601498"}
    assert fr.isrc_codes(None) == frozenset()


def test_shared_isrc_adopts_when_the_track_has_no_acoustid():
    item = adopt_item(mb_trackid="own", title="Song", length=200.0, isrc=ISRC_1995)
    old = {**search_rec("old", "1995-06-01"), "isrcs": [ISRC_1995]}
    assert fr.adoption_choice(item, {}, [old], acoustids(), always(True)) == ("adopt", "old", "1995-06-01")
    assert fr.audio_link(item, {}, old, acoustids()) == "isrc"
    other = {**search_rec("other", "1995-06-01"), "isrcs": ["GBAYE0601498"]}
    assert fr.adoption_choice(item, {}, [other], acoustids(), always(True))[0] == "no"
    assert fr.adoption_choice(adopt_item(mb_trackid="own", title="Song", length=200.0), {}, [old], acoustids(),
                              always(True)) == ("no", None, "no shared AcoustID: the track has none (and no ISRC)")


def test_isrc_of_the_own_recording_counts_too_and_acoustid_is_named_first():
    item = adopt_item(mb_trackid="own", title="Song", length=200.0)
    old = {**search_rec("old", "1995"), "isrcs": [ISRC_1995]}
    assert fr.audio_link(item, {"isrcs": [ISRC_1995]}, old, acoustids()) == "isrc"
    assert fr.audio_link(item, {"isrcs": [ISRC_1995]}, old, acoustids(own=["t"], old=["t"])) == "acoustid"


def test_shared_isrc_keeps_every_other_rule():
    item = adopt_item(mb_trackid="own", title="Song", length=200.0, isrc=ISRC_1995)
    short = {**search_rec("old", "1995", length=150000), "isrcs": [ISRC_1995]}
    assert fr.adoption_choice(item, {}, [short], acoustids(), always(True))[0] == "no"  # other length
    old = {**search_rec("old", "1995"), "isrcs": [ISRC_1995]}
    assert fr.adoption_choice(item, {}, [old], acoustids(), always(False))[0] == "no"  # not Official
    live = {**search_rec("live", "1990", title="Song (live)"), "isrcs": [ISRC_1995]}
    # a live take reusing the ISRC is conflicting evidence, as with a shared AcoustID
    assert fr.adoption_choice(item, {}, [old], acoustids(), always(True), [old, live])[0] == "no"
    unlinked_live = {**live, "isrcs": []}
    assert fr.adoption_choice(item, {}, [old], acoustids(), always(True), [old, unlinked_live])[0] == "adopt"


def test_original_fields_adopt_via_isrc_marks_the_source():
    api = heptones_api()
    api.searches[YGB][1]["isrcs"] = [ISRC_1995]
    plugin = plugin_with(api, acoustid=acoustid_server({}), acoustid_mode="adopt", follow_versions="all")
    adopted = {**ADOPTED, fr.ORIG_SOURCE_FIELD: "isrc"}
    assert plugin.original_fields(adopt_item(isrc=ISRC_1995)) == adopted
    assert plugin.original_fields(adopt_item(isrc=ISRC_1995, **adopted)) == adopted  # no flip-flop


def test_january_first_in_the_compilation_year_counts_as_doubtful():
    # 2010-01-01 used to look earlier than a compilation from 2010-06; as the year only, it may be the same
    info = album("2010-01-01", year=2010, original=2010, va=True)
    info.update({"month": 6, "day": 1, "original_month": 6, "original_day": 1})
    fr.check_album(info)
    assert fields(info.tracks[0])[fr.DATE_FIELD] == "2010"
    assert fields(info.tracks[0])[fr.SUSPECT_FIELD] == 1



def test_isrc_of_the_own_recording_is_read_from_musicbrainz():
    # the track's beets field `isrc` is empty: the recording lookup must ask for its ISRCs
    api = heptones_api()
    api.searches[YGB][1]["isrcs"] = [ISRC_1995]
    api.recordings[HEPTONES_2025] = {**api.recordings[HEPTONES_2025], "isrcs": [ISRC_1995]}
    plugin = plugin_with(api, acoustid=acoustid_server({}), acoustid_mode="adopt", follow_versions="all")
    assert plugin.original_fields(adopt_item()) == {**ADOPTED, fr.ORIG_SOURCE_FIELD: "isrc"}


def test_a_stored_isrc_adoption_survives_a_search_that_misses_its_source():
    api = heptones_api(search=False)  # the phrase search no longer returns the 1995 recording
    api.recordings[HEPTONES_1995] = {**heptones_1995_rec(), "isrcs": [ISRC_1995]}
    plugin = plugin_with(api, acoustid=acoustid_server({}), acoustid_mode="adopt", follow_versions="all")
    adopted = {**ADOPTED, fr.ORIG_SOURCE_FIELD: "isrc"}
    assert plugin.original_fields(adopt_item(isrc=ISRC_1995, **adopted)) == adopted


def test_an_original_dated_january_first_of_the_own_year_is_not_followed():
    data = {"rmx": {"first_release_date": "2010-06-01", "recording_relations": [rel("remix", "src")]},
            "src": {"first_release_date": "2010-01-01"}, "old": {"first_release_date": "2009-01-01"},
            "rmx2": {"first_release_date": "2010-06-01", "recording_relations": [rel("remix", "old")]}}
    assert fr.find_original(data.get, "rmx", (2010, 6, 1)) is None
    assert fr.find_original(data.get, "rmx2", (2010, 6, 1)) == ("old", "2009")


# resolved suspect marks (v0.5.0): recording_first_release_checked (plugin) and _confirmed (user)

def checked_api(**counts):
    """Heptones without the 1995 recording: the (complete) search has nothing earlier of the same artist and title."""
    api = heptones_api(search=False)
    api.counts.update(counts)
    return api


def test_checked_is_set_when_the_complete_search_has_nothing_earlier(lib, heptones_file, capsys):
    item = heptones_file()
    totals = adopting(checked_api()).fill(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert stored[fr.CHECKED_FIELD] == fr.CHECKED_REASON
    assert (totals["suspect"], totals["checked"], totals["confirmed"], totals["open"]) == (1, 1, 0, 0)
    assert "(suspect, checked: no earlier recording)" in capsys.readouterr().out
    assert not any("CHECKED" in name for name in raw_tag_names(stored))  # database only
    assert adopting(checked_api()).fill(lib, [], pretend=False)["changed"] == 0  # stable


def test_checked_pretend_counts_but_stores_nothing(lib, heptones_file):
    item = heptones_file()
    totals = adopting(checked_api()).fill(lib, [], pretend=True)
    assert totals["checked"] == 1 and totals["changed"] == 1
    assert fr.CHECKED_FIELD not in lib.get_item(item.id).keys()


@pytest.mark.parametrize("case", ["search fails", "search incomplete", "acoustid gave up", "acoustid down"])
@pytest.mark.parametrize("before", [None, fr.CHECKED_REASON])
def test_checked_is_never_set_or_removed_on_an_undecided_answer(lib, heptones_file, case, before):
    item = heptones_file(**({fr.CHECKED_FIELD: before} if before else {}))
    if case == "search fails":
        plugin = adopting(FakeAPI(search_fails=True))
    elif case == "search incomplete":
        plugin = adopting(checked_api(**{YGB: 500}))  # MusicBrainz counts more than it sent
    elif case == "acoustid gave up":
        plugin = adopting(checked_api())
        plugin._acoustid.failures = fr.ACOUSTID_MAX_FAILURES
    else:  # an earlier recording exists, AcoustID cannot be asked
        plugin = plugin_with(heptones_api(), acoustid=acoustid_server({}, fail=OSError("down")), acoustid_mode="adopt")
    plugin.fill(lib, [], pretend=False)
    assert lib.get_item(item.id).get(fr.CHECKED_FIELD) == before


def test_checked_is_not_set_when_an_own_isrc_is_from_an_earlier_year():
    plugin = plugin_with(checked_api(), acoustid_mode="adopt", follow_versions="no")
    assert plugin.original_fields(adopt_item(isrc=ISRC_1995)) == {}
    api = checked_api()  # the ISRC of the own recording at MusicBrainz counts too
    api.recordings[HEPTONES_2025] = {**api.recordings[HEPTONES_2025], "isrcs": [ISRC_1995]}
    plugin = plugin_with(api, acoustid_mode="adopt", follow_versions="no")
    assert plugin.original_fields(adopt_item(**{fr.CHECKED_FIELD: fr.CHECKED_REASON})) == {}  # removed
    assert plugin_with(checked_api(), acoustid_mode="adopt", follow_versions="no").original_fields(
        adopt_item(isrc="JMA012500001")) == CHECKED  # assigned in the own year: no hint


@pytest.mark.parametrize("mode", ["list", "off"])
def test_checked_stays_without_research(mode):
    plugin = plugin_with(checked_api(), acoustid_mode=mode, follow_versions="no")
    assert plugin.original_fields(adopt_item(**CHECKED)) == CHECKED
    assert plugin._api.calls == []


def test_checked_is_removed_when_no_longer_suspect(lib, heptones_file, monkeypatch):
    item = heptones_file(**CHECKED)
    regular = heptones_release()
    regular.va, regular.albumtypes = False, ["album"]
    fr.check_album(regular)
    monkeypatch.setattr(fr.metadata_plugins, "album_for_id", lambda *a: regular)
    totals = adopting(checked_api()).fill(lib, [], pretend=False)
    assert totals["checked"] == 0 and fr.CHECKED_FIELD not in lib.get_item(item.id).keys()


@pytest.mark.parametrize("links, adopted", [(HEPTONES_ACOUSTIDS, True), ({HEPTONES_2025: [HEPTONES_FP]}, False)],
                         ids=["adopted", "earlier recording, no shared AcoustID"])
def test_checked_is_removed_when_an_earlier_recording_now_exists(lib, heptones_file, links, adopted):
    item = heptones_file(**CHECKED)
    totals = adopting(links=links).fill(lib, [], pretend=False)
    stored = lib.get_item(item.id)
    assert fr.CHECKED_FIELD not in stored.keys() and (stored.get(fr.ORIG_SOURCE_FIELD) == "acoustid") is adopted
    assert (totals["dated"], totals["open"]) == ((1, 0) if adopted else (0, 1))  # an adopted date resolves it


@pytest.mark.parametrize("kept", [ADOPTED, CHECKED], ids=["adopted", "checked"])
def test_confirmed_skips_the_research_and_is_never_touched(lib, heptones_file, kept):
    item = heptones_file(**{fr.CONFIRMED_FIELD: 1, fr.RETRY_FIELD: 1, fr.RETRY_REASON_FIELD: "AcoustID HTTP 503",
                            **kept})
    api = heptones_api(search=False)
    totals = plugin_with(api, acoustid_mode="adopt").fill(lib, [], pretend=False)  # no_acoustid: no request allowed
    assert not [c for c in api.calls if c[0] in ("phrase-search", "release")]
    stored = lib.get_item(item.id)
    assert {f: stored.get(f) for f in kept} == kept  # stored values stay as they are
    assert int(stored[fr.CONFIRMED_FIELD]) == 1 and fr.RETRY_FIELD not in stored.keys()  # decided: no longer pending
    assert (totals["suspect"], totals["confirmed"], totals["checked"], totals["open"]) == (1, 1, 0, 0)
    assert "lookup_failed" not in totals and totals["pending"] == 0
    stored.write()
    assert not any("CONFIRMED" in name or "CHECKED" in name for name in raw_tag_names(stored))
    plugin_with(api).remove(lib, [], pretend=False)  # undo removes the plugin's fields, not the user's
    stored = lib.get_item(item.id)
    assert fr.CHECKED_FIELD not in stored.keys() and int(stored[fr.CONFIRMED_FIELD]) == 1


def test_import_sets_checked_and_skips_confirmed_tracks():
    track = TrackInfo(title=YGB, **{fr.DATE_FIELD: "2025", fr.SUSPECT_FIELD: 1})
    item = BeetsItem(title=YGB, mb_trackid=HEPTONES_2025, mb_artistid=HEPTONES, length=154.0, comp=True,
                     data_source="MusicBrainz")
    task = Task([item], [track])
    adopting(checked_api()).imported(None, task)
    assert item[fr.CHECKED_FIELD] == fr.CHECKED_REASON
    api = heptones_api()
    item = BeetsItem(title=YGB, mb_trackid=HEPTONES_2025, mb_artistid=HEPTONES, length=154.0, comp=True,
                     data_source="MusicBrainz", **{fr.CONFIRMED_FIELD: 1})
    plugin_with(api, acoustid_mode="adopt").imported(None, Task([item], [track]))
    assert not [c for c in api.calls if c[0] == "phrase-search"]
    assert int(item[fr.CONFIRMED_FIELD]) == 1 and not item.get(fr.ORIG_DATE_FIELD)


def checked_library_track(lib, tmp_path, **extra):
    """A suspect track without an original whose suspect mark an earlier run resolved (`checked`)."""
    item, folder = library_track(lib, tmp_path)
    for field in (fr.ORIG_DATE_FIELD, fr.ORIG_ID_FIELD):
        del item[field]
    item.update({**CHECKED, **extra})
    item.store()
    media = MediaFile(item.path)
    del media.original_recording_first_release_date
    media.save()
    assert file_tags(item) == ("1999", None)
    return item, folder


def song_api(searches=(), search_fails=False):
    song = {"title": "Song", "first_release_date": "2000"}
    return FakeAPI(searches={"Song": list(searches)}, recordings={"oldrec": song, "newrec": song},
                   releases={"cand": [release("lp", "Official", "1985")]}, search_fails=search_fails)


@pytest.mark.parametrize("case, kept", [
    ("search fails", True),  # undecided: beets' re-import bookkeeping brings the stored mark back
    ("acoustid list", True),  # no research
    ("nothing earlier", True),  # decided afresh
    ("earlier recording", False),  # a definite answer that no longer supports it
])
def test_reimport_keeps_or_removes_checked(lib, tmp_path, run_import, case, kept):
    _, folder = checked_library_track(lib, tmp_path)
    earlier = [search_rec("cand", "1985", "Song", 100, ("a",))] if case == "earlier recording" else []
    plugin_with(song_api(earlier, search_fails=case == "search fails"),
                acoustid=acoustid_server({"oldrec": ["fp"], "cand": ["other"]}),
                acoustid_mode="list" if case == "acoustid list" else "adopt", follow_versions="no")
    info = release_info("2000")
    info.tracks[0].track_id = "oldrec"
    new = run_import(info, paths=[folder])
    assert int(new[fr.SUSPECT_FIELD]) == 1
    assert new.get(fr.CHECKED_FIELD) == (fr.CHECKED_REASON if kept else None)
    assert not any("CHECKED" in name for name in raw_tag_names(new))


@pytest.mark.parametrize("case", ["another recording", "no longer suspect"])
def test_reimport_removes_checked_when_undecided_but_no_longer_backed(lib, tmp_path, run_import, case):
    _, folder = checked_library_track(lib, tmp_path)
    plugin_with(song_api(search_fails=True), acoustid_mode="adopt", follow_versions="no")  # undecided
    info = release_info("1990" if case == "no longer suspect" else "2000")  # 1990: earlier than the compilation
    if case == "no longer suspect":
        info.tracks[0].track_id = "oldrec"
    new = run_import(info, paths=[folder])
    assert new.mb_trackid == ("newrec" if case == "another recording" else "oldrec")
    assert bool(new.get(fr.SUSPECT_FIELD)) is (case == "another recording") and fr.CHECKED_FIELD not in new.keys()


def test_reimport_of_a_confirmed_track_skips_the_research_and_keeps_the_mark(lib, tmp_path, run_import):
    _, folder = checked_library_track(lib, tmp_path, **{fr.CONFIRMED_FIELD: 1})
    api = song_api([search_rec("cand", "1985", "Song", 100, ("a",))])
    plugin_with(api, acoustid_mode="adopt", follow_versions="no")  # no_acoustid: no request allowed
    info = release_info("2000")
    info.tracks[0].track_id = "oldrec"
    new = run_import(info, paths=[folder])
    assert not [c for c in api.calls if c[0] == "phrase-search"]
    assert int(new[fr.CONFIRMED_FIELD]) == 1 and new[fr.CHECKED_FIELD] == fr.CHECKED_REASON


@pytest.mark.parametrize("date, track_id, kept", [("2025", HEPTONES_2025, True), ("1995", HEPTONES_2025, False),
                                                  ("2025", "other-recording", False)])
def test_mbsync_keeps_checked_only_for_the_same_doubtful_recording(lib, date, track_id, kept):
    plugin_with(acoustid_mode="adopt")
    item = BeetsItem(title=YGB, mb_trackid=HEPTONES_2025, mb_releasetrackid="rt", comp=True,
                     data_source="MusicBrainz", **{fr.DATE_FIELD: "2025", fr.SUSPECT_FIELD: 1, **CHECKED})
    lib.add_album([item])
    mbsync(item, TrackInfo(title=YGB, track_id=track_id, release_track_id="rt", **{fr.DATE_FIELD: date}))
    assert (item.get(fr.CHECKED_FIELD) == fr.CHECKED_REASON) is kept


def test_worklist_marks_checked_and_confirmed_tracks(capsys):
    item = Item(artist="A", title="T", album="Hits", mb_trackid="r", **{fr.SUSPECT_FIELD: 1, **CHECKED})
    fr.FirstReleaseDatePlugin._header("D", item)
    fr.FirstReleaseDatePlugin._header("D", Item(item, **{fr.CONFIRMED_FIELD: 1}))
    out = capsys.readouterr().out
    assert "(checked: no earlier recording)" in out and "(confirmed)" in out


def test_open_suspect_query_from_the_readme(lib):
    plugin_with()
    for title, extra in [("open", {}), ("checked", CHECKED), ("confirmed", {fr.CONFIRMED_FIELD: 1}),
                         ("dated", {fr.ORIG_DATE_FIELD: "1969"}), ("not suspect", None)]:
        item = BeetsItem(title=title)
        if extra is not None:
            item.update({fr.SUSPECT_FIELD: 1, **extra})
        lib.add(item)
    query = ("recording_first_release_suspect:1 ^recording_first_release_checked::. "
             "^recording_first_release_confirmed:1 ^original_recording_first_release_date::.")
    assert [i.title for i in lib.items(query)] == ["open"]


@pytest.mark.parametrize("title, artists", [(YGB + " (single version)", (HEPTONES,)), (YGB, (HEPTONES, "other-artist"))],
                         ids=["other title notes", "further artist credited"])
def test_checked_is_not_set_when_a_related_earlier_recording_exists(title, artists):
    """Review 06.12.2026: the empty pool alone (exactly the same artists and full title) is not "nothing earlier" -
    an earlier recording of the same song with other title notes or credits makes the year doubtful."""
    api = checked_api()
    api.searches[YGB] = [*api.searches[YGB], search_rec("early-related", "1970", title, 150000, artists)]
    plugin = plugin_with(api, acoustid=acoustid_server({}), acoustid_mode="adopt", follow_versions="no")
    assert plugin.original_fields(adopt_item()) == {}


def test_a_check_mark_decided_on_reimport_onto_another_recording_stays(lib, tmp_path, run_import):
    """Review 06.12.2026: reapply removed a mark this run had just decided when the old row was another recording."""
    item, folder = library_track(lib, tmp_path)
    for field in (fr.ORIG_DATE_FIELD, fr.ORIG_ID_FIELD):
        del item[field]
    item.store()
    plugin_with(song_api([]), acoustid=acoustid_server({}), acoustid_mode="adopt", follow_versions="no")
    info = release_info("2000")
    info.tracks[0].track_id = "newrec"
    assert run_import(info, paths=[folder]).get(fr.CHECKED_FIELD) == fr.CHECKED_REASON
