"""Tests für firstreleasedate: Datum übernehmen, Unmögliches verwerfen, Zweifelhaftes markieren.

Lauf: `pip install -e .[dev]` und dann `python -m pytest` (ohne Netz, ohne eigene Library;
`tests/conftest.py` setzt ein leeres, temporäres BEETSDIR).
"""

import pytest
from beets.autotag.hooks import AlbumInfo, TrackInfo

from beetsplug import firstreleasedate as fr


@pytest.mark.parametrize("raw, expected", [
    ("1984-11-13", (1984, 11, 13)), ("1985-07", (1985, 7, 0)), ("1985", (1985, 0, 0)),
    ("", None), (None, None), ("1850", None), ("1984-13", None), ("irgendwas", None),
])
def test_parse_date(raw, expected):
    assert fr.parse_date(raw) == expected


def test_extract_takes_the_musicbrainz_field_and_nothing_else():
    assert fr.FirstReleaseDatePlugin.extract({"first_release_date": "1984-11-13", "title": "x"}) == {
        fr.DATE_FIELD: "1984-11-13"}
    assert fr.FirstReleaseDatePlugin.extract({"first_release_date": "1985"}) == {fr.DATE_FIELD: "1985"}
    assert fr.FirstReleaseDatePlugin.extract({"title": "ohne Datum"}) == {}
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
    assert fields(info.tracks[1])[fr.SUSPECT_FIELD] == 1  # = Jahr des Samplers: vermutlich nicht zusammengeführt
    assert fields(info.tracks[2]) == {}  # nach dem eigenen Release: unmöglich


def test_normal_album_drops_dates_after_the_original_album():
    info = album("1983-05-21", "1973", "1972", year=1993, original=1973, va=False)
    fr.check_album(info)
    assert fields(info.tracks[0]) == {}  # CD-Track „erst“ 1983 → Rückfall auf das Originalalbum
    assert fields(info.tracks[1])[fr.DATE_FIELD] == "1973"
    assert fields(info.tracks[2])[fr.DATE_FIELD] == "1972"  # Single vor dem Album: bleibt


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
    assert fr.candidates(item, results) == [("orig", "1984-11-12", 1, ""), ("nolen", "1985", None, "")]


def test_case_of_follows_the_musicbrainz_rules():
    assert "Zusammenführen" in fr.case_of(True, "2011 remaster")[1]
    assert "edit of" in fr.case_of(True, "radio edit")[1]
    assert "remix of" in fr.case_of(True, "2007 remix")[1]
    assert "NUR wenn identisch" in fr.case_of(False, "")[1]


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
    assert fr.find_original(DATA.get, "radioedit", (1999, 0, 0)) == ("orig", "1980-03-28")  # zwei Schritte


def test_find_original_ignores_other_links_backward_links_and_later_sources():
    assert fr.find_original(DATA.get, "orig", (1980, 3, 28)) is None  # Rückrichtung = „hat Remix“
    assert fr.find_original(DATA.get, "live", (1990, 0, 0)) is None
    assert fr.find_original(DATA.get, "loop_a", (2001, 0, 0)) is None  # Quelle später, Schleife endet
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
    plugin._lookup = lambda rid: data.get(rid, {})
    assert plugin.original_fields({"mb_trackid": "mama2007", fr.DATE_FIELD: "2007-10-01"}) == {fr.UNLINKED_FIELD: 1}
    assert plugin.original_fields({"mb_trackid": "mama1983", fr.DATE_FIELD: "1983-08-22"}) == {}


def test_years_are_computed_from_the_dates():
    assert fr.year_of("1984-11-13") == 1984 and fr.year_of("1985") == 1985
    assert fr.year_of(None) == 0 and fr.year_of("") == 0
    assert fr.YearType().format(0) == "" and fr.YearType().format(1984) == "1984"
    plugin = fr.FirstReleaseDatePlugin()
    item = {fr.DATE_FIELD: "1980-03-28", fr.ORIG_DATE_FIELD: "1975"}
    assert plugin.template_fields[fr.YEAR_FIELD](Item(item)) == 1980
    assert plugin.template_fields[fr.ORIG_YEAR_FIELD](Item(item)) == 1975
    assert plugin.template_fields[fr.YEAR_FIELD](Item({})) == 0


def test_evidence_classes_are_honest():
    item = Item(title="Never Surrender", **{fr.DATE_FIELD: "2019-07-05"})
    assert fr.evidence_class(item, {}, [{"first_release_date": "1985"}], [], False) == "A"
    assert fr.evidence_class(item, {}, [], [("x", "1985", 1, "")], False) == "B1"
    assert fr.evidence_class(item, {}, [], [("x", "1985", 4, "")], False) == "B2"
    assert fr.evidence_class(item, {}, [], [("x", "2019-05", 0, "")], False) == "E"  # Vorab-Single
    assert fr.evidence_class(item, {}, [], [], False) == "D"
    assert fr.evidence_class(Item(title="Song (live)", **{fr.DATE_FIELD: "2019"}), {}, [], [("x", "1985", 1, "")],
                             False) == "C"
    assert fr.evidence_class(item, {}, [], [], True) == "V"
