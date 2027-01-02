import pytest
from lbc.exceptions import DatadomeError

from leboncoin_mcp import healthcheck
from leboncoin_mcp.server import build_server
from tests.conftest import FakeGeocoder, FakeLeboncoin


async def test_a_search_with_ads_is_healthy(
    leboncoin: FakeLeboncoin, geocoder: FakeGeocoder
) -> None:
    assert await healthcheck.find_failure(build_server(leboncoin, geocoder)) is None


async def test_a_block_is_reported(
    leboncoin: FakeLeboncoin, geocoder: FakeGeocoder
) -> None:
    leboncoin.error = DatadomeError("refused")

    failure = await healthcheck.find_failure(build_server(leboncoin, geocoder))

    assert failure is not None
    assert "Blocked:" in failure


async def test_a_search_without_ads_is_reported(
    leboncoin: FakeLeboncoin, geocoder: FakeGeocoder
) -> None:
    leboncoin.search_raw["ads"] = []

    failure = await healthcheck.find_failure(build_server(leboncoin, geocoder))

    assert failure == "the search returned no ads"


def test_stdio_has_no_server_to_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCP_TRANSPORT", "stdio")

    healthcheck.main()


def test_a_failure_exits_with_its_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    urls: list[str] = []

    async def find_failure(url: str) -> str:
        urls.append(url)
        return "Blocked: refused"

    monkeypatch.setattr(healthcheck, "find_failure", find_failure)
    monkeypatch.setenv("MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("MCP_PATH", "/mcp/secret")

    with pytest.raises(SystemExit, match="Blocked: refused"):
        healthcheck.main()

    assert urls == ["http://127.0.0.1:8000/mcp/secret"]
