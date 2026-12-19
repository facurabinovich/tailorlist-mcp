"""Listening history (plan 11): reading the Extended Streaming History, storing, matching, the views, and the
filters, facts and tools around them. Synthetic files and temp caches only (never Facu's file or the real cache)."""
import json
import zipfile

import pytest

from tailorlist_mcp import drafts, facts, history_import, listening, queries, server, store
from tailorlist_mcp.history_import import HistoryError

DIR = "Spotify Extended Streaming History/"


def _play(ts, tid, name, artist, ms=200_000, **extra):
    row = {"ts": ts, "ms_played": ms, "spotify_track_uri": f"spotify:track:{tid}", "master_metadata_track_name": name,
           "master_metadata_album_artist_name": artist, "master_metadata_album_album_name": f"Album of {name}",
           "spotify_episode_uri": None, "episode_name": None, "audiobook_uri": None, "reason_start": "trackdone",
           "reason_end": "trackdone", "shuffle": False, "skipped": False, "incognito_mode": False,
           "ip_addr": "203.0.113.9", "conn_country": "AR", "platform": "android", "offline": False}
    row.update(extra)
    return row


def _history_rows():
    rows = [
        # t1 saved, played 3 times; two same-second rows that differ (both kept) and one exact copy (collapsed)
        _play("2019-03-01T10:00:00Z", "t1", "Alpha", "Art A"),
        _play("2019-03-01T10:00:00Z", "t1", "Alpha", "Art A", ms=227, reason_end="backbtn"),
        _play("2019-03-02T10:00:00Z", "t1", "Alpha", "Art A"),
        _play("2019-03-02T10:00:00Z", "t1", "Alpha", "Art A"),
        _play("2024-05-01T10:00:00Z", "t1", "Alpha", "Art A"),
        # n2 is the version Spotify plays now of saved t2 (level 2)
        _play("2020-01-01T10:00:00Z", "n2", "Beta", "Art B"),
        # x3 is another release of saved t3 "Gamma - Remastered 2011" by the same artist (level 3)
        _play("2020-01-02T10:00:00Z", "x3", "Gamma", "Art C"),
        # x4: a compilation, album artist "Various Artists", one loaded candidate (level 3)
        _play("2020-01-03T10:00:00Z", "x4", "Delta", "Various Artists"),
        # u1: never saved, played 12 times in 2019 and skipped 6 times: not saved, forgotten, skipped
        *[_play(f"2019-06-{d:02d}T10:00:00Z", "u1", "Unsaved", "Art U") for d in range(1, 13)],
        *[_play(f"2019-07-{d:02d}T10:00:00Z", "u1", "Unsaved", "Art U", ms=5000, reason_end="fwdbtn") for d in range(1, 7)],
        # dropped: an episode, a private-session play, a row with no name
        {**_play("2021-01-01T10:00:00Z", "e1", "Ep", "Show"), "spotify_track_uri": None, "spotify_episode_uri": "spotify:episode:e1",
         "episode_name": "Ep"},
        _play("2021-01-02T10:00:00Z", "t1", "Alpha", "Art A", incognito_mode=True),
        _play("2021-01-03T10:00:00Z", "t1", None, "Art A"),
    ]
    return rows


def _zip(path, rows, extra_files=None):
    with zipfile.ZipFile(path, "w") as zf:
        half = len(rows) // 2
        zf.writestr(DIR + "Streaming_History_Audio_2019.json", json.dumps(rows[:half]))
        zf.writestr(DIR + "Streaming_History_Audio_2019-2024_3.json", json.dumps(rows[half:]))
        zf.writestr(DIR + "Streaming_History_Video_2023.json", json.dumps([_play("2023-01-01T10:00:00Z", "v", "Video", "V")]))
        zf.writestr(DIR + "ReadMeFirst_ExtendedStreamingHistory.pdf", b"%PDF")
        for name, data in (extra_files or {}).items():
            zf.writestr(name, data)
    return path


def _row(tid, name, artist, current_id=None):
    return {"track": {"id": tid, "name": name, "album": f"Album {tid}", "album_id": f"al{tid}", "release_date": "2000-01-01",
                      "duration_ms": 180000, "explicit": 0, "popularity": 50, "isrc": None,
                      "url": f"https://open.spotify.com/track/{tid}"},
            "artists": [(f"id_{artist}", artist)], "added_at": "2024-01-01T10:00:00Z"}


def _save(c, pid, name, rows):
    meta = {"id": pid, "name": name, "owner": {"id": "me"}, "snapshot_id": "s", "followers": None,
            "external_urls": {"spotify": f"https://open.spotify.com/playlist/{pid}"}}
    store.save_playlist(c, meta, rows, 0)


@pytest.fixture
def conn(tmp_path):
    c = store.connect(tmp_path / "cache.db")
    yield c
    c.close()


@pytest.fixture
def library(conn):
    _save(conn, "p1", "Mix", [_row("t1", "Alpha", "Art A"), _row("t2", "Beta", "Art B"),
                              _row("t3", "Gamma - Remastered 2011", "Art C"), _row("t5", "Epsilon", "Art E")])
    _save(conn, "p2", "Comp", [_row("t4", "Delta", "Art D"), _row("t5", "Epsilon", "Art E")])
    store.save_artist_details(conn, [{"id": f"id_Art {x}", "genres": ["rock"], "popularity": 1} for x in "ABCDE"])
    conn.execute("UPDATE tracks SET current_id = 'n2' WHERE id = 't2'")
    conn.commit()
    return conn


@pytest.fixture
def imported(library, tmp_path):
    history_import.import_history(library, _zip(tmp_path / "my_spotify_data.zip", _history_rows()), now=1)
    return library


# ---------------------------------------------------------------- reading and storing

def test_import_keeps_whole_plays_and_drops_the_rest(library, tmp_path):
    r = history_import.import_history(library, _zip(tmp_path / "d.zip", _history_rows()), now=1)
    assert r.files == 2 and r.rows_read == len(_history_rows())
    assert r.rows_added == 25     # 26 track rows, one exact copy collapsed
    assert r.dropped == {"episode": 1, "private session": 1, "no name or time": 1, "already imported or exact copies": 1}
    assert library.execute("SELECT COUNT(*) FROM plays WHERE track_id = 't1'").fetchone()[0] == 4
    cols = {row[1] for row in library.execute("PRAGMA table_info(plays)")} | {row[1] for row in library.execute("PRAGMA table_info(played_tracks)")}
    assert not cols & {"ip_addr", "conn_country", "platform"}
    assert library.execute("SELECT SUM(skipped) FROM plays WHERE track_id = 'u1'").fetchone()[0] == 6


def test_importing_again_adds_nothing(imported, tmp_path):
    r = history_import.import_history(imported, _zip(tmp_path / "again.zip", _history_rows()), now=2)
    assert r.rows_added == 0
    assert imported.execute("SELECT COUNT(*) FROM history_imports").fetchone()[0] == 2


def test_a_folder_and_a_single_file_work(conn, tmp_path):
    folder = tmp_path / "unzipped" / "Spotify Extended Streaming History"
    folder.mkdir(parents=True)
    (folder / "Streaming_History_Audio_2020.json").write_text(json.dumps([_play("2020-01-01T00:00:00Z", "a", "A", "B")]))
    assert history_import.import_history(conn, tmp_path / "unzipped").rows_added == 1
    assert history_import.import_history(conn, folder / "Streaming_History_Audio_2020.json").rows_added == 0


def test_the_account_export_is_refused_with_how_to_ask(conn, tmp_path):
    z = tmp_path / "account.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Spotify Account Data/StreamingHistory_music_0.json", "[]")
    with pytest.raises(HistoryError, match="no track IDs.*spotify.com/account/privacy"):
        history_import.import_history(conn, z)


def test_nothing_found_unsafe_names_and_missing_paths_are_refused(conn, tmp_path):
    empty = tmp_path / "other.zip"
    with zipfile.ZipFile(empty, "w") as zf:
        zf.writestr("hello.txt", "hi")
    with pytest.raises(HistoryError, match="No Extended streaming history"):
        history_import.import_history(conn, empty)
    bad = _zip(tmp_path / "bad.zip", _history_rows(), {"../evil/Streaming_History_Audio_x.json": "[]"})
    with pytest.raises(HistoryError, match="unsafe"):
        history_import.import_history(conn, bad)
    with pytest.raises(HistoryError, match="Nothing at"):
        history_import.import_history(conn, tmp_path / "nope.zip")
    assert not store.has_history(conn)


def test_local_path_strips_quotes():
    assert str(history_import.local_path('"/tmp/x.zip"')) == "/tmp/x.zip"


# ---------------------------------------------------------------- matching and stats

def test_matching_levels(imported):
    m = listening.match(imported)
    assert m.to_loaded == {"t1": "t1", "n2": "t2", "x3": "t3", "x4": "t4"}
    assert m.level == {"t1": 1, "n2": 2, "x3": 3, "x4": 3}
    stats = listening.play_stats(imported)
    assert stats.loc["t1", "plays"] == 3 and stats.loc["t1", "starts"] == 4
    assert "t5" not in stats.index and "u1" not in stats.index


def test_periods(imported):
    assert listening.play_stats(imported, "2019").loc["t1", "plays"] == 2
    assert listening.play_stats(imported, "2020-2024").loc["t1", "plays"] == 1
    start, end, label = listening.period_bounds(imported, "last_12_months")
    assert start.startswith("2023-05-01") and end is None and "last 12 months" in label
    with pytest.raises(queries.QueryError, match="Unknown period"):
        listening.period_bounds(imported, "yesterday")


# ---------------------------------------------------------------- views

def test_views(imported):
    lh = listening.listening_history
    summary = lh(imported, "summary")
    assert "2019-03-01 to 2024-05-01" in summary and "Top songs:" in summary and "Unsaved" in summary
    assert "1 by the same Spotify ID, 1 through the version Spotify plays now, 2 by song name" in summary
    assert "Liked Songs is not loaded" in summary
    top = lh(imported, "top_tracks")
    assert top.index("Unsaved") < top.index("Alpha") and "not saved" in top and "Chart:" in top
    assert "u1" in lh(imported, "not_saved") and "Alpha" not in lh(imported, "not_saved")
    never = lh(imported, "never_played")
    assert "1 of 5 unique songs" in never and "no play of 30 s or more in your history (2019-03 to 2024-05)" in never
    assert "Epsilon" in lh(imported, "never_played", playlist="Comp")
    assert "Unsaved" in lh(imported, "forgotten") and "Alpha" not in lh(imported, "forgotten")
    skipped = lh(imported, "skipped")
    assert "Unsaved | Art U | 18 | 6 | 33" in skipped and "Mix | 6 | 0 | 0" in skipped and "Comp |" not in skipped
    ranked = lh(imported, "playlists_ranked")
    assert ranked.index("Mix") < ranked.index("Comp")
    by_year = lh(imported, "by_year")
    assert "2019 | 14 |" in by_year and "Unsaved (Art U)" in by_year
    with pytest.raises(queries.QueryError, match="Unknown view"):
        lh(imported, "everything")


def test_without_a_history_the_tools_say_how_to_get_one(library):
    with pytest.raises(queries.QueryError, match="spotify.com/account/privacy"):
        listening.listening_history(library)
    with pytest.raises(queries.QueryError, match="No listening history"):
        queries.find_tracks(library, queries.Filters(plays_max=0))
    with pytest.raises(queries.QueryError, match="No listening history"):
        queries.collection_stats(library, "playlist", metrics=["plays"])
    assert "Plays" not in queries.find_tracks(library)


# ---------------------------------------------------------------- filters, stats, pool, facts

def test_filters_sorts_and_metrics(imported):
    never = queries.find_tracks(imported, queries.Filters(plays_max=0))
    assert never.startswith("1 unique tracks match (plays<=0)") and "Epsilon" in never
    by_plays = queries.find_tracks(imported, sort="plays")
    assert "| Plays | Last played |" in by_plays and by_plays.index("Alpha") < by_plays.index("Beta")
    recent = queries.find_tracks(imported, queries.Filters(played_since="2024"))
    assert recent.startswith("1 unique tracks match") and "Alpha" in recent
    old = queries.find_tracks(imported, queries.Filters(not_played_since="2024"))
    assert old.startswith("4 unique tracks match")
    stats = queries.collection_stats(imported, "playlist", metrics=["plays", "minutes_played"])
    assert "Mix | 5 |" in stats and "Comp | 1 |" in stats and "imported listening history" in stats


def test_group_pool_plays_max(imported):
    pool, counts = drafts.build_pool(imported, drafts.GroupFilters(plays_max=0))
    assert list(pool["track_id"]) == ["t5"] and counts["after_plays"] == 1 and "plays<=0" in counts["filters"]


def test_facts_with_a_history(imported):
    text = facts.fun_facts(imported, limit=21)
    assert "Your most played song: \"Unsaved\" by Art U is your most played song: 12 plays since 2019" in text
    assert "Saved, never played: 20% of your saved songs (1 of 5)" in text
    assert "The song you skip" not in text      # 6 of 18 starts is under the 50% line
    assert "Your biggest listening year: 2019" in text


def test_facts_without_a_history_are_unchanged(library):
    assert "most played" not in facts.fun_facts(library, limit=21)


# ---------------------------------------------------------------- tools

@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("TAILORLIST_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("TAILORLIST_OPEN_BROWSER", "0")
    (tmp_path / "home").mkdir()
    return tmp_path


def test_tools_import_view_and_forget(home):
    assert "spotify.com/account/privacy" in server.import_listening_history("")
    out = server.import_listening_history(str(_zip(home / "data.zip", _history_rows())))
    assert "25 new plays stored" in out and "Never the IP" in out and "Load playlists to cross" in out
    assert "Most played songs" in server.listening_history("top_tracks")
    assert server.forget_listening_history() == "Listening history deleted (25 plays)."
    assert server.forget_listening_history() == "There was no listening history."
    from mcp.server.mcpserver.exceptions import ToolError
    with pytest.raises(ToolError, match="No listening history"):
        server.listening_history()
    with pytest.raises(ToolError, match="Nothing at"):
        server.import_listening_history(str(home / "missing.zip"))


def test_unloading_playlists_keeps_the_history(imported):
    store.remove_playlists(imported, ["p1", "p2"])
    assert store.has_history(imported)


def test_never_played_fact_under_one_percent():
    import pandas as pd
    uniq = pd.DataFrame({"track_id": [f"t{i}" for i in range(200)]})
    h = facts.History(pd.DataFrame(), pd.Series({f"t{i}": 3 for i in range(1, 200)}), pd.DataFrame(), "2016-02-05")
    fact = facts.never_played_share(facts.Ctx(uniq, uniq, uniq, 2026, h))
    assert fact.text.startswith("Only 1 of your 200 saved songs has no play")
