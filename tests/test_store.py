from datetime import date, timedelta

import pytest

from pomocnik.store import Store, StoreError, calendar


class Clock:
    day = date(2026, 12, 22)  # Tuesday

    def __call__(self):
        return self.day

    def skip(self, days):
        self.day += timedelta(days=days)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(clock):
    s = Store(":memory:", clock)
    yield s
    s.close()


def test_sending_a_cv_sets_reminders(store, clock):
    job = store.add({"title": "Tester", "company": "Firma"}, "sent")
    assert store.job(job)["remind"] == "2026-12-29" and store.todo() == []
    clock.skip(8)
    assert [(t["what"], t["days"]) for t in store.todo()] == [("Zapytaj, co z Twoim CV", -1)]
    store.done(job)
    assert store.job(job)["remind"] == "2027-01-06" and "cisza" in store.job(job)["remind_what"]
    clock.skip(7)
    store.done(job)
    assert store.job(job)["remind"] == "" and store.todo() == []


def test_reminders_avoid_weekends(store, clock):
    clock.day = date(2026, 12, 19)  # Saturday
    job = store.add({"title": "x"}, "sent")
    assert store.job(job)["remind"] == "2026-12-28"
    store.postpone(job, 8)
    assert store.job(job)["remind"] == "2026-12-28"


def test_new_status_drops_the_old_reminder(store):
    job = store.add({"title": "x"}, "sent")
    store.set_status(job, "talk")
    assert store.job(job)["remind"] == ""
    assert [e["what"] for e in store.events(job)] == ["Rozmowa", "Wysłane", "Zapisane"]


def test_ads_about_to_disappear(store, clock):
    for title, expires, status in [("a", "2026-12-24", "saved"), ("b", "2027-02-01", "saved"), ("c", "2026-12-24", "sent"),
                                   ("d", "2026-12-01", "saved")]:
        store.add({"title": title, "expires": expires}, status)
    assert [(t["title"], t["days"]) for t in store.todo()] == [("a", 2)]


def test_stats_come_from_history(store, clock):
    one, two = store.add({"title": "x"}, "sent"), store.add({"title": "y"}, "sent")
    store.add({"title": "z"})
    clock.skip(5)
    store.set_status(one, "talk")
    store.set_status(one, "refused")
    assert store.stats() == {"sent": 2, "answered": 1, "talks": 1, "offers": 0, "wait": 5}
    store.delete(two)
    assert store.stats()["sent"] == 1 and store.events(two) == []


def test_twin(store):
    job = store.add({"title": "Młodszy Tester", "company": "Łoś", "url": "https://a.example/1"})
    assert store.twin("https://a.example/1", "", "")["id"] == job
    assert store.twin("https://b.example/9", "ŁOŚ", "młodszy tester")["id"] == job
    assert store.twin("", "", "Młodszy Tester") is None


def test_mistakes(store):
    with pytest.raises(StoreError, match="stanowiska"):
        store.add({"title": " "})
    job = store.add({"title": "x"})
    for work in (lambda: store.set_status(job, "nic"), lambda: store.remind(job, "jutro"), lambda: store.job(99)):
        with pytest.raises(StoreError):
            work()


def test_calendar(store):
    job = store.add({"title": "Inżynier; żółw, " + "ą" * 60, "company": "Firma"}, "sent")
    text = calendar(store.job(job), "20261222T100000Z")
    lines = text.split("\r\n")
    assert "DTSTART;VALUE=DATE:20261229" in lines and "DTEND;VALUE=DATE:20261230" in lines
    assert all(len(x.encode()) <= 75 for x in lines)
    assert "Inżynier\\; żółw\\, " + "ą" * 60 in text.replace("\r\n ", "")
