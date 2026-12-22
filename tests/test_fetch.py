import io
import json
import urllib.error
from email.message import Message

import pytest

from pomocnik.fetch import FetchError, clean_url, fetch, from_posting


class Reply(io.BytesIO):
    def __init__(self, text):
        super().__init__(text.encode())
        self.headers = Message()
        self.headers["Content-Type"] = "text/html; charset=utf-8"


def page(posting):
    return f'<html><script type="application/ld+json">{json.dumps({"@graph": [{"@type": "Thing"}, posting]})}</script></html>'


POSTING = {
    "@type": "JobPosting", "title": "Tester &amp; analityk", "hiringOrganization": {"name": "Firma Testowa"},
    "description": "<p>Opis pracy</p><h2>Wymagania</h2><ul><li>Python</li></ul>", "validThrough": "2030-01-10T22:59:59Z",
    "jobLocation": [{"address": {"addressLocality": "Opole"}}, {"address": {"addressLocality": "Opole"}}],
    "jobLocationType": "TELECOMMUTE",
    "baseSalary": {"currency": "PLN", "value": {"minValue": 7000, "maxValue": 9500, "unitText": "MONTH"}},
}


def test_ad_from_a_link():
    asked = []
    job = fetch("https://Praca.example/oferta/1/?utm_source=x&id=7#a", lambda r, timeout: asked.append(r) or Reply(page(POSTING)))
    assert job["url"] == asked[0].full_url == "https://praca.example/oferta/1?id=7"
    assert (job["title"], job["company"], job["location"]) == ("Tester & analityk", "Firma Testowa", "zdalnie, Opole")
    assert job["salary"] == "7 000–9 500 PLN / mies." and job["expires"] == "2030-01-10"
    assert job["text"].splitlines() == ["Opis pracy", "# Wymagania", "- Python"]


def test_glued_lists_and_empty_description():
    job = from_posting({"title": "x", "description": "None", "responsibilities": "pisanie testów, , • praca z klientem,,",
                        "experienceRequirements": "Good knowledge of SQL, Familiarity with XML", "jobBenefits": "kawa"})
    assert job["text"].splitlines() == ["# Obowiązki", "pisanie testów", "• praca z klientem", "# Wymagania",
                                        "Good knowledge of SQL", "- Familiarity with XML", "# Oferujemy", "kawa"]


def test_tags_are_requirements_only_when_the_text_has_none():
    tags = [{"value": n, "type": "main"} for n in ("Python", "K", "M", "R")]
    assert from_posting({"title": "x", "description": "<p>Opis</p>", "skills": tags})["text"].endswith("# Wymagania\n- Python")
    with_list = from_posting({"title": "x", "description": "<h2>Wymagania</h2><p>SQL</p>", "skills": "Python, SQL"})
    assert "# Technologie\n- Python" in with_list["text"]


def test_problems_are_explained():
    def refuse(code):
        def opener(r, timeout):
            raise urllib.error.HTTPError(r.full_url, code, "", None, None)
        return opener

    def offline(r, timeout):
        raise urllib.error.URLError("no network")

    for opener, message in [(refuse(404), "już nie ma"), (refuse(403), "Ctrl"), (offline, "Ctrl"),
                            (lambda r, timeout: Reply("<html></html>"), "nie znalazłem")]:
        with pytest.raises(FetchError, match=message):
            fetch("https://praca.example/1", opener)


@pytest.mark.parametrize("url", ["file:///C:/x", "javascript:alert(1)", "ftp://x/y", "https://"])
def test_only_web_links(url):
    with pytest.raises(FetchError):
        clean_url(url)
