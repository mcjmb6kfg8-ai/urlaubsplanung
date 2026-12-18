"""Startet die Urlaubsplanung für die Live-Demo im Browser (Pyodide).

Es läuft das unveränderte Backend aus src/. Unterschiede zur echten Installation:
  - Datenbank und Dateien liegen im Arbeitsspeicher des Browser-Tabs (Neuladen = Neustart)
  - Pyodide bringt kein hashlib.pbkdf2_hmac mit; Demo-Passwörter werden daher mit einem
    gesalzenen SHA-256 gespeichert. Die echte Installation nutzt weiterhin PBKDF2.
  - Statt einer Anmeldung wechselt die Demo-Leiste zwischen drei vorbereiteten Rollen.
"""
import hashlib
import hmac
import json
import secrets
from urllib.parse import urlsplit

import auth

DEMO_PASSWORD = "Demo-2026!"
HOME = "/home/pyodide/urlaubsplanung"


def _hash(password):
    salt = secrets.token_hex(8)
    return f"demo-sha256${salt}${hashlib.sha256((salt + password).encode()).hexdigest()}"


def _verify(stored, password):
    try:
        _, salt, digest = (stored or "").split("$")
    except ValueError:
        return False
    return hmac.compare_digest(digest, hashlib.sha256((salt + password).encode()).hexdigest())


auth.hash_password = _hash
auth.verify_password = _verify

import app as appmod  # noqa: E402  (erst nach dem Ersetzen der Passwortfunktionen)
import db  # noqa: E402

flask_app = appmod.create_app(home=HOME)
_con = db.connect()
appmod.seed_demo(_con)
_con.execute("UPDATE users SET password_hash = ?, must_change_pw = 0, display_name = 'Admin (Demo)' WHERE username = 'admin'",
             (_hash(DEMO_PASSWORD),))
_con.execute("UPDATE settings SET value = 'Urlaubsplanung – Demo' WHERE key = 'app_title'")
_con.commit()
_con.close()

ROLES = {"teamleitung": "demo.becker", "mitarbeiter": "demo.weber", "admin": "admin"}
_clients = {}
_active = "teamleitung"


def _client(role):
    if role not in _clients:
        client = flask_app.test_client()
        client.get("/login")
        with client.session_transaction() as sess:
            token = sess["csrf"]
        resp = client.post("/login", data={"username": ROLES[role], "password": DEMO_PASSWORD, "csrf": token})
        if resp.headers.get("Location") != "/":
            raise RuntimeError(f"Demo-Anmeldung als {role} fehlgeschlagen: {resp.headers.get('Location')}")
        _clients[role] = client
    return _clients[role]


def set_role(role):
    global _active
    if role not in ROLES:
        raise ValueError(role)
    _active = role
    _client(role)
    return role


def active_role():
    return _active


def handle(method, url, headers_json, body):
    """Leitet einen fetch()-Aufruf an die Flask-App weiter: (Status, Header-JSON, Body-Bytes)."""
    parts = urlsplit(url)
    path = parts.path[parts.path.find("/api/"):] if "/api/" in parts.path else parts.path
    headers = json.loads(headers_json or "{}")
    data = bytes(body.to_py()) if body is not None and hasattr(body, "to_py") else (body or b"")
    resp = _client(_active).open(path, method=method, query_string=parts.query, headers=headers, data=data)
    out_headers = [(k, v) for k, v in resp.headers if k.lower() != "set-cookie"]
    return resp.status_code, json.dumps(out_headers), resp.get_data()


# Rolle Teamleitung vorab anmelden, damit der erste Aufruf schnell ist
_client(_active)
