# 05. Audio sections in `show_overview` and `show_playlist`

Phase 4. Needs 02 and 03 (the ported helpers in `analysis/playlist_detail.py`). Can run in
parallel with 04 and 06 (this plan owns `dashboard.py`, `ui/overview.html`, `ui/playlist.html`).

Original code it follows: `pages/2_Playlist_Detail.py` section 5 "Audio DNA radar" (lines
~320-375: playlist against the collection, `pd_core.radar_profile`), the mood map (lines
~510-590: valence on x, energy on y, `pd_core.mood_map_points`), "similar playlists" (lines
~685-720: `similar_playlists`, `with_similarity_pct`); `pages/5_Audio_DNA.py` for the collection
(mood quadrants, average profile); `pages/4_Playlist_Comparison.py` lines ~315 for the audio
leaders. Check `pages/1_Overview.py` for any audio tile before designing the overview section
(none was found by grep on 2026-11-16; TOOLS.md still lists "audio averages" for it).

## Confirm with Facu first

The playlist page shows the playlist against the collection as paired horizontal bars, not as a
radar chart: bars are easier to read, work at 400 px and match the rest of the pages. (Design
judgment is delegated; this line is here so he knows.)

## Design

Read DESIGN.md. Every section below is hidden when the data has no features, replaced by one
`.notice`: "No audio features yet. Ask Claude to fetch them (fetch_audio_features)." On the
overview only; the playlist page just omits the sections.

Every section states its coverage in a caption ("2,650 of 2,923 tracks").

### Overview (`dashboard.overview_data`, `ui/overview.html`)

New key `"audio"` (or `None`):

```json
{"with_audio": 2650, "total": 2923,
 "means": [{"feature": "Energy", "value": 0.64}, ...seven 0-1 features in RADAR_FEATURES order],
 "tempo": 121.4, "loudness": -8.2,
 "moods": [{"name": "Happy", "tracks": 900, "percent": 34.0}, ...],
 "description": "Songs that are mid energy, electric, ..."}
```

from `audio_dna.feature_means`, `mood_summary` and `verbose_description` over the deduplicated
frame. One section "The sound of it", placed after the genres: a two-column grid. Left card:
the bar list of the seven means (0 to 1 scale, value at the end), two small tiles for average
tempo (BPM) and loudness (dB), and the sentence. Right card: "Mood": one stacked horizontal bar
of the four quadrants in `--series-1..4`, with a legend below (name, share, count) and a
one-line explanation of each quadrant in `--dim`.

`model_summary` gains one line: "Sound: energy 0.64, valence 0.48, 121 BPM; moods: Happy 34%,
Turbulent 28%, Peaceful 12%, Dark 26% (2,650 of 2,923 tracks have audio features)." or, with
none, the hint to offer `fetch_audio_features` (same wording as the genres and years hints).

### Playlist (`dashboard.playlist_data`, `ui/playlist.html`)

New key `"audio"` (or `None`), built with the helpers 03 ported:

```json
{"with_audio": 410, "total": 439,
 "profile": [{"feature": "Energy", "playlist": 0.71, "collection": 0.64}, ...],
 "tempo": {"playlist": 126.0, "collection": 121.4},
 "extremes": {"most_energetic": card, "calmest": card, "happiest": card, "darkest": card,
              "fastest": card, "slowest": card},
 "mood_points": [{"x": 0.31, "y": 0.82, "name": "...", "artist": "..."}],
 "moods": [...as in the overview...],
 "similar": [{"name": "Alt7", "percent": 93}, ...up to 5]}
```

- `profile`: `playlist_audio_averages` on the whole frame, `compare_audio(af_avg, name)`.
- `extremes`: highest and lowest energy, valence and tempo, as highlight cards (`_hl_card`, value
  formatted with `audio_dna.format_extreme_value`).
- `mood_points`: `mood_map_points(pl_df)`; the tool result carries none (count only), the web
  page all (cap 2,000).
- `similar`: `similar_playlists` + `with_similarity_pct`; needs at least 2 playlists with features.

Sections, after "Top genres": 

1. "Sound": paired bars per feature (playlist in the accent, a thin marker or a second muted
   bar for the collection, legend "this playlist / your collection"), the tempo pair as a tile.
2. "Mood map": an inline SVG scatter, valence left to right, energy bottom to top, a cross at
   0.5 / 0.5, the four quadrant names in the corners in `--dim`, circles in the accent at 0.6
   opacity with a `<title>` tooltip; beside it the quadrant shares. Hide it under 5 points.
3. "Standouts by sound": the six extremes as `.hl` cards.
4. "Playlists that sound like this one": a `.rank` list with the similarity percent and a
   `.meter`.

`playlist_summary` gains one line with the profile differences that stand out ("More energetic
than your collection (0.71 vs 0.64), slower (112 vs 121 BPM). Sounds most like Alt7 (93%).").

### Sample data and screenshots

Add audio to the sample builders in `.claude/design-review/build_samples.py` (untracked; if it is
missing, build samples from the demo collection with `demo.load` on a temp cache, which has
features after 02). Screenshot the two pages at desktop width and about 400 px, with features
and without. Check `tests/test_theme.py` (no raw colours; pages complete) and
`tests/test_dashboard.py`.

## Steps

1. `overview_data` + `model_summary`, tests (with features, without, partial coverage).
2. `ui/overview.html` section, screenshots.
3. `playlist_data` + `playlist_summary`, tests.
4. `ui/playlist.html` sections, screenshots.
5. Docs: TOOLS.md (`show_overview` no longer "audio averages ⏳4", `show_playlist` audio
   sections), the two tool docstrings in `server.py` (one clause each), DESIGN.md (the scatter
   and paired-bar components, in two lines).

## Verification

Both suites. On the copy of Facu's cache: write the two pages (`browser.write_page` through the
tools with `TAILORLIST_OPEN_BROWSER=0`), screenshot them, and show Facu the four images. Check
the tool result's size did not jump (the structured content must stay small: no `mood_points`).

## Checked against the code on 2026-12-19

What was built since this plan was written, and what it changes here:

- `audio.py` (plan 03) already computes the collection means, moods and sentence for
  `audio_profile`. Reuse its choices: every number over the tracks that have features
  (`queries.has_audio_mask`), moods over rows with valence and energy, the profile features
  `NORMALIZED_FEATURES` + tempo + loudness. The overview section and `audio_profile` must give the
  same numbers for the same cache (a test compares them).
- `playlist_data` reads only the chosen playlist's records. The collection column of the profile
  and "similar playlists" need every playlist: build `af_avg` from `records(conn)` once (without
  Liked Songs, like the overview), not per playlist.
- `pages/1_Overview.py` in the original still has no audio tile (grep 2026-12-19): the overview
  section follows `pages/5_Audio_DNA.py` only.
- Plan 11 left "a dashboard section for the listening history" to this plan's owner. Facu said
  yes on 2026-12-19: it is part of this plan (next section).

## Fixes from the review (2026-12-19)

An independent review against the code found these; they override the design above where they
disagree.

1. **One "collection".** The overview, the playlist page's collection column and `audio_profile`
   all use the same set: every loaded entry (Liked Songs included, as the overview and
   `audio_profile` already do), one row per `track_id`, means over the rows with features
   (`audio_dna.feature_means` style, `NORMALIZED_FEATURES` + tempo + loudness). `compare_audio`
   (an equal weight per playlist) is not used for the collection column. `af_avg`
   (`playlist_audio_averages`) is used only for "similar playlists", built from every playlist
   but Liked Songs, with the rows that lack a similarity feature dropped.
2. **One computation per call.** `show_playlist` used to call `playlist_data` twice (full and
   capped). It now calls it once, full, and `dashboard.playlist_result(full)` derives the tool
   result: tracks capped at `TRACKS_IN_RESULT`, decade listings at `DECADE_TRACKS_IN_RESULT`,
   `mood_points` replaced by their count. Same output as before for the old keys (a test).
3. **Liked Songs, or a playlist without features.** No "similar" section (it is not in `af_avg`
   or has no vector). Its collection column is the same as for any playlist.
4. **Imports.** `dashboard` imports `listening` inside the functions (top level would be
   circular: queries -> dashboard, listening -> queries). Gate on `store.has_history(conn)`.
5. **Shared numbers, not shared text.** `listening.py` gets `summary_figures(conn, played,
   stats)` and `playlist_ranking(conn, stats)`, used by both the text views (`_summary`,
   `_playlists_ranked`) and the dashboards. "Playlists you actually play" is the same ranking as
   `listening_history(view="playlists_ranked")` (Liked Songs included there, so here too). The
   overview's yearly chart shows **plays** per year (the same rule and numbers as the by_year
   view's Plays column), not hours, so it never disagrees with the hours tile (which, as in the
   summary, counts every second listened).
6. **Mood points** come from the playlist's unique tracks (`drop_duplicates("track_id")`) with
   valence and energy present, built directly (not `mood_map_points`, whose `dropna` also drops
   tracks without popularity).

## Listening history sections (added 2026-12-19)

Only when a history is imported (`listening.require` does not raise); otherwise the sections are
omitted, with no notice (importing is a deliberate step the menu already offers). Built on
`listening.py`: call `listening.match(conn)` **once** per dashboard and pass the `Match` to
`play_stats` / `played_frame` (matching is the ~1.5 s cost plan 11 measured; never twice). Period:
the whole history. Numbers equal `listening_history(view="summary")`'s for the same cache (a test
compares them).

Overview, new key `"history"` (or `None`), section "What you actually play", after "The sound of
it" (yearly chart in plays, see fix 5):

```json
{"span": ["2014-03-02", "2026-11-30"], "plays": 48210, "hours": 2650, "songs": 9120, "artists": 2400,
 "saved_share": 41.0,
 "top_tracks": [{"name", "artist", "plays", "saved_in"}, ...5],
 "top_artists": [{"name", "plays"}, ...5],
 "by_year": [{"year": 2015, "plays": 4100}, ...],
 "playlists": [{"name", "songs", "plays", "per_song", "never_pct"}, ...up to 8]}
```

Layout: KPI tiles (plays, hours, songs, artists, span); two `.rank` lists (top songs, top
artists); plays per year as a vertical bar chart like the decade chart; "Playlists you actually
play" as a `.rank` list by plays per song (the `.meter`), the never-played share in its footer.

Playlist page, new key `"history"` (or `None`), section "How much you play it", after the audio
sections: tiles (plays of its songs, plays per song, never-played share, last played) and the 5
most played songs of this playlist as `.hl`-style cards or a `.rank` list. Tool result and web
page carry the same block (it is small).

`model_summary` and `playlist_summary` each gain one line ("Listening history: 48,210 plays,
2,650 hours since 2014; most played: ...; you play 41% saved songs." / "You've played its songs
1,230 times (2.8 per song); 38% never played.").

Tests (in `tests/test_dashboard.py`, history fixtures as in `tests/test_listening.py`): no
history (keys `None`, sections omitted), a history (numbers equal the `listening_history`
summary), `match` called once per dashboard (count calls with a wrapper around the real
function, not a fake module), a playlist with no played songs.

## Definition of done

1. `~/.venvs/tailorlist-mcp/bin/python -m pytest -q -p no:cacheprovider` and
   `~/.venvs/tailorlist-mcp-py310/bin/python -m pytest -q -p no:cacheprovider` both pass, with new
   tests in `tests/test_dashboard.py` for: features present, none (overview notice, playlist
   sections omitted), partial coverage (caption counts), one playlist with features (no "similar"),
   the overview numbers equal to `audio_profile`'s, and no `mood_points` in the tool result; plus
   the history tests listed above.
   `tests/test_theme.py` passes (no raw colours).
2. Real run on a copy of the cache (`mkdir -p /tmp/tl && cp ~/.tailorlist-mcp/cache.db /tmp/tl/`,
   `TAILORLIST_HOME=/tmp/tl TAILORLIST_OPEN_BROWSER=0`): `show_overview` and `show_playlist` on
   one large playlist through the server functions, with Facu's imported history in the copy
   (import it there if the copy has none); report the time and the size of the structured
   content before and after (it may grow by the small `audio` and `history` blocks only).
3. Screenshots with `.claude/design-review/shoot.sh` of both pages at desktop width and ~400 px,
   with features and history (Facu's copy) and without either (a temp cache), looked at and shown
   to Facu.
4. The real cache's row counts unchanged; `git status` shows only this item's files.
5. Docs: TOOLS.md (`show_overview`, `show_playlist`), the two docstrings in `server.py`,
   DESIGN.md (paired bars, scatter), TODO.md (Phase 4 item to Done with what was checked).
   No `PLAN.md` decision changes; no new tool, so no menu, glossary or INSTRUCTIONS change and no
   server restart needed beyond reloading the code.

## Out of scope

The Audio DNA page as its own dashboard (TOOLS.md: data tools instead; `audio_profile` from 03).
Feature histograms and the correlation heatmap in pages.
