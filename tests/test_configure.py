"""The configure chat's Telegram tools: find the chat id and send a test, with the API faked."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import pytest

from aimm_telegram import TelegramNotificationConfig
from aimm_telegram import configure as cfg
from tests.conftest import CHAT, TOKEN, FakeResponse

ME = FakeResponse(200, {"ok": True, "result": {"id": 1, "is_bot": True, "username": "aimm_bot"}})


def updates(*chats: Dict[str, Any]) -> FakeResponse:
    return FakeResponse(
        200,
        {
            "ok": True,
            "result": [
                {"update_id": i, "message": {"message_id": i, "chat": chat, "text": "hi"}}
                for i, chat in enumerate(chats)
            ],
        },
    )


class FakeGets:
    """The Bot API's answers to GETs, in order, and the URLs asked."""

    def __init__(self) -> None:
        self.answers: List[Any] = []
        self.urls: List[str] = []

    def answer(self, *responses: Any) -> None:
        self.answers.extend(responses)

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.urls.append(url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def gets(monkeypatch: pytest.MonkeyPatch) -> FakeGets:
    fake = FakeGets()
    monkeypatch.setattr(cfg.requests, "get", fake.get)
    return fake


def test_the_tools_and_playbook_are_offered() -> None:
    tools = {t["name"]: t for t in TelegramNotificationConfig.configure_tools("telegram")}
    assert set(tools) == {"find_chat_id", "send_test"}
    assert "confirm" not in tools["find_chat_id"] and tools["send_test"]["confirm"]
    text = TelegramNotificationConfig.playbook("notification")
    assert "telegram.find_chat_id" in text and "TELEGRAM_TOKEN" in text
    assert TelegramNotificationConfig.playbook("ai") == ""


def test_find_chat_id_lists_the_chats_without_using_up_updates(gets: FakeGets) -> None:
    gets.answer(
        ME,
        updates(
            {"id": 111, "type": "private", "first_name": "Ann", "username": "ann"},
            {"id": -100222, "type": "supergroup", "title": "Deals"},
            {"id": 111, "type": "private", "first_name": "Ann", "username": "ann"},
        ),
    )
    result = cfg.find_chat_id({"telegram_token": TOKEN})
    assert result["bot"] == "@aimm_bot"
    assert result["chats"] == [
        {"id": "-100222", "type": "supergroup", "title": "Deals"},
        {"id": "111", "type": "private", "username": "@ann", "name": "Ann"},
    ]
    # no offset: Telegram keeps the updates
    assert [u.rsplit("/", 1)[-1] for u in gets.urls] == ["getMe", "getUpdates"]


def test_find_chat_id_finds_a_group_the_bot_was_added_to(gets: FakeGets) -> None:
    added = {
        "update_id": 1,
        "my_chat_member": {"chat": {"id": -5, "type": "group", "title": "Family"}},
    }
    gets.answer(ME, FakeResponse(200, {"ok": True, "result": [added]}))
    assert cfg.find_chat_id({"telegram_token": TOKEN})["chats"] == [
        {"id": "-5", "type": "group", "title": "Family"}
    ]


def test_with_no_messages_the_user_is_told_to_message_the_bot(gets: FakeGets) -> None:
    gets.answer(ME, FakeResponse(200, {"ok": True, "result": []}))
    result = cfg.find_chat_id({"telegram_token": TOKEN})
    assert result["chats"] == [] and "send @aimm_bot a message" in result["hint"]


def test_the_token_comes_from_the_environment_without_a_section(
    gets: FakeGets, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError, match="TELEGRAM_TOKEN"):
        cfg.find_chat_id({})
    monkeypatch.setenv("TELEGRAM_TOKEN", TOKEN)
    gets.answer(ME, updates())
    cfg.find_chat_id({"telegram_chat_id": CHAT, "email": "me@example.com"})
    assert TOKEN in gets.urls[0]


def test_errors_never_show_the_token(gets: FakeGets) -> None:
    import requests  # type: ignore

    gets.answer(FakeResponse(401, {"ok": False, "description": "Unauthorized"}))
    with pytest.raises(RuntimeError, match="does not know this bot token") as e:
        cfg.find_chat_id({"telegram_token": TOKEN})
    assert TOKEN not in str(e.value)
    gets.answer(requests.ConnectionError(f"no route to /bot{TOKEN}/getMe"))
    with pytest.raises(RuntimeError, match="Could not reach") as e:
        cfg.find_chat_id({"telegram_token": TOKEN})
    assert TOKEN not in str(e.value)
    gets.answer(ME, FakeResponse(409, {"ok": False, "description": "Conflict: webhook"}))
    with pytest.raises(RuntimeError, match="webhook"):
        cfg.find_chat_id({"telegram_token": TOKEN})


def test_a_bad_token_is_reported_by_the_channel() -> None:
    with pytest.raises(ValueError, match="bot token from @BotFather"):
        cfg.find_chat_id({"telegram_token": "not a token"})


def test_send_test_sends_through_the_channel(posts: List[Dict[str, Any]]) -> None:
    with pytest.raises(ValueError, match="find_chat_id"):
        cfg.send_test({"telegram_token": TOKEN})
    result = cfg.send_test({"telegram_token": TOKEN, "telegram_chat_id": CHAT})
    assert result == {"sent": True, "chat_id": CHAT}
    assert posts[0]["url"].endswith("/sendMessage") and posts[0]["json"]["chat_id"] == CHAT
    assert "test message" in posts[0]["json"]["text"]


# --- through aimm-configure -------------------------------------------------------------------


async def test_the_configure_chat_runs_the_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    gets: FakeGets,
    posts: List[Dict[str, Any]],
) -> None:
    configure = pytest.importorskip("aimm_configure")
    monkeypatch.setenv("TELEGRAM_TOKEN", TOKEN)
    path = tmp_path / "config.toml"
    path.write_text(
        '[notification.telegram]\ntype = "telegram"\ntelegram_token = "${TELEGRAM_TOKEN}"\n'
        f'[user]\ntelegram_chat_id = "{CHAT}"\n'
    )

    class Yes:
        async def say(self, text: str, kind: str = "info") -> None:
            pass

        async def ask(self, prompt: str) -> str:
            raise EOFError

        async def confirm(self, prompt: str) -> bool:
            return True

    tools = configure.ConfigTools(path, ui=Yes())
    assert {"telegram.find_chat_id", "telegram.send_test"} <= set(tools.plugin_tools)
    gets.answer(ME, updates({"id": 42, "type": "private", "first_name": "Bo"}))
    result = await tools.call("telegram.find_chat_id", {})
    assert result["chats"] == [{"id": "42", "type": "private", "name": "Bo"}]
    assert TOKEN in gets.urls[0]

    result = await tools.call("telegram.send_test", {})
    assert result["sent"] is True and posts[0]["json"]["chat_id"] == CHAT
    # not confirmed: nothing is sent
    no = configure.ConfigTools(path)
    assert (await no.call("telegram.send_test", {}))["confirm_required"] is True
    assert len(posts) == 1

    guide = tools.guide("notification")
    assert "telegram.find_chat_id" in guide["tools"]
    assert "telegram.find_chat_id" in guide["playbook"]
