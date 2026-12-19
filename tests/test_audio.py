"""audio_profile and the audio facts, on small hand-made caches with hand-made features (never the real cache)."""
import subprocess
import sys

import pytest

from tailorlist_mcp import audio, facts, glossary, store, tour
from tailorlist_mcp.analysis import audio_dna, clustering
from tailorlist_mcp.queries import NO_AUDIO, QueryError


def _row(tid, name=None, date="2000-01-01"):
    return {"track": {"id": tid, "name": name or f"Song {tid}", "album": f"Album {tid}", "album_id": f"al{tid}",
                      "release_date": date, "duration_ms": 180000, "explicit": 0, "popularity": 50, "isrc": None,
                      "url": f"https://open.spotify.com/track/{tid}"},
            "artists": [(f"a{tid}", f"Artist {tid}")], "added_at": "2024-01-01T10:00:00Z"}


def _save(c, n, name, ids):
    pid = str(n) * 22
    meta = {"id": pid, "name": name, "owner": {"id": "me"}, "snapshot_id": "s", "followers": None,
            "external_urls": {"spotify": f"https://open.spotify.com/playlist/{pid}"}}
    store.save_playlist(c, meta, [_row(t) for t in ids], 0)


def _features(i, danceability=0.5):
    """Energy and loudness rise together with i; valence alternates; tempo grows 60 BPM per 10 tracks."""
    energy = (i % 20) / 20 + 0.02
    return {"energy": energy, "valence": 0.8 if i % 2 else 0.2, "danceability": danceability, "acousticness": 1 - energy,
            "speechiness": 0.05, "instrumentalness": 0.0, "liveness": 0.1, "loudness": -30 + 25 * energy,
            "tempo": 60.0 + 3 * i, "key": 1, "mode": 1}


def _fill(c, ids, dance=None):
    store.save_audio(c, [{"track_id": t, "status": "ok", "via": "id", **_features(i, (dance or {}).get(t, 0.5))}
                         for i, t in enumerate(ids)], 0)


@pytest.fixture
def lib(tmp_path):
    """Playlist Big: 40 tracks (36 with features), Small: 6 tracks (all with features), Bare: 2 tracks without."""
    c = store.connect(tmp_path / "cache.db")
    big = [f"b{i:02d}" for i in range(40)]
    small = [f"s{i}" for i in range(6)]
    _save(c, 1, "Big", big)
    _save(c, 2, "Small", small)
    _save(c, 3, "Bare", ["x1", "x2"])
    _fill(c, big[:36] + small, dance={t: 0.9 for t in small})
    yield c
    c.close()


def test_without_features_one_line(tmp_path):
    c = store.connect(tmp_path / "cache.db")
    _save(c, 1, "Big", ["a", "b"])
    assert audio.audio_profile(c) == NO_AUDIO
    c.close()


def test_profile_sections(lib):
    out = audio.audio_profile(lib).splitlines()
    assert out[0].startswith("Audio profile of the collection: based on 42 of 48 tracks with audio features (88%)")
    table = out[out.index("Average per feature (0 to 1; tempo in BPM, loudness in dB):") + 1:][:10]
    assert table[0] == "Feature | Collection | Big | Small | Bare"
    assert [r.split(" | ")[0] for r in table[1:]] == ["Energy", "Acousticness", "Valence", "Danceability", "Speechiness",
                                                       "Instrumentalness", "Liveness", "Tempo", "Loudness"]
    dance = dict(zip(table[0].split(" | "), next(r for r in table if r.startswith("Danceability")).split(" | ")))
    assert dance["Small"] == "0.90" and dance["Big"] == "0.50" and dance["Bare"] == ""
    text = "\n".join(out)
    assert "Mood (valence x energy, cut at 0.5):" in text and "Mood | Tracks | Share %" in text
    assert "Strongest relations: " in text and "energy and loudness move together (r = 1.00)" in text
    assert any(line.startswith("Songs that are ") for line in out)
    assert out[-1].startswith("Chart: horizontal bars of the seven 0-1 features")


def test_mood_counts_cover_only_tracks_with_features(lib):
    out = audio.audio_profile(lib)
    counts = {}
    for line in out.splitlines():
        parts = line.split(" | ")
        if parts[0] in audio_dna.MOOD_NAMES and len(parts) == 3:
            counts[parts[0]] = int(parts[1])
    assert sum(counts.values()) == 42


def test_playlists_argument_and_no_correlations_under_30_tracks(lib):
    out = audio.audio_profile(lib, ["Small"])
    assert out.startswith("Audio profile of Small: based on 6 of 6 tracks")
    assert "Strongest relations" not in out
    assert audio.audio_profile(lib, ["Bare"]) == NO_AUDIO
    with pytest.raises(Exception):
        audio.audio_profile(lib, ["Nope"])


def test_only_the_eight_largest_playlists_get_a_column(tmp_path):
    c = store.connect(tmp_path / "cache.db")
    ids = []
    for n in range(1, 11):
        p = [f"p{n}_{i}" for i in range(n)]    # playlist n has n tracks
        _save(c, n, f"List {n:02d}", p)
        ids += p
    _fill(c, ids)
    out = audio.audio_profile(c)
    header = next(l for l in out.splitlines() if l.startswith("Feature | "))
    assert header.split(" | ")[2:] == [f"List {n:02d}" for n in range(10, 2, -1)]
    assert "Showing the 8 largest of 10 playlists" in out and "collection_stats(group_by=\"playlist\"" in out
    c.close()


def test_audio_profile_does_not_import_scikit_learn():
    code = "import sys; import tailorlist_mcp.audio; sys.exit(1 if any(m.split('.')[0] == 'sklearn' for m in sys.modules) else 0)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_verbose_description_lives_in_audio_dna_and_is_reexported():
    assert clustering.verbose_description is audio_dna.verbose_description
    assert audio_dna.verbose_description(0.9, 0.8, 0.7, 0.1, 140) == \
        "Songs that are high energy, electric, happy and uplifting, very danceable and fast tempo."


# ---------------------------------------------------------------- facts


def _facts(c):
    return {f.title: f for f in facts.collect(facts._context(facts.dashboard.records(c), False, 2026))}


def test_audio_facts(lib):
    found = _facts(lib)
    assert {"Your mood", "Fastest and slowest", "Your dance floor"} <= set(found)
    assert "Small" in found["Your dance floor"].text and "0.90" in found["Your dance floor"].text
    assert "Artist" in found["Fastest and slowest"].text and "BPM" in found["Fastest and slowest"].text
    assert "11 of 42)" in found["Your mood"].text
    assert facts.MAX_LIMIT == 21


def test_audio_facts_left_out_under_20_tracks_or_half_coverage(tmp_path):
    c = store.connect(tmp_path / "cache.db")
    ids = [f"t{i:02d}" for i in range(30)]
    _save(c, 1, "One", ids)
    _save(c, 2, "Two", ids[:5])
    _fill(c, ids[:14])                               # 14 tracks with features: under 20
    assert not {"Your mood", "Fastest and slowest", "Your dance floor"} & set(_facts(c))
    _fill(c, ids[:25])                               # 25 of 30: enough
    assert {"Your mood", "Fastest and slowest"} <= set(_facts(c))
    c.close()
    d = store.connect(tmp_path / "other.db")
    many = [f"u{i:02d}" for i in range(60)]
    _save(d, 1, "One", many)
    _fill(d, many[:25])                              # 25 of 60: under half
    assert "Your mood" not in _facts(d)
    d.close()


def test_dance_floor_needs_two_playlists(tmp_path):
    c = store.connect(tmp_path / "cache.db")
    ids = [f"t{i:02d}" for i in range(30)]
    _save(c, 1, "One", ids)
    _fill(c, ids)
    found = _facts(c)
    assert "Your dance floor" not in found and "Your mood" in found
    c.close()


# ---------------------------------------------------------------- glossary and tour


def test_glossary_has_the_audio_terms():
    assert "Valence" in glossary.explain("valence") and "Energy" in glossary.explain("energy")
    assert "Happy: high valence, high energy" in glossary.explain("mood")
    assert "ReccoBeats" in glossary.explain("audio coverage")
    assert "Audio profiles: horizontal bars" in glossary.explain("chart style")
    assert "mood" in glossary.explain("")


def test_tour_has_the_sound_chapter_before_the_comparison():
    titles = [c[0] for c in tour.CHAPTERS]
    assert titles.index("The sound of it") == titles.index("Your playlists compared") - 1
    assert "audio_profile()" in tour.tour_text()


def test_one_playlist_profile_has_one_column(lib):
    out = audio.audio_profile(lib, ["Small"])
    assert "Feature | Small\n" in out and "Collection" not in out
    assert "Feature | All selected | Big | Small" in audio.audio_profile(lib, ["Big", "Small"])


def test_mood_shares_are_over_tracks_with_features(lib):
    from tailorlist_mcp import queries
    out = queries.collection_stats(lib, group_by="mood")
    shares = [float(line.split(" | ")[2]) for line in out.splitlines() if line.split(" | ")[0] in audio_dna.MOOD_NAMES]
    assert round(sum(shares)) == 100
    assert "Selection: 48 unique tracks" in out


def test_audio_filter_label(lib):
    from tailorlist_mcp import queries
    out = queries.find_tracks(lib, queries.Filters(audio={"energy": [None, 0.3], "tempo": [60, 90]}))
    assert "energy <= 0.3; tempo 60 to 90" in out
