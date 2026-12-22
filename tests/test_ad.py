import pytest

from pomocnik.ad import MUST, NICE, USED, read
from pomocnik.skills import Skills

SKILLS = Skills.default()

POLISH = """
Szukamy osoby do zespołu, który buduje narzędzia dla sklepów. Pracujemy w Pythonie i korzystamy z Dockera.
# Zakres obowiązków
- rozwijanie usług w Pythonie i przygotowywanie wdrożeń w Kubernetes
# Wymagania:
- min. 2 lata doświadczenia w programowaniu
- dobra znajomość Pythona oraz SQL
- znajomość jednej z bibliotek: PyTorch, TensorFlow lub JAX
- angielski na poziomie B2
- samodzielność i dokładność w codziennej pracy
- znajomość Dockera będzie atutem
# Mile widziane
- doświadczenie z AWS lub Azure
- FooBarDB
# Oferujemy
- szkolenia z Javy i kursy języka niemieckiego
"""


def levels(ad):
    return {" / ".join(r.options): r.level for r in ad.requirements}


def test_polish_ad():
    ad = read("Młodszy programista Python", POLISH, SKILLS)
    got = levels(ad)
    assert got["Python"] == got["SQL"] == got["programowanie"] == MUST
    assert got["PyTorch / TensorFlow / JAX"] == MUST
    assert got["Docker"] == got["AWS / Azure"] == NICE
    assert got["Kubernetes"] == USED
    assert "Java" not in got  # it is something they offer
    assert [(x.name, x.level, x.must, x.exact) for x in ad.languages] == [("angielski", "B2", True, True)]
    assert (ad.lang, ad.years, ad.seniority) == ("pl", 2, "junior")
    assert ad.unknown == ["FooBarDB"]
    assert ad.unread == ["samodzielność i dokładność w codziennej pracy"]


def test_english_ad_with_plain_headings():
    ad = read("Senior Engineer", """We build tools for hospitals and we are looking for you.
What you'll do
Maintain services written in Go
🔧 What we're looking for
• 5+ years of experience with Java or Kotlin
• Git and CI/CD
• Fluent English, Polish at C1 level
Nice to have:
• Terraform
What we offer
• Private healthcare and Python courses""", SKILLS)
    got = levels(ad)
    assert got == {"Java / Kotlin": MUST, "Git": MUST, "CI/CD": MUST, "Terraform": NICE, "Go": USED}
    assert (ad.lang, ad.years, ad.seniority) == ("en", 5, "senior")
    assert {x.name: (x.level, x.exact) for x in ad.languages} == {"angielski": ("C1", False), "polski": ("C1", True)}


def test_ad_without_sections_counts_everything():
    ad = read("Praktykant", "Szukamy kogoś, kto zna Pythona i lubi pracę z ludźmi. Biuro jest w centrum miasta.", SKILLS)
    assert not ad.has_requirements and levels(ad) == {"Python": MUST} and ad.seniority == "staż"


@pytest.mark.parametrize("line, wanted", [
    ("Python and SQL", ["Python", "SQL"]),
    ("Python or Java", ["Python / Java"]),
    ("React/Angular", ["React / Angular"]),
    ("Docker/Kubernetes, Git", ["Docker / Kubernetes", "Git"]),  # similar things joined by a slash: one is enough
    ("experience with libraries such as PyTorch, scikit-learn, pandas", ["PyTorch / scikit-learn / pandas"]),
    ("Python, SQL i Git", ["Python", "SQL", "Git"]),
])
def test_and_or(line, wanted):
    got = levels(read("", f"# Wymagania\n- {line}", SKILLS))
    assert sorted(got) == sorted(wanted)


@pytest.mark.parametrize("line, years", [
    ("min. 3 lata doświadczenia", 3), ("doświadczenie na podobnym stanowisku (min. 1 rok)", 1), ("2-4 years of experience", 2),
    ("od 20 lat jesteśmy na rynku", 0), ("osoby z doświadczeniem oraz studenci ostatniego roku", 0), ("a two-year programme", 0),
    ("at least two years of commercial experience", 2), ("nasza firma ma 25 lat doświadczenia", 0),
])
def test_years(line, years):
    assert read("", f"# Wymagania\n- {line}", SKILLS).years == years


@pytest.mark.parametrize("text, wanted", [
    ("Znajomość C/C++ i C#", ["C", "C++", "C#"]), ("Go beyond your limits", []), ("Specjalista (K/M/R)", []), ("dział R&D", []),
    ("You CAN do it", []), ("Azure DevOps", ["Azure DevOps"]), ("Pythonem, Pythona", ["Python", "Python"]),
    ("JavaScript", ["JavaScript"]), ("Python, R", ["Python", "R"]), ("uczenia maszynowego", ["uczenie maszynowe"]),
])
def test_dictionary(text, wanted):
    assert [f.skill for f in SKILLS.find(text)] == wanted


def test_dictionary_mistakes_are_named():
    with pytest.raises(ValueError, match="linia 2"):
        Skills.load("A: a\nbez dwukropka")
    with pytest.raises(ValueError, match="Nieznane"):
        Skills.load("A: a > Nieznane")
