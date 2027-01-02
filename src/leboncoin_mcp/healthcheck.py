"""Tells Docker whether the running server still gets Ads from Leboncoin."""

import os
import sys

import anyio
from mcp import Client
from mcp.server import MCPServer
from mcp.types import TextContent

from leboncoin_mcp import Settings

# Under the image's HEALTHCHECK timeout, so that the reason gets reported.
DEADLINE_SECONDS = 50


async def find_failure(server: str | MCPServer) -> str | None:
    """Searches through the MCP protocol, as an assistant would."""
    try:
        with anyio.fail_after(DEADLINE_SECONDS):
            async with Client(server) as client:
                result = await client.call_tool(
                    "search_ads", {"text": "vélo", "limit": 1}
                )
    except TimeoutError:
        return f"no answer within {DEADLINE_SECONDS} seconds"
    if result.is_error:
        return " ".join(b.text for b in result.content if isinstance(b, TextContent))
    if not (result.structured_content or {}).get("ads"):
        return "the search returned no ads"
    return None


def main() -> None:
    settings = Settings.from_env(os.environ)
    # Over stdio there is no server to ask: the client owns the only one.
    if settings.transport == "stdio":
        return
    host = "127.0.0.1" if settings.host == "0.0.0.0" else settings.host
    url = f"http://{host}:{settings.port}{settings.path}"
    if failure := anyio.run(find_failure, url):
        sys.exit(failure)


if __name__ == "__main__":  # pragma: no cover - run by Docker
    main()
