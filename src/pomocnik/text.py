"""Text helpers: folding Polish letters, HTML to plain lines, language of a text."""

from __future__ import annotations

import re
import unicodedata
from html.parser import HTMLParser

_SPECIAL = str.maketrans({"ł": "l", "Ł": "L", "’": "'", "‘": "'", "–": "-", "—": "-", "\u00a0": " ", "\u2011": "-"})


def plain(text: str) -> str:
    """No diacritics, same length and case: positions found in the result are valid in the original."""
    return "".join(unicodedata.normalize("NFD", c)[0] for c in text.translate(_SPECIAL))


def fold(text: str) -> str:
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in plain(text))


_BLOCKS = {"p", "div", "br", "ul", "ol", "li", "section", "article", "table", "tr", "header", "footer", "main", "aside",
           "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd", "pre", "blockquote"}
_HIDDEN = {"script", "style", "title", "template", "noscript", "svg"}


class _Lines(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines, self.now, self.hidden = [], "", 0

    def flush(self, start=""):
        line = " ".join(self.now.split())
        if line.strip("-# "):
            self.lines.append(line)
        self.now = start

    def handle_starttag(self, tag, attrs):
        if tag in _HIDDEN:
            self.hidden += 1
        elif tag in _BLOCKS and not (tag in ("p", "div") and self.now in ("- ", "# ")):
            self.flush("- " if tag == "li" else "# " if re.fullmatch(r"h[1-6]", tag) else "")

    def handle_endtag(self, tag):
        if tag in _HIDDEN:
            self.hidden = max(0, self.hidden - 1)
        elif tag in _BLOCKS:
            self.flush()

    def handle_data(self, data):
        if not self.hidden:
            self.now += data


def html_lines(html: str) -> list[str]:
    """Visible text. List items start with '- ' and headings with '# '."""
    parser = _Lines()
    parser.feed(html)
    parser.close()
    parser.flush()
    return parser.lines


def language(text: str) -> str:
    """'pl' or 'en'. Ads in Polish are full of English terms, so only small everyday words are counted."""
    words = re.findall(r"[a-z]+", fold(text))
    polish = sum(w in {"i", "w", "z", "na", "do", "sie", "oraz", "jest", "dla", "ze", "o", "nie", "od", "lub"} for w in words)
    english = sum(w in {"the", "and", "of", "to", "in", "with", "for", "you", "our", "we", "or", "is", "on"} for w in words)
    return "en" if english > polish else "pl"
