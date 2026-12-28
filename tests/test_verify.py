from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from opentagger.core.control import JobControl
from opentagger.core.models import PlannedChange, Reason, Status
from opentagger.core.service import OpenTagger
from opentagger.matching.acoustid import (
    AcoustId,
    Fingerprint,
    FingerprintError,
    RateLimiter,
    SoundUnavailable,
)
from tests.library import make_audio
from tests.mbdump import OLD_RECORDING, Catalog


class FakeAcoustId:
    """Відповідає тим записом, який тест призначив файлу за його назвою."""

    def __init__(self) -> None:
        self.heard: dict[str, list[tuple[str, float]]] = {}
        self.requests: list[str] = []
        self.offline = False

    def fingerprint(self, path: Path) -> Fingerprint:
        if path.stem == "broken":
            raise FingerprintError("не звук")
        return Fingerprint(10, path.stem)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.offline:
            raise httpx.ConnectError("нема мережі")
        form = httpx.QueryParams(request.content.decode())
        self.requests.append(form["fingerprint"])
        results = [
            {"id": "x", "score": score, "recordings": [{"id": gid}]}
            for gid, score in self.heard.get(form["fingerprint"], [])
        ]
        return httpx.Response(200, json={"status": "ok", "results": results})


@pytest.fixture
def sound() -> FakeAcoustId:
    return FakeAcoustId()


@pytest.fixture
def app(music_path: Path, home: Path, sound: FakeAcoustId) -> Iterator[OpenTagger]:
    with OpenTagger(
        transport=httpx.MockTransport(sound),
        limiter=RateLimiter(1e6),
        fingerprinter=sound.fingerprint,
    ) as service:
        settings = replace(
            service.settings, music_db=str(music_path), acoustid_key="key", covers=False
        )
        service.save_settings(settings)
        yield service


Scan = Callable[..., PlannedChange]


@pytest.fixture
def scan(app: OpenTagger, tmp_path: Path) -> Scan:
    def run(name: str, seconds: int, **tags: str) -> PlannedChange:
        make_audio(tmp_path / "lib" / f"{name}.flac", seconds, **tags)
        app.scan(tmp_path / "lib", JobControl())
        return next(i for i in app.plan.get(app.plan.ids()) if i.track.path.stem == name)

    return run


def test_sound_confirms_misspelt_artist(scan: Scan, sound: FakeAcoustId, catalog: Catalog) -> None:
    sound.heard["a"] = [(catalog.recordings["North/Snow"], 0.95)]
    item = scan("a", 10, title="Snow", artist="Ann Lindberg")
    assert (item.status, item.match.reasons) == (Status.SURE, (Reason.SOUND_CONFIRMED,))
    assert item.tags.artist == "Anna Lind"


def test_sound_against_tags_changes_nothing(
    scan: Scan, sound: FakeAcoustId, catalog: Catalog
) -> None:
    sound.heard["a"] = [(catalog.recordings["Світанок/Світанок"], 0.95)]
    item = scan("a", 10, title="Snow", artist="Ann Lindberg")
    assert (item.status, item.match.reasons) == (Status.DOUBT, (Reason.SOUND_CONFLICT,))
    assert not item.has_changes
    assert item.match.best
    assert item.match.best.title == "Світанок"
    assert "Snow" in {c.title for c in item.match.candidates}


def test_live_tag_with_studio_sound_is_a_conflict(
    scan: Scan, sound: FakeAcoustId, catalog: Catalog
) -> None:
    sound.heard["a"] = [(catalog.recordings["First Flight/Falling Star"], 0.95)]
    item = scan("a", 10, title="Falling Star (Live)", artist="The Rockets")
    assert (item.status, item.match.reasons) == (Status.DOUBT, (Reason.SOUND_CONFLICT,))


def test_other_artist_in_tags_is_a_conflict(
    scan: Scan, sound: FakeAcoustId, catalog: Catalog
) -> None:
    sound.heard["a"] = [(catalog.recordings["First Flight/Home"], 0.95)]
    item = scan("a", 20, title="Home", artist="Qwfpgj")
    assert (item.status, item.match.reasons) == (Status.DOUBT, (Reason.SOUND_CONFLICT,))


def test_sound_does_not_clear_duration_and_album(
    scan: Scan, sound: FakeAcoustId, catalog: Catalog
) -> None:
    sound.heard["a"] = sound.heard["b"] = [(catalog.recordings["North/Snow"], 0.95)]
    longer = scan("a", 20, title="Snow", artist="Anna Lind")
    assert longer.match.reasons == (Reason.DURATION, Reason.SOUND_CONFIRMED)
    foreign = scan("b", 10, title="Snow", artist="Anna Lind", album="Some Bootleg Tape")
    assert foreign.status is Status.DOUBT
    assert Reason.ALBUM in foreign.match.reasons


def test_weak_or_unknown_sound(scan: Scan, sound: FakeAcoustId, catalog: Catalog) -> None:
    sound.heard["a"] = [(catalog.recordings["North/Snow"], 0.4)]
    item = scan("a", 10, title="Snow", artist="Ann Lindberg")
    assert item.status is Status.DOUBT
    assert Reason.SOUND_UNKNOWN in item.match.reasons


def test_redirected_recording_is_understood(scan: Scan, sound: FakeAcoustId) -> None:
    sound.heard["a"] = [(OLD_RECORDING, 0.95)]
    item = scan("a", 30, title="Orbit", artist="The Rocketmen")
    assert (item.status, item.tags.title) == (Status.SURE, "Orbit")


def test_only_doubtful_tracks_are_sent_and_answers_are_cached(
    scan: Scan, sound: FakeAcoustId, app: OpenTagger, tmp_path: Path
) -> None:
    scan("sure", 10, title="Snow", artist="Anna Lind")
    scan("missing", 10, title="Zzyzx", artist="Qwfp")
    scan("broken", 10, title="Snow")
    scan("doubt", 10, title="Snow")
    assert sound.requests == ["doubt"]
    app.scan(tmp_path / "lib", JobControl())
    assert sound.requests == ["doubt"]


def test_works_offline(
    scan: Scan,
    sound: FakeAcoustId,
    app: OpenTagger,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("opentagger.matching.acoustid.time.sleep", lambda _: None)
    sound.offline = True
    scan("sure", 10, title="Snow", artist="Anna Lind")
    scan("doubt", 10, title="Snow")
    control = JobControl()
    app.scan(tmp_path / "lib", control)
    statuses = [item.status for item in app.plan.get(app.plan.ids())]
    assert statuses == [Status.DOUBT, Status.SURE]
    assert "AcoustID недоступний" in control.warnings[0]


def test_rate_limit_is_three_per_second() -> None:
    now, naps = 0.0, []

    def sleep(seconds: float) -> None:
        nonlocal now
        naps.append(seconds)
        now += seconds

    limiter = RateLimiter(clock=lambda: now, sleep=sleep)
    for _ in range(10):
        limiter.wait()
    assert now == pytest.approx(3.0)


def _client(*responses: httpx.Response | Exception) -> tuple[AcoustId, list[httpx.Request]]:
    seen: list[httpx.Request] = []
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return AcoustId(client, "secret", RateLimiter(1e6), retry_delay=0), seen


def _error(status: int, code: int) -> httpx.Response:
    body = {"status": "error", "error": {"code": code, "message": "ой"}}
    return httpx.Response(status, json=body)


def test_retries_after_errors() -> None:
    good = httpx.Response(200, json={"status": "ok", "results": [{"id": "x", "score": 0.9}]})
    client, seen = _client(httpx.ReadTimeout("довго"), _error(429, 14), good)
    assert client.lookup(Fingerprint(10, "abc")) == {}
    assert len(seen) == 3


def test_wrong_key_and_wrong_fingerprint() -> None:
    client, seen = _client(_error(400, 4))
    with pytest.raises(SoundUnavailable, match="ключ"):
        client.lookup(Fingerprint(10, "abc"))
    assert len(seen) == 1
    client, _ = _client(_error(400, 3))
    with pytest.raises(FingerprintError):
        client.lookup(Fingerprint(10, "abc"))
