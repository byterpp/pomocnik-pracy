"""Gets a job ad from its link. Job boards describe ads in a standard way for search engines (schema.org JobPosting)."""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .ad import MUST, sections
from .text import html_lines

LIMIT = 6_000_000
PASTE = "Otwórz ogłoszenie w przeglądarce, zaznacz całą treść (Ctrl+A), skopiuj (Ctrl+C) i wklej ją tutaj zamiast linku."


# 'Good knowledge of SQL, Familiarity with XML': a comma before a capital letter that starts a phrase, not a list of names
_GLUED = re.compile(r"(?<=[\w).]), (?=[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+[ -](?!czy |lub |or |and |i |oraz )[a-ząćęłńóśźż(])")


class FetchError(Exception):
    pass


def clean_url(url: str) -> str:
    """Without tracking parameters, so that the same ad is recognised when it comes back from a newsletter."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise FetchError("to nie wygląda na link do ogłoszenia")
    kept = [(k, v) for k, v in parse_qsl(parts.query)
            if not re.match(r"utm_|fbclid|gclid|ref$|refid|trk|tracking|s$|searchid", k, re.I)]
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/"), urlencode(kept), ""))


def fetch(url: str, opener=urllib.request.urlopen) -> dict:
    url = clean_url(url)
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; pomocnik-pracy/0.1)", "Accept": "text/html", "Accept-Language": "pl,en;q=0.7"})
    try:
        with opener(request, timeout=20) as r:
            raw = r.read(LIMIT)
            charset = r.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as e:
        gone = e.code in (404, 410)
        raise FetchError("tego ogłoszenia już nie ma" if gone else f"portal nie wpuścił programu (kod {e.code}). {PASTE}") from e
    except (OSError, ValueError) as e:
        raise FetchError(f"nie udało się otworzyć strony. {PASTE}") from e
    try:
        page = raw.decode(charset, "replace")
    except LookupError:
        page = raw.decode("utf-8", "replace")
    posting = find_posting(page)
    if posting is None:
        raise FetchError(f"nie znalazłem na tej stronie danych ogłoszenia. {PASTE}")
    return {**from_posting(posting), "url": url}


def find_posting(page: str) -> dict | None:
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page, re.S | re.I):
        try:
            todo = [json.loads(block, strict=False)]
        except ValueError:
            continue
        while todo:
            x = todo.pop(0)
            if isinstance(x, list):
                todo += x
            elif isinstance(x, dict):
                kind = x.get("@type")
                if kind == "JobPosting" or isinstance(kind, list) and "JobPosting" in kind:
                    return x
                todo += [v for v in x.values() if isinstance(v, (dict, list))]
    return None


def from_posting(p: dict) -> dict:
    company = p.get("hiringOrganization")
    company = company.get("name") if isinstance(company, dict) else company
    description = _lines(p.get("description"))
    written = _lines(p.get("experienceRequirements")) + _lines(p.get("qualifications"))
    parts = [
        ("", description),
        ("Obowiązki", _lines(p.get("responsibilities"))),
        ("Wymagania", written),
        # Tags repeat what the text says, but without 'nice to have'. They are requirements only when the text has none.
        ("Technologie" if written or any(kind == MUST for kind, _, _ in sections("\n".join(description))) else "Wymagania",
         _tags(p.get("skills"))),
        ("Oferujemy", _lines(p.get("jobBenefits") or p.get("benefits"))),
    ]
    text = []
    for heading, lines in parts:
        if lines:
            text += [f"# {heading}"] * bool(heading) + lines
    level = p.get("experienceRequirements")
    if isinstance(level, dict) and level.get("description"):
        text.insert(0, f"Poziom: {level['description']}")
    return {"title": _one_line(p.get("title")), "company": _one_line(company), "location": _place(p), "salary": _salary(p),
            "expires": _day(p.get("validThrough")), "text": "\n".join(text)}


def _one_line(value) -> str:
    return " ".join(html.unescape(str(value or "")).split())


def _lines(value) -> list[str]:
    """Some portals give HTML, some glue list items together with commas: 'Good knowledge of SQL, Familiarity with XML'."""
    if isinstance(value, list):
        return [line for v in value for line in _lines(v)]
    if not isinstance(value, str) or value.strip() in ("", "None", "null"):
        return []
    if "&lt;" in value and "<" not in value:
        value = html.unescape(value)
    if re.search(r"<\w+[^>]*>", value):
        return html_lines(value)
    value = re.sub(r"\s*,(?:\s*,)+\s*|\s*,\s*(?=[•●▪])|(?<=:),\s+", "\n", html.unescape(value))
    value = _GLUED.sub("\n- ", value)
    return [line.strip() for line in value.splitlines() if line.strip()]


def _tags(skills) -> list[str]:
    if isinstance(skills, str):
        skills = skills.split(",")
    names, nice = [], []
    for s in skills if isinstance(skills, list) else []:
        name, kind = (s.get("value") or s.get("name"), s.get("type")) if isinstance(s, dict) else (s, "")
        (nice if kind in ("nice", "optional", "nice-to-have") else names).append(_one_line(name))
    # Nofluffjobs cuts '(K/M)' and '(R&P)' from titles into one-letter "skills". Without this rule everybody would need R.
    junk = {n for n in names if len(n) == 1} - {"C"}
    if junk - {"R"}:
        names = [n for n in names if n not in junk]
    return [f"- {n}" for n in names if n] + (["# Mile widziane", *(f"- {n}" for n in nice)] if nice else [])


def _place(p: dict) -> str:
    places = p.get("jobLocation") or []
    cities = []
    for place in places if isinstance(places, list) else [places]:
        address = place.get("address") if isinstance(place, dict) else None
        city = address.get("addressLocality") if isinstance(address, dict) else address if isinstance(address, str) else ""
        if city and _one_line(city) not in cities:
            cities.append(_one_line(city))
    remote = ["zdalnie"] if p.get("jobLocationType") == "TELECOMMUTE" else []
    return ", ".join(remote + cities[:3]) + (f" i {len(cities) - 3} innych" if len(cities) > 3 else "")


def _salary(p: dict) -> str:
    base = p.get("baseSalary")
    base = base[0] if isinstance(base, list) and base else base
    value = base.get("value") if isinstance(base, dict) else None
    if not isinstance(value, dict):
        return ""
    try:
        numbers = [f"{float(value[k]):,.0f}".replace(",", " ") for k in ("minValue", "maxValue", "value") if value.get(k)]
    except (TypeError, ValueError):
        return ""
    if not numbers:
        return ""
    unit = {"MONTH": "/ mies.", "HOUR": "/ godz.", "YEAR": "/ rok", "DAY": "/ dzień"}.get(str(value.get("unitText")).upper(), "")
    return " ".join(filter(None, ["–".join(dict.fromkeys(numbers)), str(base.get("currency") or "PLN"), unit]))


def _day(value) -> str:
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return ""
    return (when.astimezone() if when.tzinfo else when).date().isoformat()  # 22:59 UTC is still the same day in Poland
