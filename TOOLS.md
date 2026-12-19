# Tools: the definitive list

Goal: replicate all, or nearly all, of the original Tailorlist app (`PROYECTOS/spotify-streamlit`)
as MCP tools. Built from a survey of its 9 pages, the 15 `core/` modules, the feature inventory in
its `SPEC.md` and the tools planned for the archived agent (`agent-archive` tag).

Status: ✅ done · ⏳ later phase. Approved by Facu 2026-11-09 (lean version: few fixed
dashboards, data tools for everything else).

## Approach

- **Few fixed dashboards.** Only for views that repeat and carry a lot: the overview, a
  playlist, and the draft of new playlists. They open as a browser page and as an MCP App
  (Claude Desktop shows it in the chat once the local-server bug is fixed). Claude gets a short
  text summary, not the page.
- **Data tools for everything else.** Claude answers and draws its own charts (artifacts in
  Claude Desktop) from small, already-aggregated tables: `collection_stats` for any count or
  average by any dimension, `find_tracks` for listings, `audio_profile` for the sound of the collection. That covers the artist and album pages,
  the comparison charts and every chart drill-down of the original, plus questions no fixed
  page answered.
- **Claude never gets the raw collection.** Tools return aggregates or capped listings, so a
  5,000-track library doesn't flood the conversation.
- **Metric definitions** (listening age, popularity, genre families, duplicates vs. versions)
  live in `explain(term)` (they were in the server instructions until Claude Code was seen
  truncating them). The server instructions hold the curator role; the `start` prompt lists
  what Tailorlist can do.
- If a section of the original is missed, it can come back as a fixed dashboard later.

## The tools

### Setup and data

| Tool | Replaces in the original | Phase |
|---|---|---|
| `connect_spotify(client_id?)` | (new: the app used its own Spotify app) login with the user's own Spotify app. Without an app configured it opens a local setup page (the steps, the redirect URI to copy, a box for the Client ID) and returns the same steps for Claude to walk the user through; the Client ID can also be given in the chat | ✅ |
| `list_my_playlists` | Home: add playlists by URL. Liked Songs comes first, as the pseudo-playlist `liked` (new) | ✅ |
| `load_playlists(playlists, force)` | Home: review + load; opens the overview. `"liked"` loads Liked Songs (read-only: the write tools refuse it; it can feed new playlists) | ✅ |
| `unload_playlists(playlists)` | (new, asked by Facu) take playlists out of the local cache and the drafts; Spotify untouched; shows the overview of what remains | ✅ |
| `forget_my_data(also_log_out)` | Home: "Delete my session data", "Start over" | ✅ |
| `fill_genres()` | (new) MusicBrainz genres for artists Spotify leaves empty; background, ~1 req/s, cached | ✅ |
| `fill_years()` | (new, from the backlog) each song's original release year from MusicBrainz, so compilations and reissues stop skewing years and decades; background, ~1.6 s per song, cached | ✅ |
| `set_year(track, year, source?, artist?)` | (new, from the backlog) a manual year that wins over MusicBrainz and the album year, stored with its source; per song, or per recording for live, demo and acoustic takes. `year=None` removes it | ✅ |
| `set_genre(artist, genres, source?)` | (new) manual genres for an artist; they win over Spotify's and MusicBrainz's. An empty list removes them | ✅ |
| `fetch_audio_features(retry_missing?)` | Enrich page: audio features from ReccoBeats, 40 track IDs per request, with progress, coverage per playlist, failed batches retried on the next run; tracks ReccoBeats lacks are asked again after 30 days (or now with `retry_missing`). No `playlists` argument and no cancel: the whole cache takes about 2 minutes (measured 2026-11-16), so neither earns its place | ✅ |
| `load_demo()` | (new) a synthetic collection (9 playlists, 507 tracks of invented artists) with duplicates, versions, compilations, missing genres, replaced tracks and orphans planted; never mixes with real playlists, write tools refuse it, dashboards show a "Demo data" badge | ✅ |

### Dashboards (fixed views)

| Tool | Original page | Phase |
|---|---|---|
| `show_overview` | Overview: KPIs, oldest/newest, listening age, tracks per playlist, top artists, decades, popularity, most popular artists, favourite albums, genres, the sound of it (average profile, mood shares; with audio features), what you actually play (plays, hours, top songs and artists, plays per year, playlists ranked; with an imported listening history), additions over time, duplicates | ✅ |
| `show_playlist(playlist)` | Playlist Detail, see the 2a check below; plus its sound against the collection, mood map, standouts by sound, similar playlists (with audio features) and how much it is played (with an imported listening history) | ✅ |
| `show_draft(draft)` | Cluster Results: one card per group, unmatched tracks | ✅ |

### Data tools (Claude answers and charts)

| Tool | What | Phase |
|---|---|---|
| `get_playlist_tracks(playlist)` | every track of a playlist, in order (Playlist Detail "All Tracks") | ✅ |
| `collection_stats(group_by, split_by?, metrics?, filters?, limit?)` | counts and averages by decade, year, artist, album, genre, genre family, playlist, month added or popularity bin, optionally split by a second dimension (e.g. decade × playlist). Metrics: unique tracks, playlist entries, hours, average popularity, share. Same filters as `find_tracks`. Audio: metrics `avg_<feature>` (nine) and `with_audio`; group by `mood`, `tempo_bin` (steps of 10 BPM) and `<feature>_bin` (the seven 0-1 features, steps of 0.1); every audio number says how many tracks it is based on. With an imported listening history: metrics `plays` and `minutes_played` | ✅ |
| `find_tracks(filters, sort?, limit?)` | listings with filters: playlists, artist, album, genre or genre family, decade or year range, popularity range, added between, duration range, text in the name, doubtful year (compilation albums still at the album year, or years found only by ISRC); sort by popularity, year, date added, duration, or any audio feature (`ascending=true` gives the least of it; the listing then shows the feature); filters `audio` (feature ranges), `mood` and `has_audio`. With an imported listening history: sorts `plays`, `skip_rate`, `last_played`, filters `plays_min/max`, `played_since`, `not_played_since`, `skip_rate_min`, and Plays / Last played columns | ✅ |
| `find_duplicates(playlists?, kind?)` | exact duplicates (same Spotify ID twice, across or inside playlists) and different versions (same song, different IDs), with the playlists each one is in | ✅ |
| `find_orphans(playlists?, limit?)` | (new) Liked Songs that are in no loaded playlist, each with the playlist of the user's that fits best by genre family and decade, or "no clear fit" | ✅ |
| `what_can_i_do()` | (new) the menu of everything Tailorlist does (the same text as the `start` prompt, from `menu.py`) plus up to 3 suggestions computed from the cache | ✅ |
| `fun_facts(playlists?, limit?)` | (new) up to 21 ready-made curiosities (your decade, your artist, listening age, busiest month, the song in the most playlists, your mood, fastest and slowest song, your dance floor; with a listening history your most played song, the never-played share, the song you skip and your biggest year...), each with its numbers, a chart hint and the call that digs deeper; a fact is left out when its data is thin | ✅ |
| `tour()` | (new) the script of a guided tour in 9 chapters (size, decades, artists, genres, growth, popularity, the sound of it, playlists compared, curiosities; the sound chapter is skipped without audio features), each with the tool call and the chart to draw; also the `tour` prompt, since hosts hide prompts | ✅ |
| `library_health(playlists?)` | (new) one offline report of what is off: exact duplicates inside and across playlists, different versions, replaced and unplayable tracks, skipped items, artists without genres, songs not dated yet, doubtful compilation years (heuristic on the album title), near-identical playlists (80% of the smaller, at least 10 tracks); each with the tool that goes deeper | ✅ |
| `find_replaced_tracks(playlists?)` | tracks with popularity 0: album versions Spotify replaced (with the version it plays now, from relinking) and tracks not playable in the user's country (with alternatives from search). Stats use the current version's popularity. Not in the original app | ✅ |
| `audio_profile(playlists?)` | (new, approved 2026-11-16) the Audio DNA page in one text answer: coverage, the average of each feature for the collection and up to 8 playlists, the mood split, the strongest correlations (30+ tracks) and one sentence in words. Cache only | ✅ |
| `import_listening_history(path)` | (new, plan 11) reads the user's Spotify Extended Streaming History zip (asked for at spotify.com/account/privacy) into the cache: time, track, ms played, skipped, how each play started and ended; never IP, country or device; episodes, audiobooks and private sessions left out; re-importing adds only new plays. The one-year "Account data" history is refused (no IDs, no skips). Without a path: how to ask for it | ✅ |
| `listening_history(view?, period?, playlist?, limit?)` | (new, plan 11) real play counts crossed with the loaded playlists. Views: summary, top_tracks, top_artists, not_saved, never_played (per playlist or one playlist's list), forgotten, skipped (songs and playlists), playlists_ranked, by_year. Period: all, a year, a range or the last 12 months of the history. Plays are matched to loaded songs by ID, current version, or song name + artist (glossary "match level") | ✅ |
| `forget_listening_history()` | (new, plan 11) deletes the imported history only; `forget_my_data` deletes it with the rest | ✅ |
| `explain(term)` | (the original's Glossary page) metric definitions, read when the user asks what a number means; moved out of the server instructions, which Claude Code truncated | ✅ |
| `compare_playlists(playlists?)` | one row per playlist: size, followers, hours, average duration, longest/shortest track, average popularity, genre diversity, release era (median, oldest, newest year), playlist age (first/last added), tracks only in that playlist; plus how many tracks each pair shares. With audio features: average energy, valence, danceability, acousticness and tempo per playlist, the audio coverage and which playlist leads each feature | ✅ |

### Building playlists (My Clusters + Cluster Results)

| Tool | Replaces | Phase |
|---|---|---|
| `group_tracks(mode, filters, …)` | My Clusters: pre-filters (playlists, decades, genre families, with a preview count) and the 3 modes: by category (decade / genre family / both), by specific genres (picked by family), by audio similarity (KMeans, auto k by elbow/silhouette or manual k, auto-named groups) ⏳4. Leaves out tracks already organized. Saves a **draft** and opens it | ✅ (KMeans ⏳4) |
| `assign_tracks(draft?, assignments?, criteria?, filters?, …)` | (new) semantic grouping: Claude places tracks in groups by free criteria ("for running", "Sunday morning") in batches of 50 into a normal draft; tracks it doesn't recognise stay unplaced; max 1,500 tracks per draft | ✅ |
| `merge_playlists(playlists, name?)` | (new) a draft with one group: the union of 2 or more playlists, each track once; reports the songs present in several versions | ✅ |
| `split_playlist(playlist, by?, preview_only?)` | (new) a draft that splits one playlist by decade, genre family or both; the playlist stays untouched | ✅ |
| `edit_draft(draft, changes)` | rename a group, move tracks, assign unmatched tracks, drop or merge groups, keep a group visible, skip the rest | ✅ |
| `organize_progress()` / `reset_progress()` | My Clusters progress: tracks already placed in a playlist you built are "done", leave the pool for the next grouping, and count toward a % of the library organized (the 100 % banner). Reset starts over | ✅ (`write_draft` / `create_playlist` from a group mark exactly the written tracks done) |
| `create_playlist(name, tracks or draft group, description)` | export to Spotify (the app used Spotlistr); always previews and asks first; Claude suggests the name | ✅ |
| `write_draft(draft, groups?, names?)` | (new) one playlist per draft group in a single preview; marks the tracks done | ✅ |
| `add_tracks(playlist, tracks)` / `remove_tracks(playlist, tracks)` | (new) edit existing playlists, with preview; never delete playlists | ✅ |
| `replace_versions(playlist?)` | (new, from the backlog) swap replaced album versions for the current version, same position | ✅ |
| `sort_playlist(playlist, by, descending?)` | (new) reorder a playlist by year, artist, popularity, date added, name or duration; every track keeps its added date (one call up to 100 tracks, block moves beyond) | ✅ |
| `dedupe_playlist(playlist, kind?, keep?, versions_rule?)` | (new) remove exact duplicates (one copy stays where the first was) and extra versions of a song (the user picks which stays, or a rule: most popular / earliest added). Up to 100 tracks the added dates are kept; beyond that the de-duplicated tracks show today's date and the preview says so | ✅ |
| `undo_last_write()` | (new) revert the last add, remove, replace, sort or dedupe | ✅ |
| `confirm_write(code)` | (new) the only tool that writes: carries out a previewed plan; keep it on "ask every time" | ✅ |
| `export_tracks(tracks or group, format)` | the "Artist - Song" text for Spotlistr, track URLs, CSV | ✅ |

### Audio (Phase 4)

Decided in Phase 4 with real data: most of the Audio DNA page is `collection_stats` and `find_tracks`
with audio metrics (Claude charts), plus one tool for the page itself and audio sections in the
dashboards (⏳). What covers each part of the original Audio DNA page:

| Original | Section | Covered by |
|---|---|---|
| Audio DNA | coverage of tracks with features | the first line of `audio_profile`; every audio answer says "based on N of M tracks" |
| Audio DNA | mood map (valence x energy), quadrants | `audio_profile` (counts and shares), `collection_stats(group_by="mood")`, `find_tracks(filters={mood})`; the scatter itself ⏳ dashboards |
| Audio DNA | global fingerprint (radar of the means) | `audio_profile` (the Collection column; bars, a radar only for 2 or 3 profiles) |
| Audio DNA | feature distributions | `collection_stats(group_by="<feature>_bin" / "tempo_bin")` (bins of 0.1 and 10 BPM; no log axis) |
| Audio DNA | playlist radar comparison | `audio_profile` (one column per playlist, up to 8), `compare_playlists`, `collection_stats(group_by="playlist", metrics=["avg_energy", ...])` |
| Audio DNA | correlations | `audio_profile` (the three strongest) |
| Audio DNA | extreme tracks (most and least of a feature) | `find_tracks(sort="<feature>", ascending=...)` |
| Audio DNA | the sentence describing the profile | `audio_profile` (last line before the chart hint) |
| Playlist Detail / Overview | audio averages, radar, mood map, similar playlists | `show_overview` ("The sound of it"), `show_playlist` (paired bars instead of the radar, mood map, standouts by sound, similar playlists). The collection column is the mean over unique tracks, like `audio_profile`, not the original's mean of playlist means |
| Playlist Comparison | audio feature leaders | `compare_playlists` (the "Audio leaders" line) |
| My Clusters | KMeans by audio similarity | ⏳ `group_tracks` mode "kmeans" |

### From the backlog ([TODO.md](TODO.md))

| Tool | What |
|---|---|
| `find_replaced_tracks` ✅ / `replace_versions` ✅ | popularity-0 album versions and their current version, offer to swap |
| `fill_years` ✅ | original release year (MusicBrainz title + artist search, ISRC fallback), used by every stat; `find_tracks(sort="year_gap")` lists tracks saved from compilations. Swapping them for the original album's version: later |
| `sequence_tracks(curve)` | order a playlist by an energy/tempo curve (planned for the archived agent) |

## Phase 2a check: every non-audio section of the original, and what covers it

| Original | Section | Covered by |
|---|---|---|
| Overview | chart drill-downs (artist, decade, popularity bin, genre, month) | `find_tracks` |
| Overview | "Show top 20" for popular artists and albums | `collection_stats(group_by="artist"/"album")` |
| Playlist Detail | playlist picker, header KPIs (tracks, followers, duration, popularity) | `show_playlist` |
| Playlist Detail | track highlights (most/least popular, oldest/newest, longest/shortest) | `show_playlist` |
| Playlist Detail | averages, top artists, top genres | `show_playlist` |
| Playlist Detail | exact duplicates, different versions | `show_playlist` (full lists: `find_duplicates`) |
| Playlist Detail | era by decade and by year, tracks of a decade | `show_playlist`, `find_tracks` |
| Playlist Detail | growth over time, peak month, built in one session | `show_playlist` |
| Playlist Detail | all tracks | `show_playlist`, `get_playlist_tracks` |
| Artist / Album | artist or album picker (ranked badges) | `collection_stats(group_by="artist"/"album")` |
| Artist / Album | header card, genre pills, KPIs | `collection_stats` + `find_tracks(artist=…)` |
| Artist / Album | tracks, albums in your collection, jump to album | `find_tracks(artist=…/album=…)`, `collection_stats(group_by="album", filters={artist})` |
| Artist / Album | extremes (most/least popular, oldest/newest) | `find_tracks(artist=…, sort=…)` |
| Artist / Album | playlist distribution | `collection_stats(group_by="playlist", filters={artist})` |
| Artist / Album | popularity distribution, release timeline / year | `collection_stats(group_by="popularity_bin"/"year", filters={artist})` |
| Artist / Album | album release year and age | `find_tracks(album=…)` (release date) |
| Comparison | size, followers | `compare_playlists` |
| Comparison | exact duplicates, different versions | `find_duplicates(playlists)` |
| Comparison | duration (and extremes), popularity | `compare_playlists` |
| Comparison | genre diversity, release era, playlist age, playlists without dates | `compare_playlists` |
| Comparison | decade distribution, tracks of a playlist and decade | `collection_stats(group_by="decade", split_by="playlist")`, `find_tracks` |
| Comparison | "unique" tracks per playlist | `compare_playlists` |
| Home | duplicate note, unavailable tracks note | `load_playlists` results, `show_overview` |
| Glossary | metric definitions | server instructions |

Checked against Spotify on 2026-11-09: playlist `followers.total` is returned in Development
Mode (Alt7: 5, JC: 19).

## Not replicated

- **Home and session handling**: URL params (`?playlists=`, `?sid=`), session cookies, the
  7-day MySQL session. The local cache does this job.
- **Enrich page UI** (progress screen, rotating tips): progress goes through MCP progress
  notifications.
- **Fixed pages for Artist / Album and Comparison, and the Glossary page**: data tools and
  Claude's own charts instead (see Approach).
- **Contact page, analytics, sidebar navigation, global CSS, dev collection**: app plumbing.
- **Demo Collection**: already removed in the original.
- **Kaggle fallback DB**: dropped (licence).
- **Pre-trained models** (`models/*.pkl`, `ml/` notebooks): trained on the removed Demo
  Collection; My Clusters imports the KMeans path but clusters each collection on the fly.

## Phases with this list

1. ✅ Skeleton, overview, `get_playlist_tracks`.
2. Analysis without audio, in two parts:
   - **2a.** `fill_genres`, `collection_stats`, `find_tracks`, `find_duplicates`,
     `compare_playlists`, `show_playlist`, metric definitions in the instructions.
   - **2b ✅.** `group_tracks` (category and genre modes), `show_draft`, `edit_draft`,
     `organize_progress` / `reset_progress`.
3. ✅ Write: `create_playlist`, `write_draft`, `add_tracks`, `remove_tracks`, `replace_versions`,
   `undo_last_write`, `confirm_write`, `export_tracks` (plan in [PLAN.md](PLAN.md)).
4. Audio: `fetch_audio_features` ✅, audio in the data tools (`audio_profile`, audio metrics, filters and sorts) ✅, KMeans mode and audio in the dashboards ⏳.
5. Launch.
