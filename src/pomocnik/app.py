"""What the page can ask for. No HTTP here: requests come as a path and a dict, answers leave as a dict."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from . import ad, cv, fetch, match
from .skills import Skills
from .store import FIELDS, STATUSES, Store, StoreError, calendar

log = logging.getLogger(__name__)
TEXT_LIMIT = 60_000


class Problem(Exception):
    """Something the user can fix. The text is shown on the page."""


def pick_file() -> str:
    """The system's file dialog. A separate process, because Tk has to run in a main thread."""
    code = ("import tkinter as t, tkinter.filedialog as f; r=t.Tk(); r.withdraw(); r.attributes('-topmost', 1); "
            "print(f.askopenfilename(parent=r, title='Wybierz plik z CV', "
            "filetypes=[('CV', '*.docx *.html *.htm *.txt *.md'), ('Wszystkie pliki', '*.*')]), end='')")
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, encoding="utf-8",
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=600)
    return done.stdout.strip()


class App:
    def __init__(self, store: Store, skills: Skills | None = None, on_quit=lambda: None, pick=pick_file, get=fetch.fetch):
        self.store, self.on_quit, self.pick, self.get = store, on_quit, pick, get
        self.skills = skills or Skills.default()
        self._cvs: dict[str, tuple[float, cv.Cv]] = {}
        self._ads: dict[tuple, ad.Ad] = {}
        self._lock = threading.Lock()

    # reading
    def cvs(self) -> tuple[list[cv.Cv], list[dict]]:
        """The CV files are read again whenever they change on the disk."""
        good, info = [], []
        with self._lock:
            for name in self.store.cvs():
                path = Path(name)
                try:
                    changed = path.stat().st_mtime
                    if name not in self._cvs or self._cvs[name][0] != changed:
                        self._cvs[name] = (changed, cv.load(path, self.skills))
                    one = self._cvs[name][1]
                    good.append(one)
                    info.append({"path": name, "name": path.name, "lang": one.lang, "skills": sorted(one.skills, key=str.lower),
                                 "projects": [p.name for p in one.projects], "problem": ""})
                except OSError:
                    info.append({"path": name, "name": path.name, "problem": "nie ma już tego pliku. Wskaż go jeszcze raz"})
                except cv.CvError as e:
                    info.append({"path": name, "name": path.name, "problem": str(e)})
        return good, info

    def _read(self, title: str, text: str, company: str) -> ad.Ad:
        key = (title, text, company)
        if key not in self._ads:
            if len(self._ads) > 2000:
                self._ads.clear()
            self._ads[key] = ad.read(title, text, self.skills, company)
        return self._ads[key]

    def _compare(self, job: dict, cvs: list[cv.Cv], answers: dict[str, bool]) -> dict:
        return match.compare(self._read(job["title"], job["text"], job["company"]), cvs, self.skills,
                             {n for n, known in answers.items() if known}, {n for n, known in answers.items() if not known})

    def state(self) -> dict:
        cvs, info = self.cvs()
        answers = self.store.answers()
        jobs, lacking = [], Counter()
        for job in self.store.rows("SELECT * FROM jobs ORDER BY id DESC"):
            result = self._compare(job, cvs, answers) if cvs and job["text"] else None
            jobs.append({k: job[k] for k in ("id", "title", "company", "location", "salary", "expires", "status", "created",
                                             "remind", "remind_what")} | {
                "counts": result["counts"] if result else None,
                "judge": len(result["unread"]) + len(result["ask"]) if result else 0})
            if result:
                lacking.update({v["skill"] for v in result["skills"] if v["state"] in (match.MISSING, match.NEAR)
                                and v["level"] != ad.USED})
        return {"cvs": info, "jobs": jobs, "todo": self.store.todo(), "stats": self.store.stats(), "statuses": STATUSES,
                "answers": answers, "today": self.store.today().isoformat(),
                "lacking": [[n, c] for n, c in lacking.most_common(8) if c > 1]}

    def show(self, job_id: int) -> dict:
        job = self.store.job(job_id)
        cvs, _ = self.cvs()
        return {"job": job, "events": self.store.events(job_id),
                "result": self._compare(job, cvs, self.store.answers()) if job["text"] else None}

    def calendar(self, job_id: int) -> str:
        job = self.store.job(job_id)
        if not job["remind"]:
            raise Problem("to ogłoszenie nie ma ustawionego przypomnienia")
        return calendar(job, f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}")

    # changing
    def post(self, path: str, body: dict) -> dict:
        try:
            return self._post(path.strip("/").split("/"), body)
        except (fetch.FetchError, StoreError, cv.CvError) as e:
            raise Problem(str(e)) from e

    def _post(self, path: list[str], body: dict) -> dict:
        match path:
            case ["analyze"]:
                return self.analyze(body)
            case ["jobs"]:
                return {"id": self.store.add(self._fields(body), body.get("status") or "saved")}
            case ["jobs", number, action] if number.isdigit():
                return self._change(int(number), action, body)
            case ["answer"]:
                name, known = _text(body, "name", 80), body.get("known")
                if not name or known not in (True, False, None):
                    raise Problem("niepełna odpowiedź")
                self.store.answer(name, known)
            case ["cv", "pick"]:
                return self.add_cv(self.pick())
            case ["cv", "remove"]:
                self.store.set_cvs([p for p in self.store.cvs() if p != body.get("path")])
            case ["quit"]:
                self.on_quit()
            case _:
                raise LookupError
        return {}

    def analyze(self, body: dict) -> dict:
        source = _text(body, "source", TEXT_LIMIT)
        if isinstance(body.get("job"), dict):  # the same ad once more, after an answer 'I know this'
            job = {k: "" for k in FIELDS} | self._fields(body["job"])
        elif not source:
            raise Problem("wklej link albo treść ogłoszenia")
        elif len(source.split()) == 1 and source.lower().startswith(("http://", "https://", "www.")):
            job = self.get(source if "://" in source else f"https://{source}")
        else:
            if len(source) < 80:
                raise Problem("to za mało tekstu na ogłoszenie. Wklej link albo całą treść")
            job = {"title": "", "company": "", "location": "", "salary": "", "expires": "", "url": "", "text": source}
        cvs, _ = self.cvs()
        return {"job": job, "result": self._compare(job, cvs, self.store.answers()),
                "twin": self.store.twin(job["url"], job["company"], job["title"])}

    def _change(self, job_id: int, action: str, body: dict) -> dict:
        self.store.job(job_id)
        match action:
            case "edit":
                self.store.edit(job_id, self._fields(body))
            case "status":
                self.store.set_status(job_id, _text(body, "status", 20))
            case "remind":
                self.store.remind(job_id, _text(body, "day", 10), _text(body, "what", 200))
            case "done":
                self.store.done(job_id)
            case "postpone":
                self.store.postpone(job_id, 7)
            case "delete":
                self.store.delete(job_id)
            case _:
                raise LookupError
        return {}

    def _fields(self, body: dict) -> dict:
        limits = {"text": TEXT_LIMIT, "note": 20_000}
        fields = {k: _text(body, k, limits.get(k, 1000)) for k in FIELDS if k in body}
        if fields.get("url"):
            fields["url"] = fetch.clean_url(fields["url"])
        if fields.get("expires"):
            try:
                fields["expires"] = datetime.fromisoformat(fields["expires"]).date().isoformat()
            except ValueError:
                fields["expires"] = ""
        return fields

    def add_cv(self, name: str) -> dict:
        if name:
            path = Path(name)
            one = cv.load(path, self.skills)  # says what is wrong before the file gets on the list
            if not one.skills:
                raise Problem("nie znalazłem w tym pliku żadnych umiejętności. Czy to na pewno CV?")
            known = self.store.cvs()
            if str(path) not in known:
                self.store.set_cvs([*known, str(path)])
        return {}


def _text(body: dict, name: str, limit: int) -> str:
    value = body.get(name)
    return value.strip()[:limit] if isinstance(value, str) else ""
