"""Telegram: [notification.*] sections, the Bot API calls (faked), waits and errors."""

from __future__ import annotations

from dataclasses import replace
from logging import getLogger
from typing import Any, Dict, List

import pytest
import requests  # type: ignore
from ai_marketplace_monitor.ai import AIResponse
from ai_marketplace_monitor.channels import notification_section, supported_channels
from ai_marketplace_monitor.digest import Digest, DigestListing, ItemDigest
from ai_marketplace_monitor.notification import (
    RECIPIENT,
    NotificationStatus,
    fields_with_role,
)
from ai_marketplace_monitor.testing import demo_listing
from ai_marketplace_monitor.utils import is_sensitive_key

from aimm_telegram import TelegramError, TelegramNotificationConfig, channel
from tests.conftest import CHAT, TOKEN, FakeResponse


def telegram(**kwargs: Any) -> TelegramNotificationConfig:
    return TelegramNotificationConfig(
        name="telegram", **{"telegram_token": TOKEN, "telegram_chat_id": CHAT, **kwargs}
    )


# ------------------------------------------------------------------------------ sections


def test_the_plugin_is_registered() -> None:
    assert supported_channels["telegram"] is TelegramNotificationConfig


@pytest.mark.parametrize(
    ("name", "values"),
    [
        ("telegram", {"telegram_token": TOKEN}),  # by its name
        ("phone", {"type": "telegram", "telegram_token": TOKEN}),
        ("phone", {"telegram_token": TOKEN}),  # by its options
    ],
)
def test_the_sections_of_telegram(name: str, values: Dict[str, Any]) -> None:
    section = notification_section(name, values)
    assert isinstance(section, TelegramNotificationConfig)
    assert section.telegram_token == TOKEN


def test_the_token_is_a_secret_and_the_chat_is_the_users() -> None:
    assert is_sensitive_key("telegram_token")
    assert not is_sensitive_key("telegram_chat_id")
    assert fields_with_role(TelegramNotificationConfig, RECIPIENT) == ("telegram_chat_id",)


def test_token_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_TOKEN", TOKEN)
    assert telegram(telegram_token="${TELEGRAM_TOKEN}").telegram_token == TOKEN


@pytest.mark.parametrize(
    ("chat_id", "expected"),
    [
        (987654321, "987654321"),
        (" -1001234 ", "-1001234"),
        ("@my_channel", "@my_channel"),
    ],
)
def test_chat_ids(chat_id: Any, expected: str) -> None:
    assert telegram(telegram_chat_id=chat_id).telegram_chat_id == expected


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"telegram_token": " "}, "non-empty telegram_token"),
        ({"telegram_token": "abc:" + "s" * 20}, "bot token from @BotFather"),
        ({"telegram_token": "123456789:bad secret!"}, "bot token from @BotFather"),
        ({"telegram_chat_id": "me"}, "must be a number"),
        ({"telegram_chat_id": True}, "chat id such as"),
    ],
)
def test_invalid_settings_do_not_show_the_token(fields: Dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message) as e:
        telegram(**fields)
    assert "bad secret" not in str(e.value) and "s" * 20 not in str(e.value)


def test_guidance() -> None:
    assert TelegramNotificationConfig.display_name == "Telegram"
    assert "Telegram" in TelegramNotificationConfig.type_description
    starter = TelegramNotificationConfig.starter_config("phone")
    assert starter.startswith('[notification.phone]\ntype = "telegram"\n')
    assert 'telegram_token = "${TELEGRAM_TOKEN}"' in starter
    guide = TelegramNotificationConfig.option_help()
    assert "@BotFather" in guide["telegram_token"]
    assert "getUpdates" in guide["telegram_chat_id"]


# ------------------------------------------------------------------------------ messages


def test_a_message(posts: List[Dict[str, Any]]) -> None:
    assert telegram().send_message("New <bikes>", "A **bike** for $50") is True
    (call,) = posts
    assert call["url"] == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    assert call["json"] == {
        "chat_id": CHAT,
        "text": "<b>New &lt;bikes&gt;</b>\n\nA <b>bike</b> for $50",
        "parse_mode": "HTML",
    }
    assert call["timeout"] == 10


def test_plain_text_messages(posts: List[Dict[str, Any]]) -> None:
    telegram(message_format="plain_text").send_message("t", "A **bike**")
    assert posts[0]["json"]["text"] == "<b>t</b>\n\nA **bike**"


def test_listings_link_and_photo(posts: List[Dict[str, Any]]) -> None:
    listings = [
        demo_listing("7", "Trek Domane", name="bike"),
        demo_listing("8", "Giant TCR", name="bike", image="https://img.example/8.jpg"),
    ]
    assert telegram().notify(
        listings,
        [
            AIResponse(score=5, comment="Great match"),
            AIResponse(score=4, comment="Good"),
        ],
        [NotificationStatus.NOT_NOTIFIED] * 2,
    )
    (call,) = posts
    text = call["json"]["text"]
    assert text.startswith("<b>Found 2 new bikes from demo</b>\n\n")
    assert '<a href="https://demo.example/item/7"><b>Trek Domane</b></a>' in text
    assert "<b>AI</b>: Great match" in text
    # the first photo of the message is its preview
    assert call["json"]["link_preview_options"] == {
        "url": "https://img.example/8.jpg",
        "prefer_large_media": True,
    }


def test_a_long_message_is_sent_in_parts(posts: List[Dict[str, Any]], sleeps: List[float]) -> None:
    listing = demo_listing("1", "Bike", name="bike", image="https://img.example/1.jpg")
    long = replace(listing, description="Nice. " * 500)
    listings = [long] * 4
    telegram().notify(
        listings,
        [AIResponse(score=5, comment="ok")] * 4,
        [NotificationStatus.NOT_NOTIFIED] * 4,
    )
    texts = [call["json"]["text"] for call in posts]
    assert len(texts) == 4
    assert all(len(text) <= 4096 for text in texts)
    assert texts[0].startswith("<b>Found 4 new bikes from demo</b>")
    assert [text[-5:] for text in texts] == ["(1/4)", "(2/4)", "(3/4)", "(4/4)"]
    assert texts[0].count("<a href") == 1 and texts[0].count("</a>") == 1
    # only the first part has the preview
    assert "url" in posts[0]["json"]["link_preview_options"]
    assert all(c["json"]["link_preview_options"] == {"is_disabled": True} for c in posts[1:])
    # a second apart, in one chat
    assert len(sleeps) == 3 and sleeps == pytest.approx([1.1] * 3)


def test_groups_wait_longer(posts: List[Dict[str, Any]], sleeps: List[float]) -> None:
    group = telegram(telegram_chat_id="-1001234")
    group.send_message("a", "b")
    group.send_message("c", "d")
    assert sleeps == pytest.approx([3.0])
    # another chat need not wait
    telegram().send_message("e", "f")
    assert len(sleeps) == 1


def test_the_digest(posts: List[Dict[str, Any]]) -> None:
    match = DigestListing(
        title="Trek *Domane*",
        price="$500",
        url="https://demo.example/item/7",
        location="Houston",
        item="bike",
        time=0,
        rating=5,
    )
    total = ItemDigest("all", searches=3, notified=[match])
    assert telegram().send_digest(Digest(0, 86400, total, [ItemDigest("bike")]))
    text = posts[0]["json"]["text"]
    assert text.startswith("<b>AI Marketplace Monitor daily digest: 1 match</b>")
    assert '[5] <a href="https://demo.example/item/7">Trek *Domane*</a>' in text


# ------------------------------------------------------------------------------ errors


def test_waits_as_long_as_telegram_asks(
    posts: List[Dict[str, Any]], replies: List[FakeResponse], sleeps: List[float]
) -> None:
    replies.append(
        FakeResponse(
            429,
            {
                "ok": False,
                "error_code": 429,
                "description": "Too Many Requests: retry after 7",
                "parameters": {"retry_after": 7},
            },
        )
    )
    assert telegram().send_message("t", "m")
    assert len(posts) == 2
    assert 7 in sleeps


def test_a_long_wait_is_an_error(posts: List[Dict[str, Any]], replies: List[FakeResponse]) -> None:
    replies.append(
        FakeResponse(
            429,
            {"ok": False, "description": "wait", "parameters": {"retry_after": 600}},
        )
    )
    with pytest.raises(TelegramError, match="wait"):
        telegram().send_message("t", "m")


def test_unreadable_formatting_is_sent_as_text(
    posts: List[Dict[str, Any]], replies: List[FakeResponse]
) -> None:
    replies.append(
        FakeResponse(
            400,
            {
                "ok": False,
                "description": "Bad Request: can't parse entities: unclosed tag",
            },
        )
    )
    assert telegram().send_message("A & B", "[**x**](https://demo.example/1)")
    assert "parse_mode" not in posts[1]["json"]
    assert posts[1]["json"]["text"] == "A & B\n\nx"


@pytest.mark.parametrize(
    ("response", "detail"),
    [
        (
            FakeResponse(400, {"ok": False, "description": "Bad Request: chat not found"}),
            "chat not found",
        ),
        (
            FakeResponse(401, {"ok": False, "description": "Unauthorized"}),
            "Unauthorized",
        ),
        (FakeResponse(502, text=f"bad gateway for /bot{TOKEN}/"), "/bot<redacted>/"),
        (FakeResponse(500), "HTTP 500"),
    ],
)
def test_errors_do_not_show_the_token(
    monkeypatch: pytest.MonkeyPatch, response: FakeResponse, detail: str
) -> None:
    monkeypatch.setattr(channel.requests, "post", lambda url, **kwargs: response)
    with pytest.raises(TelegramError) as e:
        telegram().send_message("t", "m")
    assert detail in str(e.value)
    assert TOKEN not in str(e.value)


def test_a_connection_error_does_not_show_the_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(url: str, **kwargs: Any) -> None:
        raise requests.ConnectionError(f"Max retries exceeded with url: {url}")

    monkeypatch.setattr(channel.requests, "post", fail)
    with pytest.raises(TelegramError, match="Could not reach Telegram") as e:
        telegram().send_message("t", "m")
    assert TOKEN not in str(e.value) and "<redacted>" in str(e.value)
    assert e.value.__suppress_context__


def test_failed_sends_are_retried_and_reported(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    calls: List[str] = []

    def fail(url: str, **kwargs: Any) -> None:
        calls.append(url)
        raise requests.ConnectionError(f"cannot reach {url}")

    monkeypatch.setattr(channel.requests, "post", fail)
    with caplog.at_level("DEBUG"):
        sent = telegram(max_retries=2, retry_delay=0).send_message_with_retry(
            "t", "m", logger=getLogger("test")
        )
    assert sent is False
    assert len(calls) == 2
    assert "Max retries reached" in caplog.text
    assert TOKEN not in caplog.text
