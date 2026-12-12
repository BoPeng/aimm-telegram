# aimm-telegram

Telegram notifications for [AI Marketplace Monitor](https://github.com/BoPeng/aimm-core)
(aimm).

aimm searches marketplaces for the items you describe, has an AI rate the listings it finds,
and tells you about the good ones. This plugin lets aimm tell you through a Telegram bot of
your own: in your chat with the bot, in a group, or in a channel.

## Install

```bash
pip install aimm-telegram
```

## Documentation

Setup and options: **[aimm-telegram on the AI Marketplace Monitor documentation](https://ai-marketplace-monitor.readthedocs.io/en/latest/modular/aimm-telegram/index.html)**.

## Develop

```bash
uv venv .venv
uv pip install -p .venv/bin/python -e ../aimm-core -e ../aimm-configure -e . pytest pytest-asyncio mypy types-requests
.venv/bin/python -m pytest
```

## License

AGPL-3.0-or-later. Homepage: https://github.com/BoPeng/aimm-telegram
