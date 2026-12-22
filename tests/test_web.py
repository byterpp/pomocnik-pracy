import json
import threading
import urllib.error
import urllib.request

import pytest

from pomocnik.app import App
from pomocnik.fetch import FetchError
from pomocnik.store import Store
from pomocnik.web import Server

AD = "Szukamy osoby, która lubi porządek w kodzie i zna się na rzeczy.\n# Wymagania\n- Python i Rust\n- angielski B2"


class Client:
    def __init__(self, server):
        self.url = f"http://127.0.0.1:{server.server_port}"

    def ask(self, path, body=None, **headers):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}}
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url + path, data, headers), timeout=10) as r:
                raw = r.read().decode()
                return r.status, json.loads(raw) if "json" in r.headers["Content-Type"] else raw
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())


@pytest.fixture
def world(tmp_path):
    def get(url):
        if "zle" in url:
            raise FetchError("portal nie wpuścił programu")
        return {"title": "Tester", "company": "Firma", "location": "", "salary": "", "expires": "", "url": url, "text": AD}

    cv = tmp_path / "cv.txt"
    cv.write_text("PROJEKTY\nrobot\n- sterowanie w Pythonie\nJęzyki: angielski B2", encoding="utf-8")
    store = Store(tmp_path / "x.sqlite")
    app = App(store, pick=lambda: str(cv), get=get)
    server = Server(0, app)
    app.on_quit = lambda: threading.Thread(target=server.shutdown).start()
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    client = Client(server)
    client.cv, client.thread = cv, thread
    yield client
    server.shutdown()
    server.server_close()
    store.close()


def test_from_link_to_answer(world):
    assert world.ask("/api/cv/pick", {})[0] == 200
    _, seen = world.ask("/api/analyze", {"source": "https://praca.example/1"})
    assert seen["result"]["counts"]["must"] == [1, 2] and seen["twin"] is None
    _, new = world.ask("/api/jobs", {**seen["job"], "status": "sent"})
    _, state = world.ask("/api/state")
    assert state["jobs"][0]["counts"]["must"] == [1, 2] and state["stats"]["sent"] == 1
    assert world.ask("/api/analyze", {"source": "https://praca.example/1"})[1]["twin"]["id"] == new["id"]
    world.ask("/api/answer", {"name": "Rust", "known": True})
    assert world.ask(f"/api/jobs/{new['id']}")[1]["result"]["counts"]["must"] == [2, 2]
    world.ask(f"/api/jobs/{new['id']}/edit", {"note": "zadzwonić"})
    _, shown = world.ask(f"/api/jobs/{new['id']}")
    assert shown["job"]["note"] == "zadzwonić" and shown["job"]["title"] == "Tester"
    assert "BEGIN:VEVENT" in world.ask(f"/api/jobs/{new['id']}/przypomnienie.ics")[1]
    world.ask(f"/api/jobs/{new['id']}/delete", {})
    assert world.ask(f"/api/jobs/{new['id']}")[0] == 400


def test_changed_cv_is_read_again(world):
    import os
    world.ask("/api/cv/pick", {})
    world.ask("/api/cv/pick", {})
    world.cv.write_text("Python, Rust i inne rzeczy", encoding="utf-8")
    os.utime(world.cv, (1, 1))
    _, state = world.ask("/api/state")
    assert len(state["cvs"]) == 1 and state["cvs"][0]["skills"] == ["Python", "Rust"]
    world.cv.unlink()
    assert "nie ma już" in world.ask("/api/state")[1]["cvs"][0]["problem"]


def test_same_ad_again_keeps_its_title(world):
    world.ask("/api/cv/pick", {})
    _, seen = world.ask("/api/analyze", {"job": {"title": "Junior Tester", "text": AD}})
    assert seen["result"]["seniority"] == "junior" and seen["job"]["title"] == "Junior Tester"


def test_problems_reach_the_page(world):
    for source, message in [("", "wklej"), ("https://zle.example", "nie wpuścił"), ("za krótko", "za mało")]:
        status, answer = world.ask("/api/analyze", {"source": source})
        assert status == 400 and message in answer["error"]
    assert world.ask("/nic")[0] == 404 and world.ask("/api/nic", {})[0] == 404
    assert world.ask("/api/jobs", {"title": "x", "url": "javascript:alert(1)"})[0] == 400


def test_other_websites_are_refused(world):
    assert world.ask("/")[0] == 200
    assert world.ask("/api/state", Host="zla-strona.example")[0] == 403
    assert world.ask("/api/state", Sec_Fetch_Site="cross-site")[0] == 403
    assert world.ask("/api/quit", {}, Content_Type="text/plain")[0] == 403


def test_quit(world):
    assert world.ask("/api/quit", {})[0] == 200
    world.thread.join(5)
    assert not world.thread.is_alive()
