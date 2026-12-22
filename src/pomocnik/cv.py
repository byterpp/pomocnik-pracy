"""Reads a CV: skills with the place where they are mentioned, projects, languages."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .ad import _LANGUAGES, _level
from .skills import Skills
from .text import fold, html_lines, language

SUFFIXES = {".html", ".htm", ".docx", ".txt", ".md"}
_PROJECTS = re.compile(r"projekt|project|portfolio")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class CvError(Exception):
    pass


@dataclass
class Project:
    name: str
    skills: set[str] = field(default_factory=set)


@dataclass
class Cv:
    name: str
    lang: str
    text: str
    skills: dict[str, str] = field(default_factory=dict)  # skill -> the words that say so
    projects: list[Project] = field(default_factory=list)
    languages: dict[str, str] = field(default_factory=dict)


def load(path: Path, skills: Skills) -> Cv:
    if path.suffix.lower() not in SUFFIXES:
        raise CvError("umiem czytać CV w plikach HTML, DOCX, TXT i MD. Z PDF-a skopiuj tekst do pliku .txt")
    try:
        data = path.read_bytes()
    except OSError as e:
        raise CvError(f"nie mogę otworzyć pliku {path}") from e
    if path.suffix.lower() == ".docx":
        lines = _docx_lines(path)
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1250", "replace")
        lines = html_lines(text) if path.suffix.lower().startswith(".htm") else \
            [x.strip() for x in text.splitlines() if x.strip()]
    if not lines:
        raise CvError("w tym pliku nie ma tekstu")
    return parse(path.name, lines, skills)


def _docx_lines(path: Path) -> list[str]:
    try:
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(z.read("word/document.xml"))
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError) as e:
        raise CvError("ten plik DOCX jest uszkodzony") from e
    out = []
    for p in root.iter(f"{_W}p"):
        line = "".join((t.text or "") if t.tag == f"{_W}t" else " " for t in p.iter()
                       if t.tag in (f"{_W}t", f"{_W}tab", f"{_W}br"))
        style = p.find(f"{_W}pPr/{_W}pStyle")
        heading = style is not None and re.match(r"heading|nag", style.get(f"{_W}val", ""), re.I)
        bullet = p.find(f"{_W}pPr/{_W}numPr") is not None
        if line.strip():
            out.append(("# " if heading else "- " if bullet else "") + " ".join(line.split()))
    return out


def parse(name: str, lines: list[str], skills: Skills) -> Cv:
    text = "\n".join(lines)
    cv = Cv(name, language(text), text)
    in_projects, project = False, None
    for i, line in enumerate(lines):
        bullet = bool(re.match(r"[-•*–]\s", line))
        shown = re.sub(r"^(?:[-•*–#]+\s*)+", "", line)
        next_is_bullet = i + 1 < len(lines) and bool(re.match(r"[-•*–]\s", lines[i + 1]))
        if line.startswith("#") or (not bullet and len(shown.split()) <= 5 and shown.isupper()):
            in_projects, project = bool(_PROJECTS.search(fold(shown))), None
            if in_projects and next_is_bullet:  # bullets right under the heading
                project = Project(shown.capitalize() if shown.isupper() else shown)
                cv.projects.append(project)
        elif in_projects and not bullet and next_is_bullet:
            project = Project(re.split(r"\s+[–—|-]\s+|\s+\|", shown)[0].strip())
            cv.projects.append(project)
        for f in skills.find(shown):
            cv.skills.setdefault(f.skill, _around(shown, f.start, f.end))
            if project:
                project.skills.add(f.skill)
        _languages(cv, fold(shown))
    cv.projects = [p for p in cv.projects if p.skills]
    return cv


def _around(line: str, start: int, end: int, margin: int = 65) -> str:
    """The place in a long line where the skill is mentioned, cut between words."""
    a = 0 if start <= margin + 15 else line.find(" ", start - margin, start) + 1 or start
    b = len(line) if len(line) - end <= margin + 15 else line.rfind(" ", end, end + margin)
    b = end if b < 0 else b
    return "…" * (a > 0) + line[a:b].strip() + "…" * (b < len(line))


def _languages(cv: Cv, folded: str) -> None:
    for name, pattern in _LANGUAGES.items():
        if m := re.search(rf"\b(?:{pattern})\W{{1,4}}(?:-|:)?\s*([^|,;.]{{1,30}})", folded):
            if level := _level(m[1]):
                cv.languages[name] = max(level, cv.languages.get(name, ""))
