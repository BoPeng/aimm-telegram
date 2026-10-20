"""The tools and playbook text this channel adds to aimm's configure chat.

aimm-configure calls ``TelegramNotificationConfig.configure_tools`` and ``playbook``; the tools
are plain dicts, so this module needs no import of aimm-configure. Each ``run`` gets the values
in effect of the section (with ``[user]``'s values under it, ``${VAR}`` read) and finds values
for the AI to set; it never changes the configuration.
"""

import os
from dataclasses import fields
from typing import TYPE_CHECKING, Any, Dict, List, Mapping, Tuple, Type

import requests  # type: ignore

if TYPE_CHECKING:
    from .channel import TelegramNotificationConfig

TEST_TITLE = "AI Marketplace Monitor test"
TEST_MESSAGE = (
    "This is a test message from AI Marketplace Monitor. If you can read it, Telegram "
    "notifications work."
)


def _cls() -> Type["TelegramNotificationConfig"]:
    from .channel import TelegramNotificationConfig

    return TelegramNotificationConfig


def channel(section: Mapping[str, Any]) -> "TelegramNotificationConfig":
    """The channel of a section's values; the token from TELEGRAM_TOKEN if it has none."""
    from .channel import TOKEN_ENV

    cls = _cls()
    allowed = {f.name for f in fields(cls)} - {"name"}
    values = {k: v for k, v in section.items() if k in allowed and v is not None}
    if not values.get("telegram_token"):
        values["telegram_token"] = os.environ.get(TOKEN_ENV) or None
    if not values.get("telegram_token"):
        raise ValueError(
            f'There is no bot token: set telegram_token (e.g. "${{{TOKEN_ENV}}}") or the '
            f"environment variable {TOKEN_ENV}. @BotFather gives one for /newbot."
        )
    return cls.from_section("telegram", values)


def _get(bot: "TelegramNotificationConfig", method: str) -> Tuple[int, Dict[str, Any]]:
    """Call a read-only Bot API method: the HTTP status and Telegram's reply."""
    from .channel import API_URL, TIMEOUT, TelegramError

    try:
        response = requests.get(f"{API_URL}/bot{bot.telegram_token}/{method}", timeout=TIMEOUT)
    except requests.RequestException as e:
        # the address has the token: neither it nor the original error is shown
        raise TelegramError(f"Could not reach Telegram: {bot._redact(str(e))}") from None
    try:
        reply = response.json()
    except ValueError:
        reply = {"ok": False, "description": response.text[:200]}
    return response.status_code, reply if isinstance(reply, dict) else {"ok": False}


def _result(bot: "TelegramNotificationConfig", method: str) -> Any:
    from .channel import TelegramError

    status, reply = _get(bot, method)
    if reply.get("ok"):
        return reply.get("result")
    description = bot._redact(str(reply.get("description") or f"HTTP {status}"))
    if status in (401, 404):
        raise TelegramError(
            f"Telegram does not know this bot token ({description}): copy the token @BotFather "
            "gave again, or send /token to @BotFather for a new one."
        )
    if status == 409:
        raise TelegramError(
            f"The bot has a webhook, so Telegram does not keep its updates ({description}). "
            "Find the chat id another way (e.g. @userinfobot), or delete the webhook."
        )
    raise TelegramError(f"Telegram refused {method}: {description}")


def _chat_of(update: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The chat an update is from: a message, a post, or the bot added to a chat."""
    for key in (
        "message",
        "edited_message",
        "channel_post",
        "edited_channel_post",
        "my_chat_member",
        "chat_member",
        "chat_join_request",
    ):
        part = update.get(key)
        if isinstance(part, Mapping) and isinstance(part.get("chat"), Mapping):
            return part["chat"]
    query = update.get("callback_query")
    if isinstance(query, Mapping) and isinstance(query.get("message"), Mapping):
        chat = query["message"].get("chat")
        return chat if isinstance(chat, Mapping) else None
    return None


def find_chat_id(section: Mapping[str, Any]) -> Dict[str, Any]:
    """The chats the bot has seen lately, for telegram_chat_id.

    Reads getUpdates without an offset, so the updates are neither acknowledged nor used up.
    """
    bot = channel(section)
    me = _result(bot, "getMe") or {}
    name = f"@{me['username']}" if me.get("username") else "the bot"
    updates = _result(bot, "getUpdates") or []
    chats: Dict[str, Dict[str, Any]] = {}
    for update in updates if isinstance(updates, list) else []:
        chat = _chat_of(update) if isinstance(update, Mapping) else None
        if chat is None or chat.get("id") is None:
            continue
        found: Dict[str, Any] = {"id": str(chat["id"]), "type": chat.get("type", "")}
        if chat.get("title"):
            found["title"] = chat["title"]
        if chat.get("username"):
            found["username"] = f"@{chat['username']}"
        person = " ".join(str(chat[k]) for k in ("first_name", "last_name") if chat.get(k))
        if person:
            found["name"] = person
        # the latest update of a chat says best what it is now (e.g. a group made a supergroup)
        chats.pop(found["id"], None)
        chats[found["id"]] = found
    result: Dict[str, Any] = {"bot": name, "chats": list(chats.values())}
    if not chats:
        result["hint"] = (
            f"Telegram has no recent messages to {name}. Ask the user to send {name} a message "
            "(for a group: add the bot to the group and send a message there), then run this "
            "again. Telegram keeps a bot's updates for 24 hours."
        )
    else:
        result["hint"] = (
            "Set telegram_chat_id in [user] to the id of the user's chat: a private chat for "
            "the user, a negative id for a group."
        )
    return result


def send_test(section: Mapping[str, Any]) -> Dict[str, Any]:
    """Send a test message to telegram_chat_id, through the channel's own code."""
    bot = channel(section)
    if not bot.telegram_chat_id:
        raise ValueError(
            "There is no telegram_chat_id to send to: find it with telegram.find_chat_id and "
            "set it in [user]."
        )
    bot.send_message(TEST_TITLE, TEST_MESSAGE)
    return {"sent": True, "chat_id": bot.telegram_chat_id}


def tools(provider: str) -> List[Dict[str, Any]]:
    return [
        {
            "name": "find_chat_id",
            "help": (
                "The chats the bot has seen lately (id, type, title or name), for "
                "telegram_chat_id in [user]; the user first sends the bot a message. Also "
                "checks the bot token."
            ),
            "args": {},
            "run": find_chat_id,
        },
        {
            "name": "send_test",
            "help": "Send a test message to telegram_chat_id, to check the setup.",
            "args": {},
            "run": send_test,
            "confirm": "Send a test message to your Telegram chat?",
        },
    ]


def playbook(kind: str) -> str:
    if kind != "notification":
        return ""
    return (
        "- The bot token comes from @BotFather in Telegram (send /newbot). It belongs in the "
        'environment: telegram_token = "${TELEGRAM_TOKEN}" in the base config\'s '
        "[notification.telegram] section.\n"
        "- Who receives is telegram_chat_id in [user]. Rather than having the user open "
        "getUpdates and copy the id, ask them to send the bot any message (or, for a group, add the bot "
        "and send a message there), then run telegram.find_chat_id and set the id of their "
        "chat. A group's id is negative; a public channel is @name with the bot as an admin.\n"
        "- When it is set, offer telegram.send_test to check that messages arrive."
    )
