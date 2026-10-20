"""A channel that sends messages through a Telegram bot, with the Bot API.

The bot (``telegram_token``, from @BotFather) sends to a chat (``telegram_chat_id``): the
user's own chat with the bot, a group or a channel. Messages are Telegram HTML; one longer
than Telegram's 4096 characters is sent in parts. The photo of the first listing of a
message is its link preview.

Telegram allows a bot about one message a second in a chat, 20 a minute in a group, and 30
a second in all; the channel waits between the messages of a chat, and when Telegram says to
wait (429), waits as long as it says.
"""

import html
import re
import threading
from dataclasses import dataclass
from logging import Logger
from time import monotonic, sleep
from typing import Any, ClassVar, Dict, List, Mapping, Tuple, Type

import requests  # type: ignore
from ai_marketplace_monitor.notification import (
    CHANNEL,
    RECIPIENT,
    PushNotificationConfig,
    notification_field,
)

from .formatting import split_message, telegram_length, to_html

API_URL = "https://api.telegram.org"
TOKEN_ENV = "TELEGRAM_TOKEN"
# Telegram's limit on the text of a message
MAX_LENGTH = 4096
# room for the part number of a message sent in parts, " (12/12)"
PART_ROOM = 10
# seconds between two messages to a chat, and to a group (20 a minute)
CHAT_INTERVAL = 1.1
GROUP_INTERVAL = 3.0
# how often a message Telegram asks to wait for (429) is tried again, and the longest wait
MAX_WAITS = 3
MAX_WAIT = 60.0
TIMEOUT = 10


class TelegramError(RuntimeError):
    """Telegram did not take a message. The message never has the bot token."""


@dataclass
class TelegramNotificationConfig(PushNotificationConfig):
    """Send notifications as Telegram messages from a bot."""

    notify_method = "telegram"
    display_name = "Telegram"
    type_description = "Telegram: messages from your own bot, to you or a group"
    required_fields: ClassVar[List[str]] = ["telegram_token", "telegram_chat_id"]

    telegram_token: str | None = notification_field(CHANNEL)
    telegram_chat_id: str | None = notification_field(RECIPIENT)

    # when each chat (of each bot) may receive its next message, shared by every section
    _next_send: ClassVar[Dict[Tuple[str, str], float]] = {}
    _pace_lock: ClassVar[threading.Lock] = threading.Lock()

    def handle_telegram_token(self: "TelegramNotificationConfig") -> None:
        if self.telegram_token is None:
            return
        # never echo the value: it is a credential
        if not isinstance(self.telegram_token, str) or not self.telegram_token.strip():
            raise ValueError(
                f'A non-empty telegram_token is needed, e.g. telegram_token = "${{{TOKEN_ENV}}}".'
            )
        self.telegram_token = self.telegram_token.strip()
        bot_id, _, secret = self.telegram_token.partition(":")
        if (
            not bot_id.isdigit()
            or not secret
            or not secret.replace("_", "").replace("-", "").isalnum()
        ):
            raise ValueError(
                "telegram_token must be a bot token from @BotFather: digits, a colon, then "
                "letters, digits, '_' and '-'."
            )

    def handle_telegram_chat_id(self: "TelegramNotificationConfig") -> None:
        if self.telegram_chat_id is None:
            return
        if isinstance(self.telegram_chat_id, int) and not isinstance(self.telegram_chat_id, bool):
            self.telegram_chat_id = str(self.telegram_chat_id)
        if not isinstance(self.telegram_chat_id, str) or not self.telegram_chat_id.strip():
            raise ValueError("telegram_chat_id must be a chat id such as 123456789 or @channel.")
        chat_id = self.telegram_chat_id.strip()
        if chat_id.startswith("@"):
            valid = chat_id[1:].replace("_", "").isalnum()
        else:
            valid = chat_id.removeprefix("-").isdigit()
        if not valid:
            raise ValueError(
                f"telegram_chat_id {chat_id} must be a number (negative for a group) or "
                "@ and a public channel's name."
            )
        self.telegram_chat_id = chat_id

    # --- guidance ---------------------------------------------------------------------------

    @classmethod
    def starter_config(cls: Type["TelegramNotificationConfig"], name: str = "") -> str:
        return (
            f"[notification.{name or 'telegram'}]\n"
            'type = "telegram"\n'
            f'telegram_token = "${{{TOKEN_ENV}}}"\n'
            '# and in [user]: telegram_chat_id = "123456789"\n'
        )

    @classmethod
    def option_help(cls: Type["TelegramNotificationConfig"]) -> Mapping[str, Any]:
        return {
            "telegram_token": (
                "The token of your bot: in Telegram, message @BotFather, send /newbot and "
                "follow its questions; it answers with a token such as 123456789:ABC-DEF... "
                f'Keep it out of the file: telegram_token = "${{{TOKEN_ENV}}}" reads the '
                f"environment variable {TOKEN_ENV}."
            ),
            "telegram_chat_id": (
                "Who the bot sends to, set in [user]. For yourself: send your bot any message, "
                "then open https://api.telegram.org/bot<token>/getUpdates in a browser and "
                'copy "chat":{"id":...} (or ask @userinfobot for your id). For a group: add '
                "the bot to it, send a message there, and copy the group's id from getUpdates "
                "(a negative number). For a public channel: @ and its name, with the bot as "
                "an admin."
            ),
        }

    @classmethod
    def configure_tools(
        cls: Type["TelegramNotificationConfig"], provider: str
    ) -> List[Dict[str, Any]]:
        """The tools of aimm's configure chat: find the chat id, send a test message."""
        from .configure import tools

        return tools(provider)

    @classmethod
    def playbook(cls: Type["TelegramNotificationConfig"], kind: str) -> str:
        """What the configure chat's playbook says about setting up Telegram."""
        from .configure import playbook

        return playbook(kind)

    # --- sending ----------------------------------------------------------------------------

    def is_group(self: "TelegramNotificationConfig") -> bool:
        """Whether the chat is a group or a channel (a negative id or an @name)."""
        return str(self.telegram_chat_id).startswith(("-", "@"))

    def messages(self: "TelegramNotificationConfig", title: str, message: str) -> List[str]:
        """The texts sent for a message: the title in bold, then the message, in parts."""
        fmt = self.message_format or "markdown"
        header = f"<b>{html.escape(title, quote=False)}</b>\n\n"
        room = MAX_LENGTH - telegram_length(header) - PART_ROOM
        parts = split_message(message, room, lambda text: to_html(text, fmt)) or [""]
        texts = [to_html(part, fmt) for part in parts]
        texts[0] = header + texts[0]
        if len(texts) > 1:
            texts = [f"{text} ({i}/{len(texts)})" for i, text in enumerate(texts, 1)]
        return texts

    def link_preview(self: "TelegramNotificationConfig") -> Dict[str, Any] | None:
        """The photo of the first listing with one, as the link preview."""
        for listing in self.message_listings:
            if listing.image.startswith(("https://", "http://")):
                return {"url": listing.image, "prefer_large_media": True}
        return None

    def send_message(
        self: "TelegramNotificationConfig",
        title: str,
        message: str,
        logger: Logger | None = None,
    ) -> bool:
        preview = self.link_preview()
        for i, text in enumerate(self.messages(title, message)):
            payload: Dict[str, Any] = {
                "chat_id": self.telegram_chat_id,
                "text": text,
                "parse_mode": "HTML",
            }
            if i > 0:
                payload["link_preview_options"] = {"is_disabled": True}
            elif preview is not None:
                payload["link_preview_options"] = preview
            self._send(payload, logger)
        # aimm logs the message it sent
        return True

    def _send(
        self: "TelegramNotificationConfig",
        payload: Dict[str, Any],
        logger: Logger | None,
    ) -> None:
        """Send one message, waiting for the chat, and as long as Telegram asks."""
        for _ in range(MAX_WAITS + 1):
            self._pace()
            status, reply = self._post("sendMessage", payload)
            if reply.get("ok"):
                return
            wait = (reply.get("parameters") or {}).get("retry_after")
            if status == 429 and isinstance(wait, (int, float)) and wait <= MAX_WAIT:
                if logger:
                    logger.debug(f"Telegram asks to wait {wait} seconds.")
                sleep(wait)
                continue
            description = str(reply.get("description") or f"HTTP {status}")
            if status == 400 and "parse entities" in description and "parse_mode" in payload:
                # formatting Telegram cannot read: send the text as it reads
                payload = {k: v for k, v in payload.items() if k != "parse_mode"}
                payload["text"] = html.unescape(_strip_tags(payload["text"]))
                continue
            raise TelegramError(f"Telegram did not send the message: {self._redact(description)}")
        raise TelegramError("Telegram did not send the message: too many requests.")

    def _post(
        self: "TelegramNotificationConfig", method: str, payload: Dict[str, Any]
    ) -> Tuple[int, Dict[str, Any]]:
        """Call a Bot API method: the HTTP status and Telegram's reply."""
        try:
            response = requests.post(
                f"{API_URL}/bot{self.telegram_token}/{method}",
                json=payload,
                timeout=TIMEOUT,
            )
        except requests.RequestException as e:
            # the address has the token: neither it nor the original error is shown
            raise TelegramError(f"Could not reach Telegram: {self._redact(str(e))}") from None
        try:
            reply = response.json()
        except ValueError:
            reply = {"ok": False, "description": response.text[:200]}
        return response.status_code, reply if isinstance(reply, dict) else {"ok": False}

    def _pace(self: "TelegramNotificationConfig") -> None:
        """Wait until the chat may receive another message from the bot."""
        key = (str(self.telegram_token).partition(":")[0], str(self.telegram_chat_id))
        interval = GROUP_INTERVAL if self.is_group() else CHAT_INTERVAL
        with self._pace_lock:
            now = monotonic()
            at = max(now, self._next_send.get(key, now))
            self._next_send[key] = at + interval
        if at > now:
            sleep(at - now)

    def _redact(self: "TelegramNotificationConfig", text: str) -> str:
        if not self.telegram_token:
            return text
        return text.replace(self.telegram_token, "<redacted>")


def _strip_tags(text: str) -> str:
    """The text of Telegram HTML, without its tags."""
    return re.sub(r"<[^>]+>", "", text)
