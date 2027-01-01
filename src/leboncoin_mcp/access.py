import time
from collections.abc import Callable
from threading import Lock
from typing import Any

import lbc
from lbc import Ad, Search, User
from lbc.exceptions import DatadomeError

from leboncoin_mcp.server import COOL_DOWN_MINUTES, Leboncoin

COOL_DOWN_SECONDS = COOL_DOWN_MINUTES * 60
# A call makes up to three requests: MCP clients commonly give up after 60 seconds.
REQUEST_TIMEOUT_SECONDS = 15


def connect() -> lbc.Client:
    """Opens a session, which already sends Leboncoin a request.

    lbc retries a refusal at once, with two requests each time: none is wanted.
    """
    return lbc.Client(timeout=REQUEST_TIMEOUT_SECONDS, max_retries=0)


class CoolingLeboncoin:
    """Leaves Leboncoin alone for a while after it refuses a request.

    The refused session is dropped, since without lbc's retries nothing else
    would ever replace it.
    """

    def __init__(
        self,
        connect: Callable[[], Leboncoin],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._connect = connect
        self._clock = clock
        self._client: Leboncoin | None = None
        self._resumes_at: float | None = None
        self._lock = Lock()

    def search(self, **kwargs: Any) -> Search:
        return self._ask(lambda client: client.search(**kwargs))

    def get_ad(self, ad_id: str | int) -> Ad:
        return self._ask(lambda client: client.get_ad(ad_id))

    def get_user(self, user_id: str) -> User:
        return self._ask(lambda client: client.get_user(user_id))

    def _ask[T](self, request: Callable[[Leboncoin], T]) -> T:
        client = self._ready_client()
        try:
            return request(client)
        except DatadomeError:
            with self._lock:
                self._client = None
                self._resumes_at = self._clock() + COOL_DOWN_SECONDS
            raise

    def _ready_client(self) -> Leboncoin:
        # Tools run in threads: the lock keeps them from opening a session each.
        with self._lock:
            if self._resumes_at is not None and self._clock() < self._resumes_at:
                raise DatadomeError("Cooling down after a refusal.")
            if self._client is None:
                self._client = self._connect()
            return self._client
