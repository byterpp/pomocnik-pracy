import zipfile

import pytest

from pomocnik import cv, match
from pomocnik.ad import read
from pomocnik.skills import Skills

SKILLS = Skills.default()
CV_PL = """<html><style>Java</style><body><h1>Jan Testowy</h1>
<h2>Projekty</h2>
<div class="item"><span><a href="x">rozpoznawacz</a> – zdjęcia grzybów</span> | <span>Python, PyTorch</span>
<ul><li>trening na GPU (CUDA)</li></ul></div>
<div class="item"><span>sklepik – strona</span> | <span>JavaScript, SQLite</span><ul><li>testy jednostkowe</li></ul></div>
<h2>Umiejętności</h2><div>Docker, Oracle Cloud</div><div>Języki: angielski B2, polski ojczysty</div></body></html>"""
CV_EN = "SKILLS\nPython, Anthropic API and the usual tools of the trade\nEnglish (B2)"


@pytest.fixture
def cvs(tmp_path):
    (tmp_path / "pl.html").write_text(CV_PL, encoding="utf-8")
    (tmp_path / "en.txt").write_text(CV_EN, encoding="utf-8")
    return [cv.load(tmp_path / "pl.html", SKILLS), cv.load(tmp_path / "en.txt", SKILLS)]


def compare(cvs, *lines, **answers):
    text = "To jest ogłoszenie dla osób, które lubią pracę w zespole i na miejscu\n# Wymagania\n- " + "\n- ".join(lines)
    return match.compare(read("Programista", text, SKILLS), cvs, SKILLS, **answers)


def states(result):
    return {s["name"]: s["state"] for s in result["skills"]}


def test_reading_a_cv(cvs):
    one = cvs[0]
    assert one.lang == "pl" and "Java" not in one.skills
    assert one.skills["CUDA"] == "trening na GPU (CUDA)"
    assert one.languages == {"angielski": "B2", "polski": "C2"}
    assert [p.name for p in one.projects] == ["rozpoznawacz", "sklepik"]
    assert "Docker" not in one.projects[1].skills


def test_long_lines_are_quoted_where_the_skill_is(tmp_path):
    (tmp_path / "cv.txt").write_text("Python " + "słowo " * 60 + "robię też w Rust " + "słowo " * 60, encoding="utf-8")
    one = cv.load(tmp_path / "cv.txt", SKILLS)
    assert one.skills["Python"].startswith("Python słowo") and one.skills["Python"].endswith("słowo…")
    assert "robię też w Rust" in one.skills["Rust"] and one.skills["Rust"].startswith("…słowo") and len(one.skills["Rust"]) < 160


def test_every_state_is_explained(cvs):
    result = compare(cvs, "Python", "Anthropic API", "SQL", "AWS", "Kotlin", "TensorFlow lub PyTorch", "Excel", known={"Excel"})
    assert states(result) == {"Python": match.HAVE, "Anthropic API": match.OTHER, "SQL": match.IMPLIED, "AWS": match.NEAR,
                              "Kotlin": match.MISSING, "TensorFlow / PyTorch": match.HAVE, "Excel": match.KNOWN}
    because = {s["name"]: s["because"] for s in result["skills"]}
    assert because["SQL"] == "SQLite" and because["AWS"] == "Oracle Cloud"
    assert result["counts"]["must"] == [5, 7]  # something similar isn't counted as known


def test_users_word_beats_the_cv(cvs):
    assert states(compare(cvs, "Python", unknown={"Python"}))["Python"] == match.MISSING


def test_unknown_names(cvs):
    result = compare(cvs, "praca z FooBarDB")
    assert result["ask"] == ["FooBarDB"] and result["counts"]["must"] == [0, 0]
    result = compare(cvs, "praca z FooBarDB", known={"FooBarDB"})
    assert result["ask"] == [] and result["counts"]["must"] == [1, 1]


def test_languages(cvs):
    result = compare(cvs, "angielski C1", "niemiecki B1", "polski")
    assert {x["name"]: x["state"] for x in result["languages"]} == {"angielski": "low", "niemiecki": "low", "polski": "ok"}
    assert compare(cvs, "biegły angielski")["languages"][0]["state"] == "judge"


def test_projects_are_ranked_by_what_only_they_show(cvs):
    result = compare(cvs, "JavaScript", "SQL", "Python")
    assert [p["name"] for p in result["projects"]] == ["sklepik", "rozpoznawacz"]
    assert result["projects"][0]["why"][:2] == ["JavaScript", "SQL"]


def test_docx(tmp_path):
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    paragraphs = ('<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Projekty</w:t></w:r></w:p>'
                  '<w:p><w:r><w:t>robot – ramię</w:t></w:r></w:p>'
                  '<w:p><w:pPr><w:numPr/></w:pPr><w:r><w:t>sterowanie w C</w:t></w:r><w:r><w:t>++</w:t></w:r></w:p>')
    with zipfile.ZipFile(tmp_path / "cv.docx", "w") as z:
        z.writestr("word/document.xml", f"<w:document {w}><w:body>{paragraphs}</w:body></w:document>")
    one = cv.load(tmp_path / "cv.docx", SKILLS)
    assert set(one.skills) == {"C++"} and one.projects[0].name == "robot"


def test_unreadable_files_say_what_to_do(tmp_path):
    for name, data, message in [("cv.pdf", b"%PDF", "txt"), ("cv.docx", b"nie zip", "uszkodzony"), ("cv.txt", b" ", "tekstu")]:
        (tmp_path / name).write_bytes(data)
        with pytest.raises(cv.CvError, match=message):
            cv.load(tmp_path / name, SKILLS)
    with pytest.raises(cv.CvError, match="otworzyć"):
        cv.load(tmp_path / "nie_ma.txt", SKILLS)
