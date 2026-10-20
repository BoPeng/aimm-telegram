"""Telegram through aimm's engine: the demo marketplace and AI, notified by a faked bot.

The base config has the Telegram section with the bot token; the tenant's file has its item and
its ``[user]`` with its chat id.
"""

from __future__ import annotations

from typing import Any, Dict, List

import pytest
from ai_marketplace_monitor.engine import Engine, EngineOptions, MemorySource
from ai_marketplace_monitor.evaluations import NOTIFIED, iter_evaluations
from ai_marketplace_monitor.seller import Seller
from ai_marketplace_monitor.testing import (
    DemoAI,
    DemoMarketplace,
    MemoryStore,
    demo_listing,
    install_demo_providers,
)

from tests.conftest import TOKEN

FAST: Dict[str, Any] = {
    "poll_interval": 0,
    "notify_settle": 0.005,
    "retry_delay": 0.005,
    "idle_wait": 0.02,
}


def stock(engine: Engine) -> None:
    for marketplace in engine.instances(DemoMarketplace):
        found = [demo_listing("1", "Trek road bike"), demo_listing("2", "Rusty bike")]
        marketplace.results = {"bike": found}
        for listing in found:
            marketplace.details[listing.id] = demo_listing(
                listing.id,
                listing.title,
                description="Good.",
                seller_id=f"s{listing.id}",
            )
            marketplace.sellers[f"s{listing.id}"] = Seller(id=f"s{listing.id}", name="Pat")


async def test_each_tenant_is_notified_in_its_own_chat(
    monkeypatch: pytest.MonkeyPatch, posts: List[Dict[str, Any]]
) -> None:
    install_demo_providers(monkeypatch)
    monkeypatch.setenv("TELEGRAM_TOKEN", TOKEN)
    base = {
        "monitor": {"tenant_sections": ["item", "user"]},
        "marketplace": {"demo": {"search_city": "houston"}},
        "ai": {"demo": {}},
        "notification": {"telegram": {"telegram_token": "${TELEGRAM_TOKEN}"}},
    }
    source = MemorySource(base)
    item = {"bike": {"search_phrases": "bike"}}
    source.set("alice", {"item": item, "user": {"telegram_chat_id": "111"}})
    source.set("bob", {"item": item, "user": {"telegram_chat_id": -222}})
    engine = Engine(source, EngineOptions(**FAST), store=MemoryStore())
    engine.open()
    assert engine.errors == {}
    stock(engine)
    engine.instances(DemoAI)[0].default_answer = "Rating 5: Great match."
    await engine.start()
    await engine.drain()

    for user in ("alice", "bob"):
        records = [r.stage for r in iter_evaluations(engine.tenants[user].store)]
        assert records == [NOTIFIED, NOTIFIED]
    assert {call["url"] for call in posts} == {f"https://api.telegram.org/bot{TOKEN}/sendMessage"}
    sent = sorted((call["json"]["chat_id"], call["json"]["text"]) for call in posts)
    assert [chat for chat, _ in sent] == ["-222", "111"]
    for _, text in sent:
        assert text.startswith("<b>Found 2 new bikes from demo</b>")
        assert '<a href="https://demo.example/item/1"><b>Trek road bike</b></a>' in text
        assert "<b>AI</b>: Great match." in text
    await engine.stop()
