"""Metric definitions for the explain tool.

They used to sit at the end of the server instructions, where Claude Code cut them off (it
truncates long instructions). Like the original app's Glossary page, Claude reads them when the
user asks what a number means.
"""
from __future__ import annotations

from tailorlist_mcp import theme
from tailorlist_mcp.analysis.genres import GENRE_FAMILIES


def _families() -> str:
    lines = [f"  {name} = {', '.join(words)}" for name, words in GENRE_FAMILIES.items()]
    return (
        f"{', '.join(GENRE_FAMILIES)}, Other. A family matches when any of its keywords appears inside a "
        "genre tag (so \"baroque pop\" is Pop); a track can belong to several families; no match means "
        "Other. Keywords:\n" + "\n".join(lines) + "\n\"Other\" often holds adult standards, chanson, christmas, "
        "comedy, doo-wop, drone, easy listening, gospel, new age, schlager, soundtrack and very niche tags."
    )


#: term -> (aliases, definition). Aliases are matched as parts of the asked term too.
TERMS: dict[str, tuple[tuple[str, ...], str]] = {
    "unique tracks": (("entries", "tracks", "artists", "primary artist", "featured"),
        "Unique tracks: distinct Spotify track IDs; a track saved in two playlists counts once. Entries: every "
        "saved occurrence (it counts twice). Artists are PRIMARY artists only; featured artists show as "
        "\"A feat. B\" but aren't counted."),
    "popularity": (("avg popularity", "popular"),
        "Popularity: Spotify's 0-100 score from play counts and how recent they are. It reflects current global "
        "popularity, not the user's listening. Spotify gives 0 to album versions it replaced with a newer "
        "release (it plays the new one instead); for those, Tailorlist uses the popularity of the version "
        "Spotify plays now (find_replaced_tracks lists them). \"Avg popularity\" averages unique tracks."),
    "release year": (("year", "decade", "compilation", "reissue"),
        "Release year: the song's original release year when fill_years found one in MusicBrainz that is EARLIER "
        "than its album's (\"Hey Jude\" from the compilation \"1\" counts as 1968, not 2000); otherwise the "
        "album's release date. Live, demo and acoustic takes always keep their album year (they are other "
        "recordings). find_tracks shows \"Album year\" when the two differ; sort=\"year_gap\" lists those tracks. "
        "Decades, median era and listening age all use this year."),
    "audio features": (("audio", "sound", "energy", "valence", "danceability", "acousticness", "instrumentalness",
                        "liveness", "speechiness", "loudness", "tempo", "bpm", "key", "mode", "reccobeats"),
        "Audio features: nine numbers that describe how a track sounds. Seven are on a 0 to 1 scale. Energy: "
        "intensity and activity (death metal high, a Bach prelude low). Valence: musical positiveness (high = "
        "happy, cheerful; low = sad, angry, tense). Danceability: how suited it is for dancing (tempo, rhythm "
        "stability, beat strength). Acousticness: confidence that it is acoustic. Instrumentalness: probability "
        "of no vocals (it measures the absence of a voice, not instruments; above 0.5 is instrumental). "
        "Liveness: presence of an audience (above 0.8 suggests a live recording). Speechiness: spoken words "
        "(above 0.66 probably all speech, 0.33 to 0.66 rap-like, below 0.33 music). Loudness is the overall "
        "level in dB (about -60 to 0) and tempo is in beats per minute (BPM). Key (0 to 11, C = 0) and mode "
        "(1 major, 0 minor) are kept too. They come from ReccoBeats: fetch_audio_features gets them."),
    "mood": (("quadrant", "happy", "turbulent", "peaceful", "dark", "mood map", "valence and energy"),
        "Mood: each track falls in one of four quadrants of valence (x) by energy (y), cut at 0.5 (a value equal "
        "to 0.5 counts as high). Happy: high valence, high energy. Turbulent: low valence, high energy. "
        "Peaceful: high valence, low energy. Dark: low valence, low energy. Use filters.mood or "
        "collection_stats group_by=\"mood\"."),
    "audio coverage": (("coverage", "fetch_audio_features", "without audio", "no audio"),
        "Audio coverage: not every track is in ReccoBeats (free, no account; Spotify no longer shares audio "
        "features). fetch_audio_features sends the track IDs there, in the background, about 2 minutes per 3,000 "
        "tracks, and reports the coverage after each run. Tracks without features are left out of any "
        "sound-based number, and every audio answer says how many tracks it is based on."),
    "top decade": (("median era", "era", "listening span", "span"),
        "Top decade: the decade with the most unique tracks. Median era: the median release year of unique "
        "tracks. Listening span: newest minus oldest release year."),
    "listening age": (("age", "birth year"),
        "Listening age: median era - 16 = estimated birth year (the age music taste forms); listening age = "
        "this year - that. Example: median 1994 -> born 1978 -> 48."),
    "playlist growth": (("growth", "added", "single session", "playlist age", "first added"),
        "Playlist growth: tracks added per month; a playlist whose tracks all share one date was built in a "
        "single session. Playlist age: when its first track was added."),
    "genres": (("genre", "tags", "untagged", "musicbrainz"),
        "Genres come from the primary artist (Spotify's tags, or MusicBrainz's when Spotify has none), not from "
        "the track. collection_stats group_by=\"genre\" counts EXACT tags (a track is counted under each tag of "
        "its artist). The dashboards' genre list counts sub-genres too: \"rock\" includes \"indie rock\". "
        "Tracks without any tag are \"untagged\"."),
    "genre families": (("family", "families"), ""),   # filled from GENRE_FAMILIES below
    "genre diversity": (("diversity",),
        "Genre diversity: distinct genre tags among a playlist's artists."),
    "duplicates": (("duplicate", "different versions", "versions", "remaster"),
        "Exact duplicate: the same Spotify ID saved more than once (inside one playlist or across playlists; Liked Songs is not counted unless asked for: liking a song that is in a playlist is no duplicate). "
        "Different versions: the same song and primary artist under different IDs (album vs. compilation, "
        "remaster, live...). Version suffixes are ignored when comparing names, so \"Song\", \"Song - Remastered "
        "2009\", \"Song - Live\" and \"Song (Acoustic Version)\" match; remixes count as different songs."),
    "replaced versions": (("replaced", "relink", "unavailable", "current version"),
        "Replaced versions: album versions Spotify swapped for a newer release; they show popularity 0 and "
        "Spotify plays the current version instead. Unavailable: not playable in the user's country, with no "
        "replacement. find_replaced_tracks lists both; replace_versions swaps the saved IDs for the current ones."),
    "organized": (("done", "progress", "organize"),
        "Organized (done): tracks already placed in a playlist built with Tailorlist (written from a draft group) "
        "or assigned by hand. They leave the pool of the next grouping and count toward organize_progress's %."),
}


def _chart_style() -> str:
    """The chart guide, built from theme.py's constants so the hex values live in one place."""
    series = ", ".join(theme.SERIES)
    return (
        "Tailorlist chart style, for every chart you draw from Tailorlist data:\n"
        f"- Surface: always draw on Tailorlist's dark card, whatever the host's theme: page {theme.BG}, card {theme.CARD} "
        f"with a 1px {theme.LINE} border and 14px radius. Titles and values {theme.TEXT}, labels and axes {theme.MUTED}, "
        f"gridlines {theme.LINE} (thin, horizontal only), no chart border.\n"
        "- Font: Plus Jakarta Sans, else the system sans; titles weight 800.\n"
        f"- One series: {theme.ACCENT}. To highlight one bar, keep it green and make the rest {theme.MUTED_BAR}.\n"
        f"- Several series, in this fixed order, never cycled or reshuffled: {series}. From the 7th on, fold into "
        f"\"Other\" ({theme.SERIES_OTHER}). A playlist, genre or decade keeps its colour across the charts of a conversation.\n"
        f"- Magnitude (heatmaps): one green ramp, darker = less, {theme.ACCENT} = most. Never a rainbow.\n"
        "- Form: a ranking is horizontal bars sorted from most to least, value at the end of each bar. Decades, years and "
        "months are vertical bars or a line in time order, never sorted by value. Parts of a whole (5 parts or fewer): "
        "one stacked bar, not a pie. Two dimensions (decade by playlist): stacked bars or small multiples. Never two "
        "y-axes, never 3D.\n"
        "- Marks: bars with 4px rounded ends and a 2px gap; lines 2px; a legend when there are 2 or more series; write "
        "the value on each bar when there are 12 bars or fewer.\n"
        "- Audio profiles: horizontal bars of the 0-1 features; a radar only to compare 2 or 3 profiles. Mood: one "
        "stacked bar of the four quadrants, in the order Happy, Turbulent, Peaceful, Dark.\n"
        "- Words: the title says the finding (\"Half your library is from the 2000s\"), a small caption says the scope "
        "(which playlists, how many tracks). Text is never painted in a series colour.\n"
        f"- Signature: bottom right, small: \"Tailorlist\" followed by a dot in {theme.BRAND}.\n"
        "- Numbers: thousands separators, durations as h:mm, popularity as whole numbers.\n"
        "- A host that can't draw: show the table (and its `bar` column when it has one)."
    )


TERMS["plays"] = (("play count", "played", "never played", "listening history", "minutes played"),
    "Play: a row of the imported listening history (Spotify's Extended streaming history) of 30 seconds or more, "
    "the line Spotify itself uses to count a stream. Shorter rows count only as starts. Plays are real counts of "
    "the user's own listening, unlike popularity (global). \"Never played\" means no play of 30 s or more in the "
    "imported history, not \"never heard\": plays from before the account, on other services, or in private "
    "sessions don't count. minutes_played adds the time of every start.")
TERMS["skip"] = (("skips", "skipped", "skip rate"),
    "Skip: a start that Spotify marked as skipped or that ended with the next button. Skip rate = skips / starts, "
    "shown only for songs (or playlists) started 5 times or more.")
TERMS["extended streaming history"] = (("streaming history", "spotify export", "my_spotify_data", "data export",
                                         "import_listening_history"),
    "Extended streaming history: the user's own record of every play since the account began, which Spotify sends "
    "on request (spotify.com/account/privacy, \"Extended streaming history\"; a zip by email within about 30 days). "
    "import_listening_history reads the zip and keeps, on this computer only, the time, track, ms played, skipped "
    "and how each play started and ended; never the IP address, country or device. Episodes, audiobooks and "
    "private-session plays are left out. The shorter \"Account data\" export has only one year without track IDs "
    "and is not read. forget_listening_history deletes it.")
TERMS["match level"] = (("matched", "matching"),
    "Match level: how a song of the listening history was tied to a loaded song. 1 = the same Spotify ID; 2 = the "
    "loaded song's current version (the one Spotify plays now, after a remaster or reissue); 3 = the same song "
    "name (version suffixes ignored) by one of the loaded song's artists, or a \"Various Artists\" song with a "
    "single loaded candidate. A loaded song collects the plays of every version tied to it.")
TERMS["chart style"] = (("charts", "chart", "design"), _chart_style())
TERMS["genre families"] = (TERMS["genre families"][0], "Genre families: " + _families())


def explain(term: str | None = None) -> str:
    """The definitions matching term (a term, an alias or a part of one); all of them for "all"; the
    list of terms when nothing matches."""
    asked = (term or "").strip().casefold()
    if asked in ("all", "everything", "*"):
        return "\n\n".join(text for _, text in TERMS.values())
    if asked:
        hits = [text for name, (aliases, text) in TERMS.items()
                if any(asked in k or k in asked for k in (name, *aliases))]
        if hits:
            return "\n\n".join(dict.fromkeys(hits))
    return ("Terms: " + ", ".join(TERMS) + '. Call explain with one of them, or "all".'
            + (f" Nothing matched '{term}'." if asked else ""))
