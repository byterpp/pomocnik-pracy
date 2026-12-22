"""Reads a job ad: which part says what, required and welcome skills, languages, years of experience."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .skills import Skills
from .text import fold, language

MUST, NICE, USED = "must", "nice", "used"  # required, welcome, mentioned elsewhere (duties, title)

# Checked in this order: 'what we offer' before 'what you', 'nice to have' before 'to have'.
_HEADINGS = [
    ("stop", r"podobne (?:oferty|ogloszenia)|similar (?:jobs|offers)|inne oferty|zobacz (?:tez|takze|inne|podobne)|"
             r"polecane oferty|recommended jobs|other jobs|more jobs|ostatnio ogladane"),
    ("offer", r"oferujemy|benefit|we offer|perks|co zyskasz|zyskujesz|dlaczego (?:my|warto)|why (?:join|us|work)|"
              r"you'll love|you will get|you'll get|what's in it|mamy dla ciebie|od nas dostaniesz|zapewniamy|"
              r"co dosta(?:jesz|niesz)"),
    (NICE, r"mile widzian|nice[ -]to[ -]have|atut|dodatkow\w* (?:umiejetnosci|kwalifikacj|wymagania)|"
           r"preferred (?:skills|qualifications|experience)|bonus|good to have|opcjonaln|optional|desirable|"
           r"a plus|plusem|advantage"),
    ("other", r"rekrutac|recruitment|hiring process|rodo|klauzul|administrator\w* danych|privacy|equal opportunit|"
              r"get to know us|jak aplikowac|how to apply"),
    (USED, r"obowiazk|zadani[ae]|zadan\b|co bedziesz robic|nad czym|zakres (?:prac|zadan)|twoja (?:misja|rola)|"
           r"responsibilit|you will do|you'll do|will you do|your (?:role|tasks|mission|impact)|about the (?:role|job|position)|"
           r"the role|role overview|day[ -]to[ -]day|opis stanowiska|o projekcie|about the project|tech stack|nasz stack|"
           r"stack technologiczny|z czym pracujemy|methodology|na czym polega|^technolog(?:ie|ies)\b"),
    (MUST, r"wymagan|wymagamy|oczekuj|oczekiwani|kogo szukamy|idealn\w* kandydat|kandydat\w* (?:posiada|powinien)|"
           r"twoj profil|aplikuj,? jesli|to (?:rola|oferta) dla ciebie|requirement|looking for|who you are|your profile|"
           r"(?:you|you'll) (?:bring|need|have)|must[ -]have|qualification|about you|we expect|musisz|niezbedn|kwalifikacj|"
           r"(?:key|your|required|technical) skills|^skills|umiejetnosci|what you know|czego potrzebujesz|"
           r"ideal candidate|co powinienes|pasujesz do nas|brzmi jak ty|^you are$|what will make you|what makes you"),
    ("other", r"^o (?:nas|firmie)|kim jestesmy|^about\b|who we are|poznaj nas"),
]
_HEADINGS = [(kind, re.compile(p)) for kind, p in _HEADINGS]
_WELCOME = re.compile(r"mile widzian|(?:bedzie|beda|jest|sa|stanowi\w*) (?:dodatkow\w* |duzym |mile )?(?:atut|plus)|atutem|"
                      r"nice to have|(?:is|be|are|as) (?:an? )?(?:\w+ )?(?:plus|advantage|asset|bonus)|not required|"
                      r"nie jest (?:wymagan|konieczn)|nie wymagamy")
_EXAMPLES = re.compile(r"(?:such as|like|e\.g\.?|np\.?|takich jak|takie jak|takimi jak|typu|for example|for instance|"
                       r"at least one[\w ]*|co najmniej jed\w+[\w ]*|jedn\w+ z[\w ]*|one of[\w ]*|any of[\w ]*|preferred|"
                       r"preferowan\w*|dowoln\w+[\w ]*)[\s:,(]*(?:\w+\s){0,2}$")
_SIMILAR = re.compile(r"^\W*(?:or|lub|albo|i|and|czy)\s+(?:\w+\s)?(?:similar|podobn|innych|inne|other|equivalent|pokrewn)")
_OR = re.compile(r"\b(?:or|lub|albo|czy|ewentualnie|badz)\b")
_AND = re.compile(r"(?<!/)\b(?:and|i|oraz)\b(?!/)|&")
_GLUE = re.compile(r"[\s,/()&]*(?:(?:and|i|oraz|or|lub|albo|czy|ewentualnie|and/or|i/lub)\b[\s,/()]*)?(?:(?:the|in|w|z)\s)?")

_LEVELS = [("C2", r"native|ojczyst"), ("C1", r"fluent|biegl|plynn|proficien|advanced|zaawansowan|bardzo dobr|very good"),
           ("B1", r"komunikatywn|communicative|intermediate|sredniozaawansowan"), ("A2", r"basic|podstaw"),
           ("B2", r"swobodn|dobr[aey]\b|dobrej|good|strong|umozliwiajac")]
_LANGUAGES = {"angielski": r"angielsk\w*|english", "niemiecki": r"niemieck\w*|german\b",
              "polski": r"polsk(?:i|iego|im)\b|polish",
              "hiszpański": r"hiszpansk\w*|spanish", "francuski": r"francusk\w*|french", "włoski": r"wlosk\w*|italian",
              "czeski": r"czesk(?:i|iego|im)\b|czech", "ukraiński": r"ukrainsk\w*|ukrainian", "norweski": r"norwesk\w*|norwegian",
              "niderlandzki": r"niderlandzk\w*|holendersk\w*|dutch", "szwedzki": r"szwedzk\w*|swedish"}
_ANY_LANGUAGE = re.compile("|".join(f"(?P<{fold(n)}>\\b(?:{p}))" for n, p in _LANGUAGES.items()))
_NAMES = {fold(n): n for n in _LANGUAGES}

_UNIT = r"(?:letni\w*|lat\w*|rok\w*|years?|yrs?)"
_COUNT = rf"(?:(?P<n>\d{{1,2}})(?:[.,]5)?\s*(?:\+|-\s?\d+)?\s*-?\s?{_UNIT}|(?P<two>dwuletni\w*|dwa lata|dwoch lat|two years)|" \
         r"(?P<one>roczn\w+|(?<!ostatniego )(?<!ostatnim )roku?|(?:a|one) year))"
# The number has to belong to the word: 'a two-year programme' and 'od 20 lat na rynku' say nothing about the candidate.
_YEARS = [re.compile(rf"\b{_COUNT}\b\W+(?:[\w/-]+\W+){{0,5}}?(?:doswiadczeni|experience|staz)"),
          re.compile(rf"\b(?:doswiadczeni\w*|experience|staz\w*)\b(?:[^.;]|min\.|ok\.){{0,45}}?\b{_COUNT}\b")]
_BULLET = re.compile(r"^\s*(?:[-•·*▪●◦‣➢✓✔»]|\d+[.)])\s+")

_NAME = re.compile(r"(?<![\w.@/-])[A-Z][\w+#]*(?:\.\w+)*(?:[ -][A-Z][\w+#]*(?:\.\w+)*)*(?![\w@])")  # also 'Visual Studio'
_ODD_CASE = re.compile(r"[a-z][A-Z]|[A-Z]{2}|\d")
_NOT_NAMES = set(("ai it cv pl en b2b uop hr rodo gdpr us usa eu uk polska poland europe europa polish english german nie "
                  "wymagania requirements os pc tv ok id qa api apis sla kpi roi b2c crud ui pr www http https faq ceo cto "
                  "mile widziane nice have computer science bachelor master degree mathematics matematyka physics fizyka "
                  "economics econometrics engineering automation robotics warsaw warszawa krakow wroclaw gdansk poznan lodz "
                  "katowice opole data science january february march april may june july august september october november "
                  "december monday friday microsoft google ciebie tobie twoje ty ciebie twoj internet excellent "
                  "strong good").split())


@dataclass
class Requirement:
    options: list[str]  # one is enough
    level: str
    line: str


@dataclass
class Language:
    name: str
    level: str  # '' when the ad doesn't say
    must: bool
    exact: bool = False  # the ad gives the level itself (B2), not a word such as 'fluent'


@dataclass
class Ad:
    title: str
    text: str
    lang: str = "pl"
    requirements: list[Requirement] = field(default_factory=list)
    languages: list[Language] = field(default_factory=list)
    years: int = 0
    seniority: str = ""
    unknown: list[str] = field(default_factory=list)  # look like names of technologies, but aren't in the dictionary
    unread: list[str] = field(default_factory=list)  # requirements without any known skill: the user has to judge
    has_requirements: bool = True  # False: the ad has no such part, so everything in it was taken for one


def sections(text: str) -> list[tuple[str, str, bool]]:
    """[(kind of section, line, is it a heading)]"""
    out, now = [], ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        kind = _heading(line)
        if kind == "stop":
            break
        now = kind or now
        out.append((now, _BULLET.sub("", line).lstrip("# "), bool(kind)))
    return out


def _heading(line: str) -> str:
    bullet = _BULLET.match(line)
    head, colon, rest = line.partition(":")
    folded = re.sub(r"^\W+", "", fold(head if colon else line))
    if (bullet and not (colon and not rest.strip())) or len(folded.split()) > 8 or folded.endswith("."):
        return ""
    return next((kind for kind, pattern in _HEADINGS if pattern.search(folded)), "")


def read(title: str, text: str, skills: Skills, company: str = "") -> Ad:
    ad = Ad(title, text, language(text))
    parts = sections(text)
    ad.has_requirements = any(kind in (MUST, NICE) for kind, _, _ in parts)
    best: dict[frozenset, Requirement] = {}

    def add(options, level, line):
        key = frozenset(options)
        old = best.get(key)
        if old is None or _rank(level) < _rank(old.level):
            best[key] = Requirement(options, level, line)

    for kind, line, heading in parts:
        if kind in ("offer", "other"):
            continue
        level = kind if kind in (MUST, NICE) else USED if ad.has_requirements else MUST
        folded = fold(line)
        if level == MUST and _WELCOME.search(folded):
            level = NICE
        found = skills.find(line)
        for options in _alternatives(line, folded, found, skills):
            add(options, level, line)
        if level == USED:
            continue
        spoken = list(_languages(folded, level == MUST))
        for lang in spoken:
            _merge_language(ad.languages, lang)
        ad.years = max(ad.years, _years(folded) if level == MUST else 0)
        names = [] if heading else _unknown_names(line, found, fold(f"{title} {company}"))
        ad.unknown += [n for n in names if n not in ad.unknown]
        if ad.has_requirements and not (heading or found or spoken or names or _years(folded)) and len(line) > 15:
            ad.unread.append(line)

    for f in skills.find(title):
        add([f.skill], USED, title)
    single = {r.options[0]: r.level for r in best.values() if len(r.options) == 1}
    ad.requirements = [r for r in best.values() if not (r.level == USED and _covered(r, best.values()))
                       # 'Python' is required and so is 'one of Python, Go, Java': the second one adds nothing
                       and not (len(r.options) > 1 and any(_rank(single.get(o, USED)) <= _rank(r.level) and o in single
                                                           for o in r.options))]
    ad.requirements.sort(key=lambda r: _rank(r.level))
    ad.seniority = _seniority(title, text)
    return ad


def _rank(level: str) -> int:
    return (MUST, NICE, USED).index(level)


def _covered(r: Requirement, others) -> bool:
    return any(o is not r and o.level != USED and set(r.options) & set(o.options) for o in others)


def _alternatives(line: str, folded: str, found, skills: Skills) -> list[list[str]]:
    """'PyTorch, pandas or NumPy' is one requirement with three options; 'Python and SQL' are two requirements."""
    runs: list[list] = []
    for f in found:
        if runs and _GLUE.fullmatch(folded[runs[-1][-1].end:f.start]):
            runs[-1].append(f)
        else:
            runs.append([f])
    out = []
    for run in runs:
        gaps = [folded[a.end:b.start] for a, b in zip(run, run[1:], strict=False)]
        examples = len(run) > 1 and (_EXAMPLES.search(folded[max(0, run[0].start - 60):run[0].start])
                                     or _SIMILAR.match(folded[run[-1].end:]))
        parts, part = [], [run[0]]
        has_or = any(_OR.search(g) for g in gaps)
        for gap, f in zip(gaps, run[1:], strict=True):
            split = not examples and _AND.search(gap) and not _OR.search(gap)
            if split:
                parts.append(part)
                part = []
            part.append(f)
        parts.append(part)
        for p in parts:
            names = list(dict.fromkeys(f.skill for f in p))
            inner = [folded[a.end:b.start] for a, b in zip(p, p[1:], strict=False)]
            if len(names) > 1 and (examples or (has_or and any(_OR.search(g) for g in inner))):
                out.append(names)
                continue
            groups = [[p[0].skill]]
            for gap, f in zip(inner, p[1:], strict=True):  # 'Docker/Kubernetes': similar things, one is enough
                if gap.strip() == "/" and f.skill in skills.similar(groups[-1][0]):
                    groups[-1].append(f.skill)
                else:
                    groups.append([f.skill])
            out += [list(dict.fromkeys(g)) for g in groups]
    return out


def _languages(folded: str, must: bool):
    marks = list(_ANY_LANGUAGE.finditer(folded))
    for i, m in enumerate(marks):
        after = folded[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(folded)]
        before = folded[marks[i - 1].end() if i else 0:m.start()]
        # 'Polish C1 and English B2': the level usually follows. 'Fluent English': unless there is none after.
        level = _level(re.split(r"[,;]| and | oraz | i ", after)[0]) or _level(after[:60] if i + 1 == len(marks) else "") \
            or _level(before)
        exact = bool(re.search(r"\b[abc][12]\b", before + after))
        yield Language(_NAMES[m.lastgroup], level, must, exact and bool(level))


def _level(text: str) -> str:
    if m := re.search(r"\b([abc][12])\b", text):  # in 'B2/C1' the lower one is enough
        return m[1].upper()
    return next((level for level, words in _LEVELS if re.search(rf"\b(?:{words})", text)), "")


def _merge_language(known: list[Language], new: Language) -> None:
    for old in known:
        if old.name == new.name:
            old.must = old.must or new.must
            if (new.exact, new.level) > (old.exact, old.level):
                old.level, old.exact = new.level, new.exact
            return
    known.append(new)


def _years(folded: str) -> int:
    for m in filter(None, (p.search(folded) for p in _YEARS)):
        years = int(m["n"]) if m["n"] else 2 if m["two"] else 1
        return years if years <= 12 else 0  # '20 lat doświadczenia' is the company boasting
    return 0


def _seniority(title: str, text: str) -> str:
    level = re.search(r"^poziom: (.+)$", fold(text), re.M)
    for source in (fold(title), level[1] if level else ""):
        for name, pattern in (("staż", r"\b(?:intern\w*|staz\w*|praktyk\w*|trainee)\b"),
                              ("junior", r"\b(?:junior|mlodsz\w+|entry|graduate)\b"),
                              ("senior", r"\b(?:senior|lead|principal|staff|starsz\w+|expert|ekspert|head|architect)\b"),
                              ("mid", r"\b(?:mid|regular|ii|specjalista|specialist)\b")):
            if re.search(pattern, source):
                return name
    return ""


def _unknown_names(line: str, found, context: str) -> list[str]:
    """Words that look like a name of a technology. Ordinary capitalised words are taken only after a small letter."""
    out = []
    whole = re.sub(r"[.;,]$", "", line)
    for m in _NAME.finditer(line):
        name, folded = m[0].rstrip(".-"), fold(m[0].rstrip(".-"))
        alone = name == whole and len(name.split()) <= 3  # an item of a list of technologies
        inside = m.start() > 0 and re.search(r"[a-z,(/] *$", fold(line[:m.start()]))
        if (any(f.start < m.end() and m.start() < f.end for f in found) or len(name) < 2 or folded in context
                or all(w in _NOT_NAMES for w in re.split(r"[ -]", folded)) or re.fullmatch(r"[ABC][12]", name)
                or _ANY_LANGUAGE.search(folded) or not (alone or inside or _ODD_CASE.search(name))):
            continue
        out.append(name)
    return list(dict.fromkeys(out))
