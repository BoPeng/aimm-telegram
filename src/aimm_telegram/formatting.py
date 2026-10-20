r"""Telegram's HTML from aimm's messages, and long messages split to fit Telegram's limit.

aimm writes Markdown with bold (``**text**``), links (``[text](url)``) and backslash escapes
(``\*``). Telegram's MarkdownV2 needs nearly every punctuation mark escaped, so messages are
sent as Telegram HTML instead, which needs only ``&``, ``<`` and ``>`` escaped.
"""

import html
import re
from typing import Callable, List, Sequence

# a backslash escape of aimm's Markdown, and the characters it escapes
_ESCAPE = re.compile(r"\\([\\`*_\[\]])")
_ESCAPED = "\\`*_[]"
# private-use characters stand for escaped characters while the Markdown is converted
_PLACEHOLDER = 0xE000
_RESTORE = {_PLACEHOLDER + i: c for i, c in enumerate(_ESCAPED)}
# a link: its text may hold [balanced] brackets, so that "[5] [title](url)" links the title
_LINK = re.compile(r"\[((?:[^\[\]]|\[[^\[\]]*\])+?)\]\((https?://[^\s()\"<>]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")


def to_html(text: str, message_format: str = "markdown") -> str:
    """The text as Telegram HTML: aimm's Markdown converted, or plain text escaped."""
    if message_format != "markdown":
        return html.escape(text, quote=False)
    text = _ESCAPE.sub(lambda m: chr(_PLACEHOLDER + _ESCAPED.index(m.group(1))), text)
    text = html.escape(text, quote=False)
    text = _LINK.sub(lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', text)
    text = _BOLD.sub(r"<b>\1</b>", text)
    return text.translate(_RESTORE)


def telegram_length(text: str) -> int:
    """The length of a text as Telegram counts it: in UTF-16 code units."""
    return len(text.encode("utf-16-le")) // 2


def split_message(text: str, limit: int, render: Callable[[str], str]) -> List[str]:
    """The text in parts whose rendering fits ``limit``.

    Parts break between paragraphs (a listing each), else between lines, else between words;
    each part is rendered on its own, so no link or bold text is cut across two messages.
    """
    return [part for part in _pack(text, limit, render, ("\n\n", "\n")) if part.strip()]


def _fits(text: str, limit: int, render: Callable[[str], str]) -> bool:
    return telegram_length(render(text)) <= limit


def _pack(
    text: str, limit: int, render: Callable[[str], str], separators: Sequence[str]
) -> List[str]:
    if _fits(text, limit, render):
        return [text]
    if not separators:
        return _cut(text, limit, render)
    separator, finer = separators[0], separators[1:]
    parts: List[str] = []
    current: str | None = None
    for piece in text.split(separator):
        if not _fits(piece, limit, render):
            if current is not None:
                parts.append(current)
                current = None
            parts.extend(_pack(piece, limit, render, finer))
            continue
        joined = piece if current is None else f"{current}{separator}{piece}"
        if _fits(joined, limit, render):
            current = joined
        else:
            assert current is not None
            parts.append(current)
            current = piece
    if current is not None:
        parts.append(current)
    return parts


def _cut(text: str, limit: int, render: Callable[[str], str]) -> List[str]:
    """A line too long for a message, cut at spaces (or anywhere, for a long word)."""
    parts: List[str] = []
    while text:
        # the longest start of the text that fits
        low, high = 1, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if _fits(text[:middle], limit, render):
                low = middle
            else:
                high = middle - 1
        cut = low if low == len(text) else text.rfind(" ", 0, low + 1)
        if cut <= 0:
            cut = low
        parts.append(text[:cut])
        text = text[cut:].lstrip(" ")
    return parts
