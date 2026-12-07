"""audio_profile: the Audio DNA page of the original app as one text answer.

Coverage, the average profile of the collection next to its playlists, the mood quadrants, the
strongest relations between features and one sentence in words. Built on analysis/audio_dna.py
(which never imports scikit-learn). Every number is computed over the tracks that have features.
"""
from __future__ import annotations

import sqlite3

import pandas as pd

from tailorlist_mcp import charts, dashboard, queries
from tailorlist_mcp.analysis import audio_dna
from tailorlist_mcp.config import NORMALIZED_FEATURES

MAX_PLAYLISTS = 8
MIN_TRACKS_FOR_CORRELATIONS = 30
_TOP_CORRELATIONS = 3
#: The profile table: the seven 0-1 features, then tempo (BPM) and loudness (dB).
_PROFILE_FEATURES = [*NORMALIZED_FEATURES, "tempo", "loudness"]


def _value(v: float, feature: str) -> str:
    if pd.isna(v):
        return ""
    return f"{v:.1f}" if feature in ("tempo", "loudness") else f"{v:.2f}"


def _relation(feat_a: str, feat_b: str, r: float) -> str:
    verb = "move together" if r > 0 else "move in opposite directions"
    return f"{feat_a} and {feat_b} {verb} (r = {r:.2f})"


def audio_profile(conn: sqlite3.Connection, playlists: list[str] | None = None) -> str:
    """The sound of the collection (or of the given playlists) in one answer."""
    df = queries._frame(conn)
    scope = "the collection"
    if playlists:
        names = [dashboard.find_playlist(conn, ref)["name"] for ref in playlists]
        df = df[df["playlist_name"].isin(names)]
        scope = ", ".join(names)
    have = queries.has_audio_mask(df)
    if not have.any():
        return queries.NO_AUDIO
    unique = df.drop_duplicates("track_id")
    with_audio = unique[queries.has_audio_mask(unique)]
    total = len(unique)
    out = [f"Audio profile of {scope}: based on {len(with_audio):,} of {total:,} tracks with audio features "
           f"({len(with_audio) / total * 100:.0f}%); tracks without features are left out of every number."]

    # Profile table: collection and the largest playlists.
    sizes = df.groupby("playlist_name")["track_id"].nunique().sort_values(ascending=False, kind="stable")
    shown = list(sizes.head(MAX_PLAYLISTS).index)
    means = {("Collection" if not playlists else "All selected"): with_audio[_PROFILE_FEATURES].mean()}
    if len(sizes) == 1:   # one playlist: its column would repeat the first one
        means = {shown[0]: means.popitem()[1]}
        shown = []
    for name in shown:
        sub = df[df["playlist_name"] == name].drop_duplicates("track_id")
        means[name] = sub[_PROFILE_FEATURES].mean()   # missing values are ignored
    header = ["Feature", *means]
    rows = [[audio_dna.FEATURE_LABELS[f], *[_value(m[f], f) for m in means.values()]] for f in _PROFILE_FEATURES]
    out += ["", "Average per feature (0 to 1; tempo in BPM, loudness in dB):", queries._table(header, rows)]
    if len(sizes) > MAX_PLAYLISTS:
        out.append(f"Showing the {MAX_PLAYLISTS} largest of {len(sizes)} playlists. For the rest: "
                   "collection_stats(group_by=\"playlist\", metrics=[\"avg_energy\", \"avg_valence\", ...]).")

    # Mood.
    moods = audio_dna.mood_summary(with_audio.dropna(subset=["valence", "energy"]))
    out += ["", "Mood (valence x energy, cut at 0.5):",
            queries._table(["Mood", "Tracks", "Share %"], [[m.name, m.count, f"{m.pct:.1f}"] for m in moods])]

    # Strongest relations.
    if len(with_audio) >= MIN_TRACKS_FOR_CORRELATIONS:
        features = audio_dna.correlation_features(with_audio)
        top = audio_dna.top_correlations(audio_dna.correlation_matrix(with_audio, features), _TOP_CORRELATIONS)
        if len(top):
            out += ["", "Strongest relations: " + "; ".join(_relation(r.feat_a, r.feat_b, r.r) for r in top.itertuples()) + "."]

    # In words.
    m = next(iter(means.values()))
    out += ["", audio_dna.verbose_description(m["energy"], m["valence"], m["danceability"], m["acousticness"], m["tempo"])]
    hint = charts.audio_profile_hint()
    return "\n".join([*out, hint])
