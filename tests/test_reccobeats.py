"""sources/reccobeats: the batch client (fake session, fake clock: no network)."""
import pytest

from tailorlist_mcp import __version__
from tailorlist_mcp.sources import reccobeats as rb
from tailorlist_mcp.sources.musicbrainz import Throttle
from tailorlist_mcp.sources.reccobeats import ReccoBeatsClient, ReccoBeatsError
from test_musicbrainz import Clock, FakeResponse

A, B, C = "a" * 22, "b" * 22, "c" * 22


class FakeSession:
    """One answer per call (an Exception is raised); the last one repeats."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, dict(params), headers, timeout))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def row(spotify_id, **extra):
    return {"id": "rb-" + spotify_id[:3], "href": f"https://open.spotify.com/track/{spotify_id}",
            "energy": 0.9, "danceability": 0.35, "key": 1, "mode": 1, "tempo": 148.1, **extra}


def client(session, clock):
    return ReccoBeatsClient(session, Throttle(1.0, clock.time, clock.sleep), clock.sleep)


@pytest.fixture
def clock():
    return Clock()


def test_a_batch_comes_back_keyed_by_spotify_id(clock):
    session = FakeSession(FakeResponse(200, {"content": [row(A), row(B, energy="0.5")]}))
    out = client(session, clock).audio_features([A, B])
    assert set(out) == {A, B}
    assert out[A]["energy"] == 0.9 and out[A]["key"] == 1 and out[B]["energy"] == 0.5
    assert out[A]["valence"] is None and "time_signature" not in out[A]
    url, params, headers, timeout = session.calls[0]
    assert url == rb.API and params == {"ids": f"{A},{B}"} and timeout == 10
    assert headers["User-Agent"] == f"tailorlist-mcp/{__version__} ( https://app.tailorlist.app )"


def test_ids_left_out_and_rows_nobody_asked_for_are_ignored(clock):
    session = FakeSession(FakeResponse(200, {"content": [row(A), row(C), {"href": "x", "energy": 1}]}))
    assert set(client(session, clock).audio_features([A, B])) == {A}


def test_a_row_without_any_metric_counts_as_not_found(clock):
    session = FakeSession(FakeResponse(200, {"content": [row(A, energy=None, danceability=None, tempo=None)]}))
    assert client(session, clock).audio_features([A]) == {}


def test_more_than_40_ids_is_refused_and_none_is_free(clock):
    session = FakeSession(FakeResponse(200, {"content": []}))
    c = client(session, clock)
    assert c.audio_features([]) == {} and session.calls == []
    with pytest.raises(ValueError):
        c.audio_features([f"{i:022d}" for i in range(41)])


def test_429_waits_retry_after_then_retries(clock):
    session = FakeSession(FakeResponse(429, None, {"Retry-After": "7"}), FakeResponse(429),
                          FakeResponse(200, {"content": [row(A)]}))
    assert set(client(session, clock).audio_features([A])) == {A}
    assert clock.slept[0] == 7 and clock.slept[1] == 5         # header, then the 5 s default
    assert len(session.calls) == 3


def test_retry_after_is_capped_at_60_seconds(clock):
    session = FakeSession(FakeResponse(429, None, {"Retry-After": "900"}), FakeResponse(200, {"content": []}))
    client(session, clock).audio_features([A])
    assert clock.slept[0] == 60


def test_5xx_and_timeouts_back_off_and_retry(clock):
    import requests
    session = FakeSession(FakeResponse(503), requests.Timeout(), FakeResponse(200, {"content": [row(A)]}))
    assert set(client(session, clock).audio_features([A])) == {A}
    assert len(session.calls) == 3


def test_a_400_raises_at_once(clock):
    session = FakeSession(FakeResponse(400))
    with pytest.raises(ReccoBeatsError, match="400"):
        client(session, clock).audio_features([A])
    assert len(session.calls) == 1


def test_gives_up_after_five_tries(clock):
    session = FakeSession(FakeResponse(429))
    with pytest.raises(ReccoBeatsError, match="5 tries"):
        client(session, clock).audio_features([A])
    assert len(session.calls) == 5


@pytest.mark.parametrize("body", [ValueError("bad json"), ["not", "a", "dict"]])
def test_garbage_answers_raise(clock, body):
    class Resp(FakeResponse):
        def json(self):
            if isinstance(body, Exception):
                raise body
            return body
    with pytest.raises(ReccoBeatsError):
        client(FakeSession(Resp(200)), clock).audio_features([A])


def test_every_call_goes_through_the_throttle(clock):
    session = FakeSession(FakeResponse(200, {"content": []}))
    c = client(session, clock)
    c.audio_features([A])
    c.audio_features([B])
    assert clock.slept == [1.0]


def test_unparseable_values_become_none():
    out = rb.map_audio_features({"energy": "high", "valence": 0.2, "key": "x"})
    assert out["energy"] is None and out["valence"] == 0.2 and out["key"] is None


def test_empty_analysis_counts_as_not_found():
    from tailorlist_mcp.sources.reccobeats import map_audio_features
    zeros = {m: 0.0 for m in ("danceability", "energy", "speechiness", "acousticness",
                              "instrumentalness", "liveness", "valence", "tempo")}
    assert map_audio_features({**zeros, "loudness": -60.0, "key": 0, "mode": 0}) is None
    # a quiet track with a beat is real data
    assert map_audio_features({**zeros, "tempo": 72.0, "loudness": -30.0})["tempo"] == 72.0
