"""Compares an ad with the CV. Says where it knows something from and never counts a guess as a skill."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from .ad import MUST, NICE, USED, Ad
from .cv import Cv
from .skills import Skills
from .text import fold

# From best to worst. The first four count as "you have it".
HAVE, OTHER, IMPLIED, KNOWN, NEAR, MISSING = "have", "other", "implied", "known", "near", "missing"
GOOD = {HAVE, OTHER, IMPLIED, KNOWN}
_ORDER = [HAVE, OTHER, IMPLIED, KNOWN, NEAR, MISSING]


@dataclass
class Verdict:
    name: str  # 'PyTorch' or 'PyTorch / TensorFlow'
    level: str
    state: str
    because: str
    line: str
    skill: str  # the option that decided


def compare(ad: Ad, cvs: list[Cv], skills: Skills, known: set[str] = frozenset(), unknown: set[str] = frozenset()) -> dict:
    """`known` / `unknown`: names the user said they (don't) know, whatever the CV says."""
    sent = next((c for c in cvs if c.lang == ad.lang), cvs[0] if cvs else None)
    others = [c for c in cvs if c is not sent]
    verdicts = [_judge(r, sent, others, skills, known, unknown) for r in ad.requirements]
    for name in ad.unknown:
        # A name outside the dictionary: only the literal text of the CV or the user's own word can settle it.
        if sent and re.search(rf"(?<!\w){re.escape(fold(name))}(?!\w)", fold(sent.text)):
            verdicts.append(Verdict(name, MUST, HAVE, "jest w CV", "", name))
        elif name in known:
            verdicts.append(Verdict(name, MUST, KNOWN, "Twoja odpowiedź", "", name))
        elif name in unknown:
            verdicts.append(Verdict(name, MUST, MISSING, "Twoja odpowiedź", "", name))
    answered = {v.name for v in verdicts}
    counts = {level: [sum(v.state in GOOD for v in verdicts if v.level == level), sum(v.level == level for v in verdicts)]
              for level in (MUST, NICE, USED)}
    return {
        "lang": ad.lang, "cv": sent.name if sent else "", "counts": counts, "years": ad.years, "seniority": ad.seniority,
        "has_requirements": ad.has_requirements,
        "skills": [asdict(v) for v in sorted(verdicts, key=lambda v: _ORDER.index(v.state))],
        "languages": [_language(x, cvs) for x in ad.languages],
        "projects": _projects(verdicts, sent, skills) if sent else [],
        "ask": [n for n in ad.unknown if n not in answered],
        "unread": ad.unread,
    }


def _judge(r, sent: Cv | None, others: list[Cv], skills: Skills, known, unknown) -> Verdict:
    tried = [(*_state(name, sent, others, skills, known, unknown), name) for name in r.options]
    state, because, name = min(tried, key=lambda t: _ORDER.index(t[0]))
    return Verdict(" / ".join(r.options), r.level, state, because, r.line, name)


def _state(name: str, sent: Cv | None, others: list[Cv], skills: Skills, known, unknown) -> tuple[str, str]:
    if name in unknown:
        return MISSING, "Twoja odpowiedź"
    if sent:
        if name in sent.skills:
            return HAVE, sent.skills[name]
        for other in others:
            if name in other.skills:
                return OTHER, other.skills[name]
        sources = [s for s in sent.skills if name in skills.implied_by(s)]
        if source := next((s for s in sources if name in skills.follows[s]), sources[0] if sources else None):
            return IMPLIED, source
    if name in known:
        return KNOWN, "Twoja odpowiedź"
    mine = set(sent.skills if sent else ()) | {s for c in others for s in c.skills} | set(known)
    if close := sorted(skills.similar(name) & mine):
        return NEAR, ", ".join(close)
    return MISSING, ""


def _language(wanted, cvs: list[Cv]) -> dict:
    mine = max((c.languages.get(wanted.name, "") for c in cvs), default="")
    if mine and mine >= (wanted.level or "B1"):
        state = "ok"
    else:  # 'fluent' means C1 to one company and B2 to another, so only a level given as C1 can be failed
        state = "judge" if mine and not wanted.exact and mine >= "B1" else "low"
    return {"name": wanted.name, "level": wanted.level, "exact": wanted.exact, "must": wanted.must, "mine": mine, "state": state}


def _projects(verdicts: list[Verdict], cv: Cv, skills: Skills) -> list[dict]:
    """The projects worth showing. What only one project proves counts more than Python, which is in all of them."""
    proves = {p.name: p.skills | {i for s in p.skills for i in skills.implied_by(s)} for p in cv.projects}
    out = []
    for p in cv.projects:
        score, why = 0.0, []
        for v in verdicts:
            name = next((o for o in v.name.split(" / ") if o in proves[p.name]), None)
            if name:
                worth = {MUST: 3, NICE: 1.5, USED: 1}[v.level] / sum(name in s for s in proves.values())
                score += worth
                why.append((-worth, name))
        if why:
            names = list(dict.fromkeys(name for _, name in sorted(why, key=lambda w: w[0])))
            out.append({"name": p.name, "why": names[:6], "score": round(score, 2)})
    out.sort(key=lambda x: -x["score"])
    return [x for x in out if x["score"] >= 0.35 * out[0]["score"]][:3]
