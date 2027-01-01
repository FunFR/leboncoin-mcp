from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest
from lbc.exceptions import DatadomeError, NotFoundError
from mcp import Client

from leboncoin_mcp.access import COOL_DOWN_SECONDS, CoolingLeboncoin, connect
from leboncoin_mcp.server import build_server
from tests.conftest import Call, FakeGeocoder, FakeLeboncoin, error_text


@dataclass
class Clock:
    now: float = 0.0

    def __call__(self) -> float:
        return self.now


@dataclass
class Connections:
    """Counts the sessions opened, all answering as the same Leboncoin."""

    leboncoin: FakeLeboncoin
    opened: int = 0

    def __call__(self) -> FakeLeboncoin:
        self.opened += 1
        return self.leboncoin


@dataclass
class FakeSession:
    """Stands in for lbc's HTTP session, recording what would be sent."""

    status: int
    sent: list[str] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)

    def get(self, url: str, **_: Any) -> None:
        self.sent.append(url)

    def request(self, url: str, **_: Any) -> SimpleNamespace:
        self.sent.append(url)
        return SimpleNamespace(ok=False, status_code=self.status)

    def close(self) -> None: ...


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def connections(leboncoin: FakeLeboncoin) -> Connections:
    return Connections(leboncoin)


@pytest.fixture
def cooling(connections: Connections, clock: Clock) -> CoolingLeboncoin:
    return CoolingLeboncoin(connections, clock)


def test_calls_share_one_session_opened_by_the_first(
    cooling: CoolingLeboncoin, connections: Connections, leboncoin: FakeLeboncoin
) -> None:
    assert connections.opened == 0

    cooling.search(text="vélo")
    cooling.get_ad("1")
    cooling.get_user("x")

    assert connections.opened == 1
    assert leboncoin.calls == [
        ("search", {"text": "vélo"}),
        ("get_ad", {"ad_id": "1"}),
        ("get_user", {"user_id": "x"}),
    ]


def test_a_refusal_keeps_every_call_away_until_the_cool_down_ends(
    cooling: CoolingLeboncoin,
    connections: Connections,
    clock: Clock,
    leboncoin: FakeLeboncoin,
) -> None:
    leboncoin.error = DatadomeError("refused")
    with pytest.raises(DatadomeError):
        cooling.get_ad("1")
    leboncoin.error = None

    clock.now = COOL_DOWN_SECONDS - 1
    with pytest.raises(DatadomeError):
        cooling.search()
    with pytest.raises(DatadomeError):
        cooling.get_user("x")
    assert len(leboncoin.calls) == 1
    assert connections.opened == 1

    clock.now = COOL_DOWN_SECONDS
    cooling.get_ad("1")
    assert len(leboncoin.calls) == 2
    assert connections.opened == 2


def test_a_second_refusal_starts_another_cool_down(
    cooling: CoolingLeboncoin, clock: Clock, leboncoin: FakeLeboncoin
) -> None:
    leboncoin.error = DatadomeError("refused")
    for now in (0, COOL_DOWN_SECONDS, COOL_DOWN_SECONDS + 1):
        clock.now = now
        with pytest.raises(DatadomeError):
            cooling.get_ad("1")

    assert len(leboncoin.calls) == 2


def test_missing_content_starts_no_cool_down(
    cooling: CoolingLeboncoin, leboncoin: FakeLeboncoin
) -> None:
    leboncoin.error = NotFoundError("missing")
    for _ in range(2):
        with pytest.raises(NotFoundError):
            cooling.get_ad("1")

    assert len(leboncoin.calls) == 2


def test_lbc_does_not_retry_a_refused_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(status=403)
    monkeypatch.setattr("lbc.mixin.session.requests.Session", lambda **_: session)

    with pytest.raises(DatadomeError):
        connect().get_ad("1")

    assert session.sent == [
        "https://www.leboncoin.fr/",
        "https://api.leboncoin.fr/api/adfinder/v1/classified/1",
    ]


async def test_tools_answer_blocked_during_the_cool_down(
    cooling: CoolingLeboncoin, geocoder: FakeGeocoder, leboncoin: FakeLeboncoin
) -> None:
    leboncoin.error = DatadomeError("refused")
    async with Client(build_server(cooling, geocoder)) as client:
        await client.call_tool("get_ad", {"ad": "1"})
        result = await client.call_tool("search_ads", {})

    assert "Blocked:" in error_text(result)
    assert len(leboncoin.calls) == 1


async def test_a_session_that_cannot_be_opened_is_reported(
    call: Call, leboncoin: FakeLeboncoin
) -> None:
    leboncoin.error = OSError("could not connect")

    result = await call("get_ad", {"ad": "1"})

    assert "Leboncoin did not answer:" in error_text(result)
