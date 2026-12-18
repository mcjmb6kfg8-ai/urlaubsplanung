"""Gemeinsame Test-Fixtures: frische App mit Demo-Team in einem temporären Projektordner."""
import os
import re
import sys

import pytest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, SRC)

import app as appmod  # noqa: E402
import db  # noqa: E402

H = {"X-Requested-With": "urlaubsplaner"}
DEMO_PW = "Demo-2026!"
ADMIN_PW = "Admin-Test-2026"


def login(client, username, password):
    """Meldet über das Formular an und gibt das Redirect-Ziel zurück ('/' = Erfolg)."""
    client.get("/login")
    with client.session_transaction() as sess:
        token = sess["csrf"]
    resp = client.post("/login", data={"username": username, "password": password, "csrf": token})
    return resp.headers.get("Location", "")


class Ctx:
    """Bündelt App, angemeldete Clients und Nachschlagetabellen für Typen und Personen."""

    def __init__(self, flask_app, home):
        self.app = flask_app
        self.home = home
        self.admin_start_pw = re.search(
            r"Startpasswort: (\S+)", open(os.path.join(home, "data", "admin-startpasswort.txt"), encoding="utf-8").read()
        ).group(1)
        self._clients = {}

    def client(self, username):
        if username not in self._clients:
            c = self.app.test_client()
            if username == "admin":
                assert login(c, "admin", self.admin_start_pw) == "/"
                r = c.post("/api/me/password", json={"old": self.admin_start_pw, "new": ADMIN_PW}, headers=H)
                assert r.status_code == 200, r.json
            else:
                assert login(c, username, DEMO_PW) == "/"
            self._clients[username] = c
        return self._clients[username]

    @property
    def admin(self):
        return self.client("admin")

    @property
    def tl(self):
        return self.client("demo.becker")

    @property
    def emp(self):
        return self.client("demo.weber")

    def boot(self):
        return self.tl.get("/api/bootstrap").json

    @property
    def types(self):
        return {t["name"]: t["id"] for t in self.boot()["types"]}

    @property
    def users(self):
        return {u["username"]: u["id"] for u in self.boot()["users"]}


@pytest.fixture
def ctx(tmp_path):
    home = str(tmp_path)
    flask_app = appmod.create_app(home=home)
    flask_app.config["TESTING"] = True
    con = db.connect()
    appmod.seed_demo(con)
    con.close()
    appmod.THROTTLE.failures.clear()
    return Ctx(flask_app, home)
