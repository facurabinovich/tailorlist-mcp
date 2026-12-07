"""Audio features in the cache: the store functions and the background fill (fake client, tmp db)."""
import sqlite3

import pytest

from tailorlist_mcp import audio_fill, store
from tailorlist_mcp.sources.reccobeats import ReccoBeatsError
from test_musicbrainz import Clock

PL1, PL2 = "A" * 22, "B" * 22
FEATURES = {"energy": 0.8, "acousticness": 0.1, "valence": 0.5, "danceability": 0.6, "speechiness": 0.05,
            "instrumentalness": 0.0, "liveness": 0.1, "loudness": -5.0, "tempo": 120.0, "key": 3, "mode": 1}


def _row(tid):
    return {"track": {"id": tid, "name": "S" + tid, "album": "A", "album_id": "a", "release_date": "2000",
                      "duration_ms": 1000, "explicit": 0, "popularity": 1, "isrc": None, "url": None},
            "artists": [("ar" + tid, "Artist " + tid)], "added_at": None}


@pytest.fixture
def conn(tmp_path):
    c = store.connect(tmp_path / "cache.db")
    store.save_playlist(c, {"id": PL1, "name": "One", "snapshot_id": "s"}, [_row(t) for t in ("t1", "t2", "t3")], 0)
    store.save_playlist(c, {"id": PL2, "name": "Two", "snapshot_id": "s"}, [_row(t) for t in ("t1", "t4")], 0)
    yield c
    c.close()


class FakeRB:
    def __init__(self, known=(), fail_calls=()):
        self.known, self.fail_calls, self.calls = set(known), set(fail_calls), []

    def audio_features(self, ids):
        self.calls.append(list(ids))
        if len(self.calls) in self.fail_calls:
            raise ReccoBeatsError("429")
        return {i: dict(FEATURES) for i in ids if i in self.known}


def _fill(fake):
    clock = Clock()
    return audio_fill.AudioFill(client_factory=lambda: fake, clock=clock.time, run_in_thread=False), clock


def test_candidates_most_playlists_first_and_counts(conn):
    rows = store.audio_candidates(conn, 1000, 100)
    assert [r["id"] for r in rows] == ["t1", "t2", "t3", "t4"]           # t1 is in two playlists
    assert store.audio_counts(conn, 1000, 100) == {"total": 4, "checked": 0, "found": 0, "pending": 4}


def test_save_and_missing_are_retried_only_after_the_window(conn):
    store.save_audio(conn, [{"track_id": "t1", "status": "ok", "via": "id", **FEATURES},
                            {"track_id": "t2", "status": "missing"}], now=1000)
    row = conn.execute("SELECT * FROM audio_features WHERE track_id = 't1'").fetchone()
    assert row["energy"] == 0.8 and row["key"] == 3 and row["via"] == "id"
    assert [r["id"] for r in store.audio_candidates(conn, 1050, 100)] == ["t3", "t4"]
    assert [r["id"] for r in store.audio_candidates(conn, 1101, 100)] == ["t2", "t3", "t4"]
    assert store.audio_counts(conn, 1050, 100) == {"total": 4, "checked": 2, "found": 1, "pending": 2}


def test_prune_drops_features_of_tracks_that_left_the_cache(conn):
    store.save_audio(conn, [{"track_id": "t4", "status": "ok", **FEATURES}, {"track_id": "t1", "status": "ok", **FEATURES}], 1)
    store.remove_playlists(conn, [PL2])                                   # t4 only lived there
    assert [r[0] for r in conn.execute("SELECT track_id FROM audio_features")] == ["t1"]


def test_fill_asks_in_batches_saves_ok_and_missing_and_is_not_asked_again(conn):
    fake = FakeRB(known={"t1", "t3"})
    fill, _ = _fill(fake)
    status = fill.start(conn)
    assert fake.calls == [["t1", "t2", "t3", "t4"]]
    assert (status["total"], status["checked"], status["found"], status["pending"]) == (4, 4, 2, 0)
    assert (fill.processed, fill.hits) == (4, 2)
    fill.start(conn)
    assert len(fake.calls) == 1                                           # nothing pending: no new call


def test_batches_of_40(tmp_path):
    c = store.connect(tmp_path / "cache.db")
    store.save_playlist(c, {"id": PL1, "name": "Big", "snapshot_id": "s"}, [_row(f"x{i:03d}") for i in range(85)], 0)
    fake = FakeRB()
    _fill(fake)[0].start(c)
    assert [len(x) for x in fake.calls] == [40, 40, 5]


def test_a_failed_batch_saves_nothing_and_resumes_later(tmp_path):
    c = store.connect(tmp_path / "cache.db")
    store.save_playlist(c, {"id": PL1, "name": "Big", "snapshot_id": "s"}, [_row(f"x{i:03d}") for i in range(85)], 0)
    fake = FakeRB(known={f"x{i:03d}" for i in range(85)}, fail_calls={2})
    fill, _ = _fill(fake)
    status = fill.start(c)
    assert (status["checked"], status["pending"]) == (45, 40)            # batches 1 and 3 went through
    assert status["error"] is None
    fill.start(c)
    assert store.audio_counts(c, int(Clock().now), 30 * 86400)["pending"] == 0
    assert fake.calls[-1] == [f"x{i:03d}" for i in range(40, 80)]         # only the failed batch again


def test_three_failed_batches_in_a_row_stop_the_run(tmp_path):
    c = store.connect(tmp_path / "cache.db")
    store.save_playlist(c, {"id": PL1, "name": "Big", "snapshot_id": "s"}, [_row(f"x{i:03d}") for i in range(200)], 0)
    fake = FakeRB(fail_calls={1, 2, 3})
    fill, _ = _fill(fake)
    status = fill.start(c)
    assert len(fake.calls) == 3 and "3 batches in a row failed" in status["error"]


def test_the_version_spotify_plays_gets_a_second_ask_and_is_stored_under_the_saved_id(conn):
    conn.execute("UPDATE tracks SET current_id = 'new2' WHERE id = 't2'")
    conn.execute("UPDATE tracks SET current_id = 'new3' WHERE id = 't3'")
    conn.commit()
    fake = FakeRB(known={"t1", "new2"})
    fill, _ = _fill(fake)
    status = fill.start(conn)
    assert fake.calls == [["t1", "t2", "t3", "t4"], ["new2", "new3"]]
    assert (status["found"], status["checked"]) == (2, 4)
    vias = {r["track_id"]: (r["status"], r["via"]) for r in conn.execute("SELECT * FROM audio_features")}
    assert vias == {"t1": ("ok", "id"), "t2": ("ok", "current"), "t3": ("missing", None), "t4": ("missing", None)}


def test_missing_is_not_retried_before_30_days(conn):
    fake = FakeRB()
    fill, clock = _fill(fake)
    fill.start(conn)
    clock.now += 29 * 86400
    fill.start(conn)
    assert len(fake.calls) == 1
    clock.now += 2 * 86400
    fill.start(conn)
    assert len(fake.calls) == 2


def test_a_second_process_does_not_start_while_the_lock_is_fresh(conn, tmp_path):
    import os
    fake = FakeRB()
    fill, clock = _fill(fake)
    assert store.acquire_job(conn, audio_fill.JOB, f"{os.getpid()}-other", int(clock.now), 600)
    status = fill.start(conn)
    assert fake.calls == [] and status["running"] and status["where"] == "another server process"


def test_the_job_opens_the_callers_file_not_the_default_cache(conn, tmp_path):
    _fill(FakeRB(known={"t1"}))[0].start(conn)
    other = sqlite3.connect(tmp_path / "cache.db")
    assert other.execute("SELECT COUNT(*) FROM audio_features").fetchone()[0] == 4


def test_describe_and_coverage_per_playlist_worst_first(conn):
    fill, _ = _fill(FakeRB(known={"t1", "t2", "t3"}))
    status = fill.start(conn)
    cov = audio_fill.coverage(conn)
    assert [(r["name"], r["tracks"], r["with_audio"]) for r in cov] == [("Two", 2, 1), ("One", 3, 3)]
    text = audio_fill.describe(status, cov)
    assert text.startswith("Done. 3 of 4 tracks have audio features (75%); 1 are not in ReccoBeats.")
    assert "| Playlist | Tracks | With audio | % |" in text and "| Two | 2 | 1 | 50% |" in text
    assert text.index("| Two ") < text.index("| One ")
    running = {**status, "running": True, "where": "this server process", "seconds_left": 90, "pending": 2}
    assert "in the background" in audio_fill.describe(running) and "2 min left" in audio_fill.describe(running)
    stopped = {**status, "pending": 5, "error": "boom"}
    assert "Not running" in audio_fill.describe(stopped) and "boom" in audio_fill.describe(stopped)


def test_describe_caps_the_playlist_table_at_15(tmp_path):
    status = {"total": 100, "checked": 100, "found": 50, "pending": 0, "running": False, "error": None}
    cov = [{"name": f"P{i}", "tracks": 10, "with_audio": 5} for i in range(20)]
    text = audio_fill.describe(status, cov)
    assert text.count("\n| P") == 16 and "5 more playlists" in text
