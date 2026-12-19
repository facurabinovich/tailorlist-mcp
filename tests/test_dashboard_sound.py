"""The dashboards' sound and listening-history sections (plan 05): same numbers as audio_profile and
listening_history, one Match per dashboard, the tool result without the mood map's points. Hand-made temp
caches only (never the real cache)."""
import json

import pytest

from tailorlist_mcp import audio, dashboard, listening, store

from test_audio import _fill, _row as _audio_row, _save as _audio_save, lib  # noqa: F401 (fixture)
from test_listening import imported, library, conn  # noqa: F401 (fixtures)


def _table_rows(text: str, first_header: str) -> dict[str, list[str]]:
    """The rows of the text table whose header starts with first_header, keyed by their first cell."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(first_header + " | "))
    rows = {}
    for line in lines[start + 1:]:
        if " | " not in line:
            break
        cells = line.split(" | ")
        rows[cells[0]] = cells[1:]
    return rows


# ---------------------------------------------------------------- sound

def test_overview_sound_equals_audio_profile(lib):
    d = dashboard.overview_data(lib)
    a = d["audio"]
    json.dumps(d)
    assert (a["with_audio"], a["total"]) == (42, 48)
    profile = _table_rows(audio.audio_profile(lib), "Feature")
    for m in a["means"]:
        assert f"{m['value']:.2f}" == profile[m["feature"]][0]
    assert f"{a['tempo']:.1f}" == profile["Tempo"][0] and f"{a['loudness']:.1f}" == profile["Loudness"][0]
    moods = _table_rows(audio.audio_profile(lib), "Mood")
    assert [(q["name"], str(q["tracks"])) for q in a["moods"]] == [(k, v[0]) for k, v in moods.items()]
    assert sum(q["tracks"] for q in a["moods"]) == 42
    summary = dashboard.model_summary(d)
    assert "Sound: energy" in summary and "(42 of 48 tracks have audio features)" in summary


def test_without_features_the_overview_says_how_and_the_playlist_has_no_sound(tmp_path):
    c = store.connect(tmp_path / "cache.db")
    _audio_save(c, 1, "Big", ["a", "b"])
    d = dashboard.overview_data(c)
    assert d["audio"] is None and d["history"] is None
    assert "fetch_audio_features" in dashboard.model_summary(d)
    p = dashboard.playlist_data(c, "Big")
    assert p["audio"] is None and p["history"] is None
    assert "Sound against" not in dashboard.playlist_summary(p)
    c.close()


def test_playlist_sound_against_the_collection(lib):
    _audio_save(lib, 4, "Third", ["s0", "s1", "b00", "b01"])      # a third playlist with features: "similar" has rows
    p = dashboard.playlist_data(lib, "Big")
    a = p["audio"]
    json.dumps(p)
    assert (a["with_audio"], a["total"]) == (36, 40)                # partial coverage
    coll = {m["key"]: m["value"] for m in dashboard.overview_data(lib)["audio"]["means"]}
    assert all(row["collection"] == coll[row["key"]] for row in a["profile"])
    assert a["extremes"]["fastest"]["value"] == "165 BPM"           # b35: 60 + 3 * 35
    assert a["extremes"]["slowest"]["value"] == "60 BPM"
    assert a["mood_points_total"] == 36 == len(a["mood_points"])
    assert [s["name"] for s in a["similar"]] and all(0 < s["percent"] <= 100 for s in a["similar"])
    assert "Big" not in [s["name"] for s in a["similar"]] and "Bare" not in [s["name"] for s in a["similar"]]
    assert "Sound against the collection (36 of 40" in dashboard.playlist_summary(p)
    assert dashboard.playlist_data(lib, "Bare")["audio"] is None    # no track with features


def test_mood_points_count_each_track_once(lib):
    _audio_save(lib, 5, "Twice", ["s0", "s0", "s1"])
    a = dashboard.playlist_data(lib, "Twice")["audio"]
    assert a["mood_points_total"] == 2 and sum(q["tracks"] for q in a["moods"]) == 2


def test_liked_songs_has_no_similar_section(lib):
    store.save_playlist(lib, {"id": store.LIKED_ID, "name": store.LIKED_NAME, "snapshot_id": "s"},
                        [_audio_row("s2"), _audio_row("b05")], 0)
    a = dashboard.playlist_data(lib, "liked")["audio"]
    assert a["similar"] == [] and a["with_audio"] == 2
    big = dashboard.playlist_data(lib, "Big")["audio"]
    assert store.LIKED_NAME not in [s["name"] for s in big["similar"]]


def test_tool_result_is_the_full_data_trimmed(lib):
    _audio_save(lib, 6, "Long", [f"b{i:02d}" for i in range(36)] * 2)        # 72 entries, more than the result carries
    full = dashboard.playlist_data(lib, "Long")
    res = dashboard.playlist_result(full)
    assert "mood_points" not in res["audio"] and res["audio"]["mood_points_total"] == 36
    assert "mood_points" in full["audio"]                                     # the trim copies, it doesn't change the page's data
    old = dashboard.playlist_data(lib, "Long", track_limit=dashboard.TRACKS_IN_RESULT,
                                  decade_limit=dashboard.DECADE_TRACKS_IN_RESULT)
    assert {k: v for k, v in res.items() if k != "audio"} == {k: v for k, v in old.items() if k != "audio"}
    assert len(json.dumps(res)) < len(json.dumps(full))


# ---------------------------------------------------------------- listening history

def test_overview_history_equals_the_listening_views(imported):
    h = dashboard.overview_data(imported)["history"]
    json.dumps(h)
    summary = listening.listening_history(imported, "summary")
    assert f"{h['plays']:,} plays of 30 s or more ({h['starts']:,} started), {h['hours']:,} hours" in summary
    assert f"{h['saved_share']:.0f}% of these plays" in summary
    assert [t["name"] for t in h["top_tracks"]] == list(_table_rows(summary, "#").get(str(i), [None])[0]
                                                         for i in range(1, len(h["top_tracks"]) + 1))
    by_year = _table_rows(listening.listening_history(imported, "by_year"), "Year")
    assert [(str(y["year"]), f"{y['plays']:,}") for y in h["by_year"]] == [(k, v[0]) for k, v in by_year.items()]
    ranked = _table_rows(listening.listening_history(imported, "playlists_ranked"), "#")
    assert [(p["name"], str(p["plays"])) for p in h["playlists"]] == [(v[0], v[2]) for v in ranked.values()]
    assert "Listening history:" in dashboard.model_summary(dashboard.overview_data(imported))


def test_playlist_history_is_its_ranking_row(imported):
    p = dashboard.playlist_data(imported, "Mix")
    h = p["history"]
    ranked = {v[0]: v for v in _table_rows(listening.listening_history(imported, "playlists_ranked"), "#").values()}
    assert (str(h["songs"]), str(h["plays"]), f"{h['per_song']:.1f}") == tuple(ranked["Mix"][1:4])
    assert h["top_tracks"][0]["name"] == "Alpha" and h["last_played"] == "2024-05-01"
    assert "its songs were played" in dashboard.playlist_summary(p)


def test_a_playlist_with_no_played_song(imported):
    _audio_save(imported, 7, "Quiet", ["zz"])
    h = dashboard.playlist_data(imported, "Quiet")["history"]
    assert (h["plays"], h["never_pct"], h["last_played"], h["top_tracks"]) == (0, 100.0, None, [])


def test_matching_runs_once_per_dashboard(imported, monkeypatch):
    calls = []
    real = listening.match

    def counting(conn):
        calls.append(1)
        return real(conn)

    monkeypatch.setattr(listening, "match", counting)
    dashboard.overview_data(imported)
    assert len(calls) == 1
    calls.clear()
    dashboard.playlist_data(imported, "Mix")
    assert len(calls) == 1


def test_without_a_history_no_section(library):
    assert dashboard.overview_data(library)["history"] is None
    assert dashboard.playlist_data(library, "Mix")["history"] is None
    assert "Listening history" not in dashboard.model_summary(dashboard.overview_data(library))
