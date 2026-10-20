"""Fixtures for all tests: no network, the Bot API faked, and no real waits."""

from typing import Any, Dict, List

import pytest

TOKEN = "123456789:AAFakeSecret_token-0123456789abcdef"
CHAT = "987654321"


class FakeResponse:
    """What requests returns: a status and Telegram's JSON reply (or text)."""

    def __init__(self, status_code: int = 200, body: Any = None, text: str = "") -> None:
        self.status_code = status_code
        self.ok = 200 <= status_code < 300
        self._body = body
        self.text = text or ("" if body is None else str(body))

    def json(self) -> Any:
        if self._body is None:
            raise ValueError("no body")
        return self._body


SENT = FakeResponse(200, {"ok": True, "result": {"message_id": 1}})


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests set TELEGRAM_TOKEN themselves; each starts with no chat waiting."""
    from aimm_telegram import TelegramNotificationConfig

    monkeypatch.delenv("TELEGRAM_TOKEN", raising=False)
    monkeypatch.setattr(TelegramNotificationConfig, "_next_send", {})


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """A request a test did not fake fails."""
    import requests  # type: ignore

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("tests must not use the network")

    monkeypatch.setattr(requests.Session, "request", refuse)
    monkeypatch.setattr(requests, "post", refuse)
    monkeypatch.setattr(requests, "get", refuse)


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> List[float]:
    """The waits of the channel, recorded instead of slept: its clock moves by them."""
    from aimm_telegram import channel

    waits: List[float] = []
    now = [1000.0]

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(channel, "sleep", sleep)
    monkeypatch.setattr(channel, "monotonic", lambda: now[0])
    return waits


@pytest.fixture
def replies(monkeypatch: pytest.MonkeyPatch) -> List[FakeResponse]:
    """What the Bot API answers, in order; then it sends."""
    return []


@pytest.fixture
def posts(monkeypatch: pytest.MonkeyPatch, replies: List[FakeResponse]) -> List[Dict[str, Any]]:
    """The Bot API calls: each one's URL and keyword arguments."""
    from aimm_telegram import channel

    calls: List[Dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        calls.append({"url": url, **kwargs})
        return replies.pop(0) if replies else SENT

    monkeypatch.setattr(channel.requests, "post", fake_post)
    return calls
