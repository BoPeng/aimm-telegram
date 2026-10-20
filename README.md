# aimm-telegram

Telegram notifications for [AI Marketplace Monitor](https://github.com/BoPeng/ai-marketplace-monitor)
(aimm).

aimm searches marketplaces for the items you describe, has an AI rate the listings it finds,
and tells you about the good ones. This plugin lets aimm tell you through a Telegram bot of
your own: in your chat with the bot, in a group, or in a channel.

## Install

```bash
pip install aimm-telegram
```

## Set up

1. **A bot.** In Telegram, message [@BotFather](https://t.me/BotFather), send `/newbot` and
   answer its questions. It gives you a token such as `123456789:ABC-DEF...`. Put it in the
   environment variable `TELEGRAM_TOKEN` (for example in your shell profile).
2. **A chat id.** Send your new bot any message (it must be messaged first: bots cannot start
   a chat), then open `https://api.telegram.org/bot<token>/getUpdates` in a browser and copy
   the number after `"chat":{"id":`. For a group, add the bot to the group, send a message
   there and copy the group's id the same way (a negative number). For a public channel, make
   the bot an admin and use `@` and the channel's name.
3. Add the bot to aimm's config, and the chat id to `[user]`:

```toml
[notification.telegram]
type = "telegram"
telegram_token = "${TELEGRAM_TOKEN}"
# digest_at = "08:00"            # a daily digest at 8 am

[user]
telegram_chat_id = "123456789"
notify_with = ["telegram"]       # leave out to be notified through every channel
```

The token belongs in the base config (`~/.ai-marketplace-monitor/config.toml`) or the
environment, never in a tenant's file; each tenant's `[user]` names its own chat. A section
can set its own `telegram_chat_id` to send somewhere else (a group, say).

## In aimm's configure chat

With [aimm-configure](https://github.com/BoPeng/aimm-configure) installed, the chat can set
Telegram up for you: `telegram.find_chat_id` lists the chats your bot has seen (send the bot a
message first), so nobody copies ids from getUpdates, and `telegram.send_test` sends a test
message once you agree.

## What you receive

- One message per batch of new, updated or discounted listings: the title in bold, then each
  listing with its link, price, location, seller and the AI's comment. The photo of the
  first listing shows as the message's preview.
- With `digest_at` set on the section, the short daily digest.

Messages are sent as Telegram HTML (aimm's Markdown converted; `message_format =
"plain_text"` sends them without formatting). A message longer than Telegram's 4096
characters is sent in parts, numbered `(1/2)`, `(2/2)`, broken between paragraphs (between listings where it can).

Telegram lets a bot send about one message a second to a chat and 20 a minute to a group:
the channel waits between messages to the same chat, and when Telegram says to slow down, it
waits as long as Telegram asks. aimm's shared delivery settings (`max_retries`,
`retry_delay`, `rate_limit_enabled`, ...) apply as well. Errors never show the bot token.

## Develop

```bash
uv venv .venv
uv pip install -p .venv/bin/python -e ../aimm -e ../aimm-configure -e . pytest pytest-asyncio mypy types-requests
.venv/bin/python -m pytest
```

## License

AGPL-3.0-or-later. Homepage: https://github.com/BoPeng/aimm-telegram
