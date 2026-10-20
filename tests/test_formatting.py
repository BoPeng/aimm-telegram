"""aimm's Markdown as Telegram HTML, and long messages in parts."""

from aimm_telegram import split_message, to_html
from aimm_telegram.formatting import telegram_length


def test_markdown_becomes_telegram_html() -> None:
    text = "[Great deal (5)] [**Trek & <Co>**](https://demo.example/item/1?a=1&b=2)\n**AI**: ok"
    assert to_html(text) == (
        '[Great deal (5)] <a href="https://demo.example/item/1?a=1&amp;b=2">'
        "<b>Trek &amp; &lt;Co&gt;</b></a>\n<b>AI</b>: ok"
    )


def test_escaped_characters_are_shown_as_they_are() -> None:
    # the digest escapes Markdown characters in titles
    assert to_html(r"- [5] [Bike \*new\* \[2024\]](https://demo.example/1), a\_b") == (
        '- [5] <a href="https://demo.example/1">Bike *new* [2024]</a>, a_b'
    )


def test_what_is_not_a_link_stays_text() -> None:
    assert to_html("[x](javascript:alert(1)) **open") == "[x](javascript:alert(1)) **open"


def test_plain_text_is_only_escaped() -> None:
    assert to_html("**a** <b>", "plain_text") == "**a** &lt;b&gt;"


def test_a_short_message_is_one_part() -> None:
    assert split_message("a\n\nb", 100, to_html) == ["a\n\nb"]


def test_parts_break_between_listings() -> None:
    listing = "[**Bike**](https://demo.example/item/1)\n$100, Houston\n" + "x" * 50
    text = "\n\n".join([listing] * 10)
    parts = split_message(text, 300, to_html)
    assert len(parts) > 1
    assert all(telegram_length(to_html(p)) <= 300 for p in parts)
    # no listing is cut: each part is whole listings
    assert all(p.count("[**Bike**]") == p.count("x" * 50) for p in parts)
    assert "\n\n".join(parts) == text


def test_a_long_line_is_cut_between_words() -> None:
    text = " ".join(["word"] * 100)
    parts = split_message(text, 50, to_html)
    assert all(len(p) <= 50 and not p.startswith(" ") for p in parts)
    assert " ".join(parts) == text
    # a word longer than a message is cut anywhere
    assert split_message("y" * 120, 50, to_html) == ["y" * 50, "y" * 50, "y" * 20]


def test_lengths_count_as_telegram_counts() -> None:
    # an emoji is two UTF-16 code units, and escapes take room
    assert telegram_length("😀") == 2
    parts = split_message("😀" * 30, 20, to_html)
    assert all(telegram_length(p) <= 20 for p in parts)
    assert all(len(to_html(p)) <= 20 for p in split_message("&" * 30, 20, to_html))
