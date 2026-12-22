"""Saved ads, what happened with them and when to do something. One SQLite file."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import date, timedelta
from pathlib import Path

from .text import fold

STATUSES = {"saved": "Zapisane", "sent": "Wysłane", "task": "Zadanie", "talk": "Rozmowa", "offer": "Oferta",
            "refused": "Odmowa", "silence": "Cisza", "withdrawn": "Rezygnacja"}
OPEN = ("saved", "sent", "task", "talk", "offer")
ANSWERED = ("task", "talk", "offer", "refused")
FIELDS = ("url", "title", "company", "location", "salary", "expires", "text", "note", "contact")
FOLLOW_UP = 7  # days without an answer after which it is worth asking
EXPIRING = 4

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, url TEXT, title TEXT, company TEXT, location TEXT, salary TEXT,
    expires TEXT, text TEXT, note TEXT, contact TEXT, status TEXT, created TEXT, remind TEXT, remind_what TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, job INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
    day TEXT, kind TEXT, what TEXT);
CREATE TABLE IF NOT EXISTS answers(name TEXT PRIMARY KEY, known INTEGER);
CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT);
"""


class StoreError(Exception):
    pass


def workday(day: date) -> date:
    """Saturday and Sunday move to Monday."""
    return day + timedelta(days=max(0, 7 - day.weekday()) if day.weekday() > 4 else 0)


class Store:
    def __init__(self, path: Path | str, today=date.today):
        self.today, self.lock = today, threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("PRAGMA foreign_keys=ON; PRAGMA secure_delete=ON;" + _SCHEMA)

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def rows(self, sql: str, args=()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def _write(self, sql: str, args=()) -> int:
        with self.lock:
            return self.db.execute(sql, args).lastrowid

    # settings and answers
    def cvs(self) -> list[str]:
        found = self.rows("SELECT value FROM settings WHERE name='cv'")
        return json.loads(found[0]["value"]) if found else []

    def set_cvs(self, paths: list[str]) -> None:
        self._write("INSERT OR REPLACE INTO settings VALUES('cv', ?)", (json.dumps(paths),))

    def answers(self) -> dict[str, bool]:
        return {r["name"]: bool(r["known"]) for r in self.rows("SELECT * FROM answers ORDER BY name")}

    def answer(self, name: str, known: bool | None) -> None:
        if known is None:
            self._write("DELETE FROM answers WHERE name=?", (name,))
        else:
            self._write("INSERT OR REPLACE INTO answers VALUES(?,?)", (name, int(known)))

    # jobs
    def job(self, job_id: int) -> dict:
        found = self.rows("SELECT * FROM jobs WHERE id=?", (job_id,))
        if not found:
            raise StoreError("tego ogłoszenia już tu nie ma")
        return found[0]

    def events(self, job_id: int) -> list[dict]:
        return self.rows("SELECT id, day, kind, what FROM events WHERE job=? ORDER BY day DESC, id DESC", (job_id,))

    def twin(self, url: str, company: str, title: str) -> dict | None:
        """The same ad saved before: by its link, or by company and title (the same job on two portals)."""
        for r in self.rows("SELECT id, url, title, company, status, created FROM jobs ORDER BY id DESC"):
            if (url and r["url"] == url) or (company and fold(r["company"]) == fold(company) and fold(r["title"]) == fold(title)):
                return r
        return None

    def add(self, fields: dict, status: str = "saved") -> int:
        values = {k: str(fields.get(k) or "").strip() for k in FIELDS}
        if not values["title"]:
            raise StoreError("wpisz nazwę stanowiska")
        with self.lock:
            job_id = self._write(
                f"INSERT INTO jobs({','.join(FIELDS)}, status, created, remind, remind_what) "
                f"VALUES({','.join('?' * len(FIELDS))}, 'saved', ?, '', '')", (*values.values(), self.today().isoformat()))
            self._event(job_id, "saved", "Zapisane")
            if status != "saved":
                self.set_status(job_id, status)
        return job_id

    def edit(self, job_id: int, fields: dict) -> None:
        self.job(job_id)
        for name in FIELDS:
            if name in fields:
                value = str(fields[name] or "").strip()
                if name == "title" and not value:
                    raise StoreError("wpisz nazwę stanowiska")
                self._write(f"UPDATE jobs SET {name}=? WHERE id=?", (value, job_id))

    def delete(self, job_id: int) -> None:
        self._write("DELETE FROM jobs WHERE id=?", (job_id,))

    def _event(self, job_id: int, kind: str, what: str) -> None:
        self._write("INSERT INTO events(job, day, kind, what) VALUES(?,?,?,?)", (job_id, self.today().isoformat(), kind, what))

    def set_status(self, job_id: int, status: str) -> None:
        if status not in STATUSES:
            raise StoreError("nie ma takiego statusu")
        with self.lock:
            old = self.job(job_id)
            if old["status"] == status:
                return
            self._write("UPDATE jobs SET status=? WHERE id=?", (status, job_id))
            self._event(job_id, status, STATUSES[status])
            if status == "sent":
                self.remind(job_id, workday(self.today() + timedelta(days=FOLLOW_UP)).isoformat(), "Zapytaj, co z Twoim CV")
            else:  # the old reminder was about the previous stage
                self.remind(job_id, "", "")

    def remind(self, job_id: int, day: str, what: str = "") -> None:
        if day:
            try:
                day = date.fromisoformat(day).isoformat()
            except ValueError as e:
                raise StoreError("nie rozumiem tej daty") from e
        what = (what.strip() or "Wróć do tego") if day else ""
        self._write("UPDATE jobs SET remind=?, remind_what=? WHERE id=?", (day, what, job_id))

    def done(self, job_id: int) -> None:
        """The reminder was dealt with. After asking about the CV once, one more date is set: to close the matter."""
        with self.lock:
            job = self.job(job_id)
            if not job["remind"]:
                return
            self._event(job_id, "done", f"Zrobione: {job['remind_what']}")
            asked = sum(e["kind"] == "done" for e in self.events(job_id))
            if job["status"] == "sent" and asked == 1:
                self.remind(job_id, workday(self.today() + timedelta(days=FOLLOW_UP)).isoformat(),
                            "Nadal cisza? Zamknij albo zapytaj ostatni raz")
            else:
                self.remind(job_id, "", "")

    def postpone(self, job_id: int, days: int) -> None:
        job = self.job(job_id)
        self.remind(job_id, workday(self.today() + timedelta(days=days)).isoformat(), job["remind_what"])

    # summaries
    def todo(self) -> list[dict]:
        """What to do today and what is late, then saved ads that are about to disappear."""
        today = self.today()
        out = [{"job": r["id"], "title": r["title"], "company": r["company"], "status": r["status"], "what": r["remind_what"],
                "days": (date.fromisoformat(r["remind"]) - today).days, "kind": "remind"}
               for r in self.rows("SELECT * FROM jobs WHERE remind<>'' AND remind<=? ORDER BY remind", (today.isoformat(),))]
        soon = (today + timedelta(days=EXPIRING)).isoformat()
        for r in self.rows("SELECT * FROM jobs WHERE status='saved' AND expires>=? AND expires<=? ORDER BY expires",
                           (today.isoformat(), soon)):
            out.append({"job": r["id"], "title": r["title"], "company": r["company"], "status": r["status"], "what": "Wyślij CV",
                        "days": (date.fromisoformat(r["expires"]) - today).days, "kind": "expires"})
        return out

    def stats(self) -> dict:
        """From the history, not from the present status: a refusal after an interview still was an answer."""
        history: dict[int, dict[str, str]] = {}
        for e in self.rows("SELECT job, kind, min(day) AS day FROM events GROUP BY job, kind"):
            history.setdefault(e["job"], {})[e["kind"]] = e["day"]
        sent = [h for h in history.values() if any(k in h for k in ("sent", *ANSWERED))]
        answered = [h for h in sent if any(k in h for k in ANSWERED)]
        waits = sorted((date.fromisoformat(min(h[k] for k in ANSWERED if k in h)) - date.fromisoformat(h["sent"])).days
                       for h in answered if "sent" in h)
        return {"sent": len(sent), "answered": len(answered), "talks": sum("talk" in h for h in sent),
                "offers": sum("offer" in h for h in sent), "wait": waits[len(waits) // 2] if waits else None}


def calendar(job: dict, stamp: str) -> str:
    """The reminder as an .ics file: a phone or Outlook will show it even when this program is closed."""
    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")

    day = date.fromisoformat(job["remind"])
    name = f"{job['remind_what']}: {job['title']}" + (f" ({job['company']})" if job["company"] else "")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//pomocnik-pracy//PL", "BEGIN:VEVENT",
             f"UID:pomocnik-pracy-{job['id']}-{day:%Y%m%d}", f"DTSTAMP:{stamp}",
             f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}", f"SUMMARY:{esc(name)}",
             *([f"DESCRIPTION:{esc(job['url'])}"] if job["url"] else []),
             "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{esc(name)}", "TRIGGER:PT9H", "END:VALARM",
             "END:VEVENT", "END:VCALENDAR"]
    return "".join(_wrap(line) + "\r\n" for line in lines)


def _wrap(line: str) -> str:
    """Lines of an .ics file may have at most 75 bytes, and a Polish letter must not be cut in half."""
    out, now = [], ""
    for c in line:
        if len((now + c).encode()) > 74:
            out.append(now)
            now = " "
        now += c
    return "\r\n".join([*out, now])
