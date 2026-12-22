"""The dictionary of skills (slownik.txt): finds them in a text and knows what follows from what."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from .text import fold, plain

# Words that are both a technology and something ordinary need more context than their own letters.
_SPECIAL = {
    "Go": r"(?<![\w/&-])Go(?! (?:beyond|to|one|further|above|for|with|through|live|ahead|and)\b)(?![\w-])",
    "R": r"(?:(?<![\w/&.(-])|(?<=[Pp]ython/)|(?<=SQL/))R(?![\w/&.)'-])",
    "C": r"(?<![\w/&.-])C(?![\w+#&.'-])",
    "CI": r"(?<![\w/])CI(?![\w/])",
    "Make": r"(?<=n8n, )Make\b|\bMake(?=\.com|, n8n|, Zapier)",
    "CAN": r"(?:magistral\w* |protok\w* |interfejs\w* |UART, |SPI, |I2C, )CAN\b|\bCAN(?= bus)|\bCAN(?=, (?:UART|SPI|I2C))",
    "testy": r"\btesty(?= (?:oprogramowania|w Python))",
}


@dataclass(frozen=True)
class Found:
    skill: str
    start: int
    end: int


@dataclass
class Skills:
    patterns: dict[str, list[re.Pattern]] = field(default_factory=dict)  # name -> [exact case, any case]
    follows: dict[str, list[str]] = field(default_factory=dict)
    groups: list[set[str]] = field(default_factory=list)

    @classmethod
    def load(cls, text: str) -> Skills:
        new = cls()
        for number, raw in enumerate(text.splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("~"):
                new.groups.append({n.strip() for n in line[1:].split(",")})
                continue
            name, colon, rest = line.partition(": ")
            if not colon:
                raise ValueError(f"słownik, linia {number}: brakuje dwukropka")
            forms, _, follows = rest.partition(" > ")
            new.add(name, [f.strip() for f in forms.split(",")], [f.strip() for f in follows.split(",") if f.strip()])
        known = set(new.patterns)
        for name in {n for g in new.groups for n in g} | {n for f in new.follows.values() for n in f}:
            if name not in known:
                raise ValueError(f"słownik: „{name}” nie ma własnej linii")
        return new

    @classmethod
    def default(cls) -> Skills:
        return cls.load((Path(__file__).parent / "slownik.txt").read_text(encoding="utf-8"))

    def add(self, name: str, forms: list[str], follows: list[str] | None = None) -> None:
        exact = [_SPECIAL.get(f[1:], _pattern(plain(f[1:]))) for f in forms if f.startswith("!")]
        loose = [_pattern(fold(f)) for f in forms if not f.startswith("!")]
        self.patterns[name] = [re.compile("|".join(p)) if p else re.compile(r"(?!)") for p in (exact, loose)]
        self.follows[name] = follows or []

    def find(self, text: str) -> list[Found]:
        """Skills in the order of the text. In 'Azure DevOps' only the longer name counts, not Azure as well."""
        same_case, folded = plain(text), fold(text)
        hits = [Found(name, m.start(), m.end()) for name, (exact, loose) in self.patterns.items()
                for pattern, source in ((exact, same_case), (loose, folded)) for m in pattern.finditer(source)]
        hits.sort(key=lambda h: (h.start - h.end, h.start))
        kept: list[Found] = []
        for h in hits:
            if all(h.end <= k.start or h.start >= k.end or (h.start, h.end) == (k.start, k.end) for k in kept):
                kept.append(h)
        return sorted(kept, key=lambda h: h.start)

    @cached_property
    def _closure(self) -> dict[str, set[str]]:
        def walk(name, seen):
            for n in self.follows.get(name, []):
                if n not in seen:
                    seen.add(n)
                    walk(n, seen)
            return seen
        return {name: walk(name, set()) for name in self.patterns}

    def implied_by(self, name: str) -> set[str]:
        """Everything that whoever knows `name` also knows: PyTorch -> Python, deep learning, AI..."""
        return self._closure.get(name, set())

    def similar(self, name: str) -> set[str]:
        return {n for g in self.groups if name in g for n in g} - {name}


def _pattern(form: str) -> str:
    body = "".join(r"[\w-]*" if c == "*" else r"[\s-]+" if c in " -" else re.escape(c) for c in form)
    return rf"(?<![\w+#]){body}(?![\w+#])" if form[0] != "." else rf"{body}(?![\w+#])"
