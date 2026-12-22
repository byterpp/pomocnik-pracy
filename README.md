# pomocnik-pracy

[Polski](README.pl.md)

A job application helper. Paste a link to a job ad, or its text, and see what your CV already covers, what is missing and
which of your projects to highlight. It also tracks applications: status, notes, history and follow-up reminders.

Everything runs on your own computer, in plain Python 3.11+: no libraries, no accounts, no AI model. The CV and notes are
never sent anywhere. The only network traffic is opening the link you paste. The interface is in Polish; ads and CVs can be
in Polish or English.

## Run

On Windows double-click **Pomocnik pracy.cmd**, then choose your CV (DOCX, HTML, TXT or MD; ideally one per language).
Elsewhere (not tested): `PYTHONPATH=src python -m pomocnik`, then open `http://127.0.0.1:8770`.

## How it works

```
link ─► JobPosting data (schema.org) ─┐
pasted text ──────────────────────────┴─► sections ─► requirements ─┐
CV files ─► skills with quotes, projects, languages ────────────────┴─► comparison with reasons
```

| Module | What it does |
|---|---|
| `fetch.py` | reads the structured data that job boards publish for search engines, and repairs their quirks |
| `ad.py` | tells required from nice-to-have, duties and benefits; "PyTorch or JAX" is one requirement, "Python and SQL" two |
| `slownik.txt`, `skills.py` | about 200 skills with Polish and English forms, what follows from what, and what is similar |
| `cv.py` | finds skills in the CV together with the place that proves them |
| `match.py` | the verdicts and the ranking of projects |
| `store.py` | SQLite: applications, reminders, `.ics` export |
| `web.py`, `static/index.html` | local server that refuses requests from other websites, and one plain HTML/JS page |

The rules are explicit on purpose. Every verdict shows its reason: a quote from the CV, or "follows from PyTorch".
Knowing something *similar* (they ask for AWS, the CV has Oracle Cloud) is shown but not counted as a match, and
requirements the program cannot judge, such as communication skills, are listed for you to decide.

## Limits

- Links work on boards that publish `JobPosting` data. Checked: justjoin.it, nofluffjobs.com, bulldogjob.pl, pracuj.pl,
  rocketjobs.pl. For others, paste the text.
- The rules were written and corrected on 15 real ads. Accuracy on new ads has not been measured.
- The dictionary covers IT, AI and industrial automation. You can add your own entries.
- No PDF CVs. Reminders show only while the program is open, unless you export them to a calendar.

## Tests

```
pip install -e ".[dev]"
pytest
```
