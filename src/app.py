#!/usr/bin/env python3
"""Urlaubsplanung – Urlaubs- und Einsatzplanung für Abteilungen.

Start (aus dem Projektordner):
    python src/app.py                 normaler Start
    python src/app.py --demo          zusätzlich Demo-Team mit Beispieleinträgen anlegen
    python src/app.py --reset-admin   neues Startpasswort für 'admin'
    python src/app.py --init          Datenbank anlegen und beenden (für Installationsskripte)
    python src/app.py --backup ZIEL   Datenbank sichern (Datei oder Ordner) und beenden
    python src/app.py --version       Version ausgeben
"""
import argparse
import configparser
import csv
import datetime as dt
import io
import json
import os
import secrets
import sys
from functools import wraps

from flask import (Flask, Response, g, jsonify, redirect, render_template, request,
                   session)

import auth
import db
import kalender
import logic
from version import __version__

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Projektordner: hier liegen config.ini und data/. Für Tests oder abweichende Installationen
# per Umgebungsvariable URLAUBSPLANUNG_HOME umlenkbar.
HOME_DIR = os.environ.get("URLAUBSPLANUNG_HOME") or os.path.dirname(BASE_DIR)
ROLES = ("mitarbeiter", "teamleiter", "admin")
ROLE_LABEL = {"mitarbeiter": "Mitarbeiter/in", "teamleiter": "Teamleitung", "admin": "Administration"}


# =========================================================================== Konfiguration

def load_config():
    cp = configparser.ConfigParser(interpolation=None)
    cp.read_dict({
        "app": {"host": "127.0.0.1", "port": "8080", "database": "data/urlaubsplaner.db",
                "session_hours": "10", "secure_cookies": "false",
                "behind_proxy": "false"},
        "ldap": {"enabled": "false", "server": "", "use_ssl": "true", "start_tls": "false", "ca_file": "",
                 "upn_suffix": "", "base_dn": "", "auto_create": "true", "sync_roles": "true",
                 "admin_group": "", "teamleiter_group": "", "required_group": ""},
        "sso": {"enabled": "false", "header": "REMOTE_USER", "auto_create": "false"},
    })
    cp.read(os.path.join(HOME_DIR, "config.ini"), encoding="utf-8")
    return cp


CFG = load_config()
THROTTLE = auth.LoginThrottle()


def data_path(rel):
    p = rel if os.path.isabs(rel) else os.path.join(HOME_DIR, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def secret_key():
    path = data_path("data/secret.key")
    if not os.path.exists(path):
        with open(path, "w", encoding="ascii") as fh:
            fh.write(secrets.token_hex(32))
    with open(path, encoding="ascii") as fh:
        return fh.read().strip()


ADMIN_PW_FILE = None


# =========================================================================== Fehler & Hilfen

class ApiError(Exception):
    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.message = message
        self.status = status
        self.extra = extra


def fmt(value):
    return logic.d(value).strftime("%d.%m.%Y")


def span_text(start, end, half=False):
    text = fmt(start) if start == end else f"{fmt(start)} – {fmt(end)}"
    return text + (" (halber Tag)" if half else "")


def num(value):
    return f"{value:g}".replace(".", ",")


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("Ungültige Anfrage (JSON erwartet).")
    return data


def is_manager(user=None):
    user = user or g.user
    return user["role"] in ("teamleiter", "admin")


def pw_version(user):
    return (user["password_hash"] or "")[-16:]


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not g.user:
            raise ApiError("Nicht angemeldet.", 401)
        if g.user["must_change_pw"] and not request.path.startswith(("/api/me", "/api/logout", "/api/bootstrap")):
            raise ApiError("Bitte zuerst das Passwort ändern.", 403, must_change_pw=True)
        return fn(*args, **kwargs)
    return wrapper


def roles_required(*roles):
    def deco(fn):
        @wraps(fn)
        @login_required
        def wrapper(*args, **kwargs):
            if g.user["role"] not in roles:
                raise ApiError("Dafür fehlt die Berechtigung.", 403)
            return fn(*args, **kwargs)
        return wrapper
    return deco


def public_user(u):
    u = dict(u)
    u.pop("password_hash", None)
    u["role_label"] = ROLE_LABEL.get(u["role"], u["role"])
    return u


def get_type(type_id):
    t = db.q("SELECT * FROM entry_types WHERE id = ?", (type_id,), one=True)
    if not t:
        raise ApiError("Unbekannte Eintragsart.")
    return t


def get_user(user_id):
    u = db.q("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
    if not u:
        raise ApiError("Unbekannte Person.", 404)
    return u


def entry_snapshot(e):
    """Lesbare Darstellung eines Eintrags fürs Protokoll."""
    u = db.q("SELECT display_name FROM users WHERE id = ?", (e["user_id"],), one=True)
    t = db.q("SELECT name FROM entry_types WHERE id = ?", (e["type_id"],), one=True)
    return {
        "Person": u["display_name"] if u else e["user_id"],
        "Art": t["name"] if t else e["type_id"],
        "Von": fmt(e["start_date"]),
        "Bis": fmt(e["end_date"]),
        "Halber Tag": "ja" if e["half_day"] else "nein",
        "Notiz": e["note"] or "",
    }


# =========================================================================== App

def create_app(home=None):
    """Erzeugt die Flask-App. home: abweichender Projektordner (v. a. für Tests)."""
    global ADMIN_PW_FILE, HOME_DIR, CFG
    if home:
        HOME_DIR = os.path.abspath(home)
        CFG = load_config()
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config.update(
        SECRET_KEY=secret_key(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=CFG.getboolean("app", "secure_cookies"),
        SESSION_COOKIE_NAME="urlaubsplaner",
        PERMANENT_SESSION_LIFETIME=dt.timedelta(hours=CFG.getint("app", "session_hours")),
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    )
    app.json.sort_keys = False
    app.json.ensure_ascii = False
    db.DB_PATH = data_path(CFG.get("app", "database"))
    ADMIN_PW_FILE = data_path("data/admin-startpasswort.txt")
    app.teardown_appcontext(db.close_db)
    if CFG.getboolean("app", "behind_proxy"):
        # hinter IIS/ARR: echte Client-IP (X-Forwarded-For) und https-Schema übernehmen
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    con = db.connect()
    db.init_schema(con)
    first_start_setup(con)
    con.close()

    register_routes(app)
    return app


def first_start_setup(con):
    if con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        pw = auth.random_password()
        con.execute(
            "INSERT INTO users(username, display_name, auth_type, password_hash, role, must_change_pw, in_planner, created_at)"
            " VALUES('admin', 'Administrator', 'local', ?, 'admin', 1, 0, ?)",
            (auth.hash_password(pw), db.now()),
        )
        db.audit("user_create", "Erstes Administratorkonto 'admin' angelegt", "user", None, con=con)
        with open(ADMIN_PW_FILE, "w", encoding="utf-8") as fh:
            fh.write(f"Benutzer: admin\nStartpasswort: {pw}\n\nDiese Datei wird gelöscht, sobald das Passwort geändert wurde.\n")
        print("\n" + "=" * 64)
        print("  Erster Start: Administratorkonto angelegt")
        print("  Benutzer:  admin")
        print(f"  Passwort:  {pw}   (muss bei der ersten Anmeldung geändert werden)")
        print(f"  (auch gespeichert in {ADMIN_PW_FILE})")
        print("=" * 64 + "\n")
    if con.execute("SELECT COUNT(*) FROM calendars").fetchone()[0] == 0:
        state = db.get_settings(con)["state"]
        year = dt.date.today().year
        generate_holidays(con, state, year - 1, year + 2, actor=None)
    con.commit()


def generate_holidays(con, state, year_from, year_to, actor, calendar_id=None):
    state_name = kalender.STATES[state]
    if calendar_id:
        cal = con.execute("SELECT * FROM calendars WHERE id = ?", (calendar_id,)).fetchone()
        if not cal:
            raise ApiError("Kalender nicht gefunden.", 404)
        cal_id = cal["id"]
    else:
        name = f"Feiertage {state_name}"
        cal = con.execute("SELECT * FROM calendars WHERE name = ?", (name,)).fetchone()
        if cal:
            cal_id = cal["id"]
        else:
            cal_id = con.execute(
                "INSERT INTO calendars(name, kind, color, visible, source, created_at) VALUES(?, 'feiertag', '#e5484d', 1, ?, ?)",
                (name, f"Berechnet ({state})", db.now()),
            ).lastrowid
    added = 0
    for year in range(year_from, year_to + 1):
        for day, title in kalender.german_holidays(year, state):
            exists = con.execute("SELECT 1 FROM calendar_events WHERE calendar_id = ? AND start_date = ? AND title = ?",
                                 (cal_id, day.isoformat(), title)).fetchone()
            if not exists:
                con.execute("INSERT INTO calendar_events(calendar_id, start_date, end_date, title) VALUES(?,?,?,?)",
                            (cal_id, day.isoformat(), day.isoformat(), title))
                added += 1
    db.audit("calendar_generate", f"Feiertage {state_name} {year_from}–{year_to} erzeugt ({added} neu)",
             "calendar", cal_id, details={"Bundesland": state_name, "Jahre": f"{year_from}–{year_to}", "Neu": added},
             actor=actor, con=con)
    return cal_id, added


# =========================================================================== Routen

def register_routes(app):

    @app.errorhandler(ApiError)
    def handle_api_error(err):
        payload = {"error": err.message}
        payload.update(err.extra)
        return jsonify(payload), err.status

    @app.before_request
    def load_user():
        g.user = None
        uid = session.get("uid")
        if uid:
            u = db.q("SELECT * FROM users WHERE id = ?", (uid,), one=True)
            if u and u["active"] and session.get("pwv") == pw_version(u):
                g.user = dict(u)
            else:
                session.clear()
        if g.user is None and CFG.getboolean("sso", "enabled"):
            sso_login()
        # einfacher CSRF-Schutz: verändernde API-Aufrufe nur mit eigenem Header (setzt der Browser nie cross-site)
        if request.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("X-Requested-With") != "urlaubsplaner":
                return jsonify({"error": "Sicherheitsprüfung fehlgeschlagen (CSRF)."}), 403

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ------------------------------------------------------------------ Seiten

    @app.get("/")
    def index():
        if not g.user:
            return redirect("/login")
        settings = db.get_settings()
        return render_template("index.html", title=settings["app_title"])

    @app.get("/login")
    def login_page():
        if g.user:
            return redirect("/")
        session.setdefault("csrf", secrets.token_urlsafe(24))
        settings = db.get_settings()
        return render_template("login.html", title=settings["app_title"], csrf=session["csrf"], version=__version__,
                               ldap=CFG.getboolean("ldap", "enabled"), error=request.args.get("e"))

    @app.post("/login")
    def login_submit():
        if request.form.get("csrf") != session.get("csrf"):
            return redirect("/login?e=Sitzung+abgelaufen,+bitte+erneut+versuchen.")
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        ip = request.remote_addr
        if THROTTLE.locked(username, ip):
            return redirect("/login?e=Zu+viele+Fehlversuche.+Bitte+5+Minuten+warten.")
        try:
            user = authenticate(username, password)
        except auth.AuthError as exc:
            db.audit("login_failed", f"Anmeldung fehlgeschlagen für '{username}': {exc}", actor={"id": None, "display_name": username})
            db.get_db().commit()
            return redirect("/login?e=" + str(exc).replace(" ", "+"))
        if not user:
            THROTTLE.fail(username, ip)
            db.audit("login_failed", f"Anmeldung fehlgeschlagen für '{username}'", actor={"id": None, "display_name": username})
            db.get_db().commit()
            return redirect("/login?e=Benutzername+oder+Passwort+falsch.")
        THROTTLE.reset(username, ip)
        start_session(user, "Passwort" if user["auth_type"] == "local" else "Active Directory")
        return redirect("/")

    def start_session(user, method):
        session.clear()
        session.permanent = True
        session["uid"] = user["id"]
        session["pwv"] = pw_version(user)
        db.execute("UPDATE users SET last_login = ? WHERE id = ?", (db.now(), user["id"]))
        db.audit("login", f"{user['display_name']} hat sich angemeldet ({method})", "user", user["id"],
                 target_user_id=user["id"], actor=user)
        db.get_db().commit()
        g.user = dict(user)

    def authenticate(username, password):
        if not username or not password:
            return None
        ldap_on = CFG.getboolean("ldap", "enabled")
        user = db.q("SELECT * FROM users WHERE username = ?", (username,), one=True)
        if user is None and ldap_on:
            user = db.q("SELECT * FROM users WHERE username = ?", (auth.normalize_username(username),), one=True)
        if user and not user["active"]:
            return None
        if user and user["auth_type"] == "local":
            return user if auth.verify_password(user["password_hash"], password) else None
        if not ldap_on:
            return None
        lcfg = CFG["ldap"]
        info = auth.ldap_authenticate(lcfg, username, password)
        if not info:
            return None
        if not auth.in_required_group(lcfg, info["groups"]):
            raise auth.AuthError("Kein Zugriff: Benutzer ist nicht in der freigegebenen AD-Gruppe.")
        if user is None:
            if not lcfg.getboolean("auto_create"):
                raise auth.AuthError("AD-Anmeldung erfolgreich, aber für diese Person existiert noch kein Konto.")
            role = auth.role_from_groups(lcfg, info["groups"])
            uid = db.execute(
                "INSERT INTO users(username, display_name, email, auth_type, role, created_at) VALUES(?,?,?,'ad',?,?)",
                (info["username"], info["display_name"], info["email"], role, db.now()),
            ).lastrowid
            db.audit("user_create", f"Konto für {info['display_name']} automatisch aus dem AD angelegt ({ROLE_LABEL[role]})",
                     "user", uid, target_user_id=uid, actor={"id": None, "display_name": "System (AD)"})
        else:
            role = auth.role_from_groups(lcfg, info["groups"], user["role"]) if lcfg.getboolean("sync_roles") else user["role"]
            db.execute("UPDATE users SET display_name = ?, email = COALESCE(?, email), role = ? WHERE id = ?",
                       (info["display_name"] or user["display_name"], info["email"], role, user["id"]))
            if role != user["role"]:
                db.audit("user_update", f"Rolle von {user['display_name']} per AD-Gruppe auf {ROLE_LABEL[role]} gesetzt",
                         "user", user["id"], target_user_id=user["id"], actor={"id": None, "display_name": "System (AD)"})
            uid = user["id"]
        db.get_db().commit()
        return db.q("SELECT * FROM users WHERE id = ?", (uid,), one=True)

    def sso_login():
        """Windows-Anmeldung über vorgeschalteten Webserver (z. B. IIS mit Windows-Authentifizierung)."""
        raw = request.headers.get(CFG.get("sso", "header"), "") or request.environ.get(CFG.get("sso", "header"), "")
        name = auth.normalize_username(raw)
        if not name:
            return
        user = db.q("SELECT * FROM users WHERE username = ?", (name,), one=True)
        if user is None and CFG.getboolean("sso", "auto_create"):
            uid = db.execute("INSERT INTO users(username, display_name, auth_type, role, created_at) VALUES(?,?,'ad','mitarbeiter',?)",
                             (name, name, db.now())).lastrowid
            db.audit("user_create", f"Konto für {name} per Windows-Anmeldung angelegt", "user", uid, target_user_id=uid,
                     actor={"id": None, "display_name": "System (SSO)"})
            user = db.q("SELECT * FROM users WHERE id = ?", (uid,), one=True)
        if user and user["active"]:
            start_session(user, "Windows-Anmeldung")

    @app.post("/api/logout")
    def logout():
        if g.user:
            db.audit("logout", f"{g.user['display_name']} hat sich abgemeldet", "user", g.user["id"],
                     target_user_id=g.user["id"])
            db.get_db().commit()
        session.clear()
        return jsonify(ok=True)

    # ------------------------------------------------------------------ Grunddaten

    def planner_users():
        return [public_user(u) for u in db.q(
            "SELECT * FROM users WHERE active = 1 AND in_planner = 1 ORDER BY sort_order, display_name")]

    def all_types():
        return [dict(t) for t in db.q("SELECT * FROM entry_types ORDER BY sort_order, name")]

    @app.get("/api/bootstrap")
    @login_required
    def bootstrap():
        settings = db.get_settings()
        return jsonify(
            me=public_user(g.user),
            settings=settings,
            states=kalender.STATES,
            types=all_types(),
            users=planner_users(),
            ldap=CFG.getboolean("ldap", "enabled"),
            today=dt.date.today().isoformat(),
            version=__version__,
            pending=pending_count() if is_manager() else 0,
        )

    def pending_count():
        return db.q("SELECT COUNT(*) c FROM entries e JOIN entry_types t ON t.id = e.type_id WHERE t.approve_to IS NOT NULL",
                    one=True)["c"]

    @app.get("/api/me")
    @login_required
    def me():
        return jsonify(public_user(g.user))

    @app.post("/api/me/password")
    @login_required
    def change_password():
        data = body()
        if g.user["auth_type"] != "local":
            raise ApiError("Das Passwort von AD-Konten wird im Active Directory geändert.")
        if not auth.verify_password(g.user["password_hash"], data.get("old", "")):
            raise ApiError("Das bisherige Passwort ist falsch.")
        new = data.get("new", "")
        problem = auth.password_problem(new)
        if problem:
            raise ApiError(problem)
        if new == data.get("old"):
            raise ApiError("Das neue Passwort muss sich vom alten unterscheiden.")
        new_hash = auth.hash_password(new)
        db.execute("UPDATE users SET password_hash = ?, must_change_pw = 0 WHERE id = ?", (new_hash, g.user["id"]))
        db.audit("password_change", f"{g.user['display_name']} hat das eigene Passwort geändert", "user", g.user["id"],
                 target_user_id=g.user["id"])
        db.get_db().commit()
        session["pwv"] = new_hash[-16:]
        if g.user["username"].lower() == "admin" and os.path.exists(ADMIN_PW_FILE):
            os.remove(ADMIN_PW_FILE)
        return jsonify(ok=True)

    @app.get("/api/mysummary")
    @login_required
    def my_summary():
        year = int(request.args.get("year", dt.date.today().year))
        stats = logic.year_stats(db.get_db(), year, user_ids={g.user["id"]})
        return jsonify(stats["rows"][0] if stats["rows"] else None)

    # ------------------------------------------------------------------ Kalenderansicht

    @app.get("/api/calendar")
    @login_required
    def calendar_view():
        start = logic.d(request.args["from"])
        end = logic.d(request.args["to"])
        if (end - start).days > 400:
            raise ApiError("Zeitraum zu groß.")
        entries = db.q(
            "SELECT e.*, cu.display_name AS created_by_name, uu.display_name AS updated_by_name,"
            " au.display_name AS approved_by_name FROM entries e"
            " LEFT JOIN users cu ON cu.id = e.created_by LEFT JOIN users uu ON uu.id = e.updated_by"
            " LEFT JOIN users au ON au.id = e.approved_by"
            " WHERE e.end_date >= ? AND e.start_date <= ? ORDER BY e.start_date",
            (start.isoformat(), end.isoformat()))
        events = db.q(
            "SELECT e.id, e.calendar_id, e.start_date, e.end_date, e.title FROM calendar_events e"
            " JOIN calendars c ON c.id = e.calendar_id WHERE c.visible = 1 AND e.end_date >= ? AND e.start_date <= ?"
            " ORDER BY e.start_date", (start.isoformat(), end.isoformat()))
        cals = db.q("SELECT id, name, kind, color FROM calendars WHERE visible = 1 ORDER BY kind, name")
        return jsonify(
            entries=[dict(e) for e in entries],
            events=[dict(e) for e in events],
            calendars=[dict(c) for c in cals],
            users=planner_users(),
        )

    @app.get("/api/count")
    @login_required
    def count():
        t = get_type(int(request.args["type_id"]))
        start, end = logic.d(request.args["start"]), logic.d(request.args["end"])
        if end < start:
            return jsonify(days=0, mode=t["count_mode"])
        hol = logic.holiday_dates(db.get_db(), start, end)
        days = logic.count_days(start, end, t["count_mode"], request.args.get("half") == "1", hol)
        return jsonify(days=days, mode=t["count_mode"])

    # ------------------------------------------------------------------ Einträge

    def check_entry_permission(user_id, etype):
        if is_manager():
            return
        if user_id != g.user["id"]:
            raise ApiError("Nur eigene Einträge können bearbeitet werden.", 403)
        if etype["restricted"]:
            raise ApiError(f"„{etype['name']}“ kann nur von Teamleitung oder Administration eingetragen werden.", 403)

    def validate_entry(data, existing=None):
        try:
            user_id = int(data.get("user_id"))
            type_id = int(data.get("type_id"))
            start = logic.d(data.get("start_date"))
            end = logic.d(data.get("end_date"))
        except (TypeError, ValueError):
            raise ApiError("Bitte Person, Art und Zeitraum vollständig angeben.")
        if end < start:
            raise ApiError("Das Ende liegt vor dem Beginn.")
        if (end - start).days > 366:
            raise ApiError("Ein Eintrag darf höchstens ein Jahr umfassen.")
        half = 1 if data.get("half_day") else 0
        if half and start != end:
            raise ApiError("Ein halber Tag ist nur bei eintägigen Einträgen möglich.")
        user = get_user(user_id)
        if not user["active"]:
            raise ApiError("Die Person ist deaktiviert.")
        etype = get_type(type_id)
        if not etype["active"] and not (existing and existing["type_id"] == type_id):
            raise ApiError("Diese Eintragsart ist deaktiviert.")
        note = (data.get("note") or "").strip()[:500]
        return {"user_id": user_id, "type_id": type_id, "start_date": start.isoformat(),
                "end_date": end.isoformat(), "half_day": half, "note": note}, user, etype

    def entry_warnings(values, etype, entry_id=None):
        warnings = []
        overlaps = db.q(
            "SELECT e.*, t.name FROM entries e JOIN entry_types t ON t.id = e.type_id"
            " WHERE e.user_id = ? AND e.end_date >= ? AND e.start_date <= ? AND e.id IS NOT ?",
            (values["user_id"], values["start_date"], values["end_date"], entry_id))
        for o in overlaps:
            warnings.append(f"Überschneidung mit „{o['name']}“ ({span_text(o['start_date'], o['end_date'])})")
        if etype["duty"]:
            name = db.q("SELECT display_name FROM users WHERE id = ?", (values["user_id"],), one=True)["display_name"]
            for year, q, n, limit in logic.weekend_quarter_warnings(db.get_db(), values["user_id"], values["start_date"],
                                                                    values["end_date"], exclude_entry_id=entry_id):
                warnings.append(f"{name} hat damit {n} Wochenenddienste in Q{q}/{year} – mehr als die erlaubten {limit}.")
        min_staff = int(db.get_settings().get("min_staff") or 0)
        if etype["absent"] and min_staff > 0:
            staff = logic.staffing(db.get_db(), values["start_date"], values["end_date"], exclude_entry_id=entry_id,
                                   extra_absent=(values["user_id"], values["start_date"], values["end_date"], values["half_day"]))
            low = [day for day, n in staff.items() if n < min_staff]
            if low:
                days_txt = ", ".join(x.strftime("%d.%m.") for x in low[:6]) + (" …" if len(low) > 6 else "")
                warnings.append(f"Mindestbesetzung ({min_staff}) an {len(low)} Tag(en) unterschritten: {days_txt}")
        return warnings

    @app.post("/api/entries")
    @login_required
    def create_entry():
        values, user, etype = validate_entry(body())
        check_entry_permission(values["user_id"], etype)
        warnings = entry_warnings(values, etype)
        cur = db.execute(
            "INSERT INTO entries(user_id, type_id, start_date, end_date, half_day, note, created_by, created_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (values["user_id"], values["type_id"], values["start_date"], values["end_date"], values["half_day"],
             values["note"], g.user["id"], db.now()))
        entry = db.q("SELECT * FROM entries WHERE id = ?", (cur.lastrowid,), one=True)
        db.audit("entry_create",
                 f"{etype['name']} für {user['display_name']} eingetragen: {span_text(values['start_date'], values['end_date'], values['half_day'])}",
                 "entry", entry["id"], target_user_id=user["id"], details={"neu": entry_snapshot(entry)})
        db.get_db().commit()
        return jsonify(id=entry["id"], warnings=warnings)

    @app.put("/api/entries/<int:entry_id>")
    @login_required
    def update_entry(entry_id):
        old = db.q("SELECT * FROM entries WHERE id = ?", (entry_id,), one=True)
        if not old:
            raise ApiError("Eintrag nicht gefunden.", 404)
        check_entry_permission(old["user_id"], get_type(old["type_id"]))
        values, user, etype = validate_entry(body(), existing=old)
        check_entry_permission(values["user_id"], etype)
        warnings = entry_warnings(values, etype, entry_id)
        db.execute(
            "UPDATE entries SET user_id=?, type_id=?, start_date=?, end_date=?, half_day=?, note=?, updated_by=?, updated_at=?"
            " WHERE id = ?",
            (values["user_id"], values["type_id"], values["start_date"], values["end_date"], values["half_day"],
             values["note"], g.user["id"], db.now(), entry_id))
        new = db.q("SELECT * FROM entries WHERE id = ?", (entry_id,), one=True)
        before, after = entry_snapshot(old), entry_snapshot(new)
        if before == after:
            db.get_db().rollback()
            return jsonify(id=entry_id, warnings=[], unchanged=True)
        changed = [k for k in before if before[k] != after[k]]
        db.audit("entry_update",
                 f"{etype['name']} von {user['display_name']} geändert ({', '.join(changed)}): {span_text(new['start_date'], new['end_date'], new['half_day'])}",
                 "entry", entry_id, target_user_id=user["id"], details={"vorher": before, "nachher": after})
        db.get_db().commit()
        return jsonify(id=entry_id, warnings=warnings)

    @app.delete("/api/entries/<int:entry_id>")
    @login_required
    def delete_entry(entry_id):
        old = db.q("SELECT * FROM entries WHERE id = ?", (entry_id,), one=True)
        if not old:
            raise ApiError("Eintrag nicht gefunden.", 404)
        etype = get_type(old["type_id"])
        check_entry_permission(old["user_id"], etype)
        snap = entry_snapshot(old)
        db.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
        db.audit("entry_delete", f"{etype['name']} von {snap['Person']} gelöscht: {span_text(old['start_date'], old['end_date'], old['half_day'])}",
                 "entry", entry_id, target_user_id=old["user_id"], details={"vorher": snap})
        db.get_db().commit()
        return jsonify(ok=True)

    # ------------------------------------------------------------------ Anträge / Genehmigung

    @app.get("/api/requests")
    @roles_required("teamleiter", "admin")
    def list_requests():
        rows = db.q(
            "SELECT e.*, u.display_name, t.name AS type_name, t.count_mode, t2.name AS approve_name,"
            " cu.display_name AS created_by_name FROM entries e"
            " JOIN entry_types t ON t.id = e.type_id JOIN entry_types t2 ON t2.id = t.approve_to"
            " JOIN users u ON u.id = e.user_id LEFT JOIN users cu ON cu.id = e.created_by"
            " ORDER BY e.start_date")
        min_staff = int(db.get_settings().get("min_staff") or 0)
        out = []
        con = db.get_db()
        for r in rows:
            item = dict(r)
            hol = logic.holiday_dates(con, r["start_date"], r["end_date"])
            item["days"] = logic.count_days(r["start_date"], r["end_date"], r["count_mode"], r["half_day"], hol)
            staff = logic.staffing(con, r["start_date"], r["end_date"])
            item["min_present"] = min(staff.values()) if staff else None
            item["below_min"] = bool(min_staff and staff and min(staff.values()) < min_staff)
            others = db.q(
                "SELECT DISTINCT u.display_name FROM entries e JOIN entry_types t ON t.id = e.type_id"
                " JOIN users u ON u.id = e.user_id WHERE t.absent = 1 AND e.user_id != ? AND e.end_date >= ? AND e.start_date <= ?"
                " AND u.active = 1 AND u.in_planner = 1 ORDER BY u.display_name",
                (r["user_id"], r["start_date"], r["end_date"]))
            item["also_absent"] = [o["display_name"] for o in others]
            out.append(item)
        return jsonify(items=out, min_staff=min_staff)

    @app.post("/api/entries/<int:entry_id>/approve")
    @roles_required("teamleiter", "admin")
    def approve_entry(entry_id):
        e = db.q("SELECT * FROM entries WHERE id = ?", (entry_id,), one=True)
        if not e:
            raise ApiError("Eintrag nicht gefunden.", 404)
        t = get_type(e["type_id"])
        if not t["approve_to"]:
            raise ApiError("Dieser Eintrag muss nicht genehmigt werden.")
        target = get_type(t["approve_to"])
        before = entry_snapshot(e)
        db.execute("UPDATE entries SET type_id = ?, approved_by = ?, approved_at = ?, updated_by = ?, updated_at = ? WHERE id = ?",
                   (target["id"], g.user["id"], db.now(), g.user["id"], db.now(), entry_id))
        after = entry_snapshot(db.q("SELECT * FROM entries WHERE id = ?", (entry_id,), one=True))
        db.audit("entry_approve", f"{t['name']} von {before['Person']} genehmigt: {span_text(e['start_date'], e['end_date'], e['half_day'])}",
                 "entry", entry_id, target_user_id=e["user_id"], details={"vorher": before, "nachher": after})
        db.get_db().commit()
        return jsonify(ok=True)

    @app.post("/api/entries/<int:entry_id>/reject")
    @roles_required("teamleiter", "admin")
    def reject_entry(entry_id):
        reason = (body().get("reason") or "").strip()[:300]
        e = db.q("SELECT * FROM entries WHERE id = ?", (entry_id,), one=True)
        if not e:
            raise ApiError("Eintrag nicht gefunden.", 404)
        t = get_type(e["type_id"])
        if not t["approve_to"]:
            raise ApiError("Dieser Eintrag ist kein offener Antrag.")
        snap = entry_snapshot(e)
        db.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
        db.audit("entry_reject",
                 f"{t['name']} von {snap['Person']} abgelehnt: {span_text(e['start_date'], e['end_date'], e['half_day'])}"
                 + (f" – Grund: {reason}" if reason else ""),
                 "entry", entry_id, target_user_id=e["user_id"], details={"vorher": snap, "Grund": reason})
        db.get_db().commit()
        return jsonify(ok=True)

    # ------------------------------------------------------------------ Statistik

    VAC_FIELDS = ("allowance", "carryover", "allowance_explicit", "vac_approved", "vac_planned", "vac_rest")

    def stats_for_request(year):
        """Teamleitung/Administration: alle Personen inkl. Urlaubskonto.
        Mitarbeitende: nur eigene Zeile, ohne Urlaubszahlen und ohne Urlaubs-Arten."""
        manager = is_manager()
        data = logic.year_stats(db.get_db(), year, user_ids=None if manager else {g.user["id"]})
        data["show_vacation"] = manager
        if not manager:
            vac_ids = {str(t["id"]) for t in db.q("SELECT id FROM entry_types WHERE vacation != ''")}
            data["types"] = [t for t in data["types"] if str(t["id"]) not in vac_ids]
            for r in data["rows"]:
                for k in VAC_FIELDS:
                    r.pop(k, None)
                r["per_type"] = {k: v for k, v in r["per_type"].items() if k not in vac_ids}
        return data

    @app.get("/api/stats")
    @login_required
    def stats():
        return jsonify(stats_for_request(int(request.args.get("year", dt.date.today().year))))

    @app.get("/api/stats.csv")
    @login_required
    def stats_csv():
        year = int(request.args.get("year", dt.date.today().year))
        data = stats_for_request(year)
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        vac = data["show_vacation"]
        head = ["Name"] + (["Anspruch", "Übertrag", "Urlaub genehmigt", "Urlaub geplant", "Resturlaub"] if vac else [])
        head += ["Wochenenddienste", "WE Q1", "WE Q2", "WE Q3", "WE Q4", "Feiertagsdienste (werktags)"] + [t["name"] for t in data["types"]]
        w.writerow(head)
        for r in data["rows"]:
            vac_cols = [num(r["allowance"]), num(r["carryover"]), num(r["vac_approved"]),
                        num(r["vac_planned"]), num(r["vac_rest"])] if vac else []
            w.writerow([r["display_name"]] + vac_cols + [r["duty_weekends"]] + r["duty_weekends_q"] + [r["duty_holidays"]]
                       + [num(r["per_type"][str(t["id"])]) for t in data["types"]])
        db.audit("stats_export", f"Statistik {year} als CSV exportiert", "stats", None)
        db.get_db().commit()
        return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename=urlaubsstatistik-{year}.csv"})

    @app.get("/api/allowances")
    @roles_required("teamleiter", "admin")
    def get_allowances():
        year = int(request.args.get("year", dt.date.today().year))
        out = []
        con = db.get_db()
        for u in db.q("SELECT * FROM users WHERE active = 1 ORDER BY sort_order, display_name"):
            days, carry, explicit = logic.allowance_for(con, u, year)
            out.append({"user_id": u["id"], "display_name": u["display_name"], "days": days, "carryover": carry,
                        "explicit": explicit, "default": u["default_allowance"]})
        return jsonify(year=year, items=out)

    @app.put("/api/allowances")
    @roles_required("teamleiter", "admin")
    def put_allowances():
        data = body()
        year = int(data["year"])
        con = db.get_db()
        changed = 0
        for item in data.get("items", []):
            u = get_user(int(item["user_id"]))
            try:
                days = float(str(item["days"]).replace(",", "."))
                carry = float(str(item.get("carryover", 0) or 0).replace(",", "."))
            except ValueError:
                raise ApiError(f"Ungültige Zahl bei {u['display_name']}.")
            if not (0 <= days <= 100 and -50 <= carry <= 100):
                raise ApiError(f"Unplausibler Wert bei {u['display_name']}.")
            old_days, old_carry, _ = logic.allowance_for(con, u, year)
            if old_days == days and old_carry == carry:
                continue
            db.execute("INSERT INTO allowances(user_id, year, days, carryover) VALUES(?,?,?,?)"
                       " ON CONFLICT(user_id, year) DO UPDATE SET days = excluded.days, carryover = excluded.carryover",
                       (u["id"], year, days, carry))
            db.audit("allowance_update",
                     f"Urlaubsanspruch {year} von {u['display_name']}: {num(old_days)}+{num(old_carry)} → {num(days)}+{num(carry)} Tage",
                     "allowance", u["id"], target_user_id=u["id"],
                     details={"vorher": {"Anspruch": old_days, "Übertrag": old_carry}, "nachher": {"Anspruch": days, "Übertrag": carry}})
            changed += 1
        db.get_db().commit()
        return jsonify(ok=True, changed=changed)

    # ------------------------------------------------------------------ Protokoll

    @app.get("/api/audit")
    @login_required
    def audit_list():
        where, args = [], []
        if not is_manager():
            where.append("(actor_id = ? OR target_user_id = ?)")
            args += [g.user["id"], g.user["id"]]
        if request.args.get("action"):
            where.append("action LIKE ?")
            args.append(request.args["action"] + "%")
        if request.args.get("user"):
            where.append("(actor_id = ? OR target_user_id = ?)")
            args += [int(request.args["user"])] * 2
        if request.args.get("q"):
            where.append("(summary LIKE ? OR actor_name LIKE ?)")
            args += [f"%{request.args['q']}%"] * 2
        if request.args.get("from"):
            where.append("ts >= ?")
            args.append(request.args["from"])
        if request.args.get("to"):
            where.append("ts < ?")
            args.append((logic.d(request.args["to"]) + dt.timedelta(days=1)).isoformat())
        sql_where = (" WHERE " + " AND ".join(where)) if where else ""
        page = max(int(request.args.get("page", 1)), 1)
        size = 100
        total = db.q(f"SELECT COUNT(*) c FROM audit_log{sql_where}", args, one=True)["c"]
        rows = db.q(f"SELECT * FROM audit_log{sql_where} ORDER BY id DESC LIMIT ? OFFSET ?", args + [size, (page - 1) * size])
        items = []
        for r in rows:
            item = dict(r)
            item["details"] = json.loads(r["details"]) if r["details"] else None
            if not is_manager():
                item.pop("ip", None)
            items.append(item)
        return jsonify(items=items, total=total, page=page, pages=max((total + size - 1) // size, 1))

    # ------------------------------------------------------------------ Benutzerverwaltung

    @app.get("/api/users")
    @roles_required("teamleiter", "admin")
    def list_users():
        return jsonify([public_user(u) for u in db.q("SELECT * FROM users ORDER BY active DESC, sort_order, display_name")])

    def user_values(data, existing=None):
        username = (data.get("username") or (existing["username"] if existing else "")).strip()
        if not username or len(username) > 64 or any(c in username for c in " \\/@\t"):
            raise ApiError("Ungültiger Benutzername (keine Leerzeichen, \\, / oder @).")
        display = (data.get("display_name") or "").strip()
        if not display:
            raise ApiError("Bitte einen Anzeigenamen angeben.")
        role = data.get("role", "mitarbeiter")
        if role not in ROLES:
            raise ApiError("Ungültige Rolle.")
        auth_type = data.get("auth_type", "local")
        if auth_type not in ("local", "ad"):
            raise ApiError("Ungültige Anmeldeart.")
        try:
            allowance = float(str(data.get("default_allowance", 30)).replace(",", "."))
            sort_order = int(data.get("sort_order") or 0)
        except ValueError:
            raise ApiError("Ungültige Zahl.")
        return {
            "username": username, "display_name": display[:80], "email": (data.get("email") or "").strip()[:120] or None,
            "role": role, "auth_type": auth_type, "active": 1 if data.get("active", True) else 0,
            "in_planner": 1 if data.get("in_planner", True) else 0, "sort_order": sort_order,
            "default_allowance": allowance,
        }

    USER_LABELS = {"username": "Benutzername", "display_name": "Name", "email": "E-Mail", "role": "Rolle",
                   "auth_type": "Anmeldung", "active": "Aktiv", "in_planner": "Im Planer", "sort_order": "Reihenfolge",
                   "default_allowance": "Jahresurlaub"}

    @app.post("/api/users")
    @roles_required("admin")
    def create_user():
        v = user_values(body())
        if db.q("SELECT 1 FROM users WHERE username = ?", (v["username"],), one=True):
            raise ApiError("Dieser Benutzername ist bereits vergeben.")
        temp_pw = None
        pw_hash = None
        if v["auth_type"] == "local":
            temp_pw = auth.random_password()
            pw_hash = auth.hash_password(temp_pw)
        cur = db.execute(
            "INSERT INTO users(username, display_name, email, auth_type, password_hash, role, active, must_change_pw,"
            " in_planner, sort_order, default_allowance, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (v["username"], v["display_name"], v["email"], v["auth_type"], pw_hash, v["role"], v["active"],
             1 if temp_pw else 0, v["in_planner"], v["sort_order"], v["default_allowance"], db.now()))
        db.audit("user_create", f"Benutzer {v['display_name']} ({v['username']}) angelegt – {ROLE_LABEL[v['role']]}",
                 "user", cur.lastrowid, target_user_id=cur.lastrowid,
                 details={"neu": {USER_LABELS[k]: v[k] for k in USER_LABELS}})
        db.get_db().commit()
        return jsonify(id=cur.lastrowid, temp_password=temp_pw)

    def active_admins_except(user_id):
        return db.q("SELECT COUNT(*) c FROM users WHERE role = 'admin' AND active = 1 AND id != ?", (user_id,), one=True)["c"]

    @app.put("/api/users/<int:user_id>")
    @roles_required("admin")
    def update_user(user_id):
        old = get_user(user_id)
        v = user_values(body(), existing=old)
        clash = db.q("SELECT id FROM users WHERE username = ? AND id != ?", (v["username"], user_id), one=True)
        if clash:
            raise ApiError("Dieser Benutzername ist bereits vergeben.")
        if old["role"] == "admin" and (v["role"] != "admin" or not v["active"]) and active_admins_except(user_id) == 0:
            raise ApiError("Es muss mindestens ein aktives Administrationskonto geben.")
        temp_pw = None
        pw_hash = old["password_hash"]
        must_change = old["must_change_pw"]
        if v["auth_type"] == "local" and not pw_hash:
            temp_pw = auth.random_password()
            pw_hash = auth.hash_password(temp_pw)
            must_change = 1
        if v["auth_type"] == "ad":
            pw_hash, must_change = None, 0
        db.execute(
            "UPDATE users SET username=?, display_name=?, email=?, auth_type=?, password_hash=?, role=?, active=?,"
            " must_change_pw=?, in_planner=?, sort_order=?, default_allowance=? WHERE id = ?",
            (v["username"], v["display_name"], v["email"], v["auth_type"], pw_hash, v["role"], v["active"], must_change,
             v["in_planner"], v["sort_order"], v["default_allowance"], user_id))
        before = {USER_LABELS[k]: old[k] for k in USER_LABELS}
        after = {USER_LABELS[k]: v[k] for k in USER_LABELS}
        changed = [k for k in before if before[k] != after[k]]
        if changed:
            db.audit("user_update", f"Benutzer {v['display_name']} geändert ({', '.join(changed)})", "user", user_id,
                     target_user_id=user_id, details={"vorher": before, "nachher": after})
        db.get_db().commit()
        return jsonify(ok=True, temp_password=temp_pw)

    @app.post("/api/users/<int:user_id>/reset_password")
    @roles_required("admin")
    def reset_password(user_id):
        u = get_user(user_id)
        if u["auth_type"] != "local":
            raise ApiError("AD-Konten haben kein lokales Passwort.")
        pw = auth.random_password()
        db.execute("UPDATE users SET password_hash = ?, must_change_pw = 1 WHERE id = ?", (auth.hash_password(pw), user_id))
        db.audit("user_password_reset", f"Passwort von {u['display_name']} zurückgesetzt", "user", user_id, target_user_id=user_id)
        db.get_db().commit()
        return jsonify(temp_password=pw)

    # ------------------------------------------------------------------ Eintragsarten

    TYPE_LABELS = {"name": "Name", "short": "Kürzel", "color": "Farbe", "count_mode": "Zählweise", "vacation": "Urlaubskonto",
                   "absent": "Abwesend", "restricted": "Nur Teamleitung", "approve_to": "Genehmigt zu", "duty": "Dienst",
                   "show_in_stats": "Statistik", "sort_order": "Reihenfolge", "active": "Aktiv"}

    def type_values(data, type_id=None):
        name = (data.get("name") or "").strip()
        short = (data.get("short") or "").strip()[:4]
        color = (data.get("color") or "").strip()
        if not name or not short:
            raise ApiError("Name und Kürzel sind Pflicht.")
        if not (len(color) == 7 and color.startswith("#")):
            raise ApiError("Ungültige Farbe.")
        if data.get("count_mode") not in ("workdays", "calendar", "weekend"):
            raise ApiError("Ungültige Zählweise.")
        if data.get("vacation", "") not in ("", "geplant", "genehmigt"):
            raise ApiError("Ungültiges Urlaubskonto.")
        approve_to = data.get("approve_to") or None
        if approve_to:
            approve_to = int(approve_to)
            if approve_to == type_id:
                raise ApiError("Eine Art kann nicht zu sich selbst genehmigt werden.")
            get_type(approve_to)
        return {"name": name[:60], "short": short, "color": color, "count_mode": data["count_mode"],
                "vacation": data.get("vacation", ""), "absent": int(bool(data.get("absent"))),
                "restricted": int(bool(data.get("restricted"))), "approve_to": approve_to,
                "duty": int(bool(data.get("duty"))), "show_in_stats": int(bool(data.get("show_in_stats", True))),
                "sort_order": int(data.get("sort_order") or 0), "active": int(bool(data.get("active", True)))}

    @app.get("/api/types")
    @login_required
    def list_types():
        types = all_types()
        usage = {r["type_id"]: r["c"] for r in db.q("SELECT type_id, COUNT(*) c FROM entries GROUP BY type_id")}
        for t in types:
            t["usage"] = usage.get(t["id"], 0)
        return jsonify(types)

    @app.post("/api/types")
    @roles_required("admin")
    def create_type():
        v = type_values(body())
        if db.q("SELECT 1 FROM entry_types WHERE name = ?", (v["name"],), one=True):
            raise ApiError("Eine Eintragsart mit diesem Namen gibt es schon.")
        cols = ", ".join(v.keys())
        cur = db.execute(f"INSERT INTO entry_types({cols}) VALUES({', '.join('?' * len(v))})", tuple(v.values()))
        db.audit("type_create", f"Eintragsart „{v['name']}“ angelegt", "type", cur.lastrowid,
                 details={"neu": {TYPE_LABELS[k]: v[k] for k in v}})
        db.get_db().commit()
        return jsonify(id=cur.lastrowid)

    @app.put("/api/types/<int:type_id>")
    @roles_required("admin")
    def update_type(type_id):
        old = get_type(type_id)
        v = type_values(body(), type_id)
        if db.q("SELECT 1 FROM entry_types WHERE name = ? AND id != ?", (v["name"], type_id), one=True):
            raise ApiError("Eine Eintragsart mit diesem Namen gibt es schon.")
        db.execute(f"UPDATE entry_types SET {', '.join(k + ' = ?' for k in v)} WHERE id = ?", tuple(v.values()) + (type_id,))
        before = {TYPE_LABELS[k]: old[k] for k in v}
        after = {TYPE_LABELS[k]: v[k] for k in v}
        changed = [k for k in before if before[k] != after[k]]
        if changed:
            db.audit("type_update", f"Eintragsart „{v['name']}“ geändert ({', '.join(changed)})", "type", type_id,
                     details={"vorher": before, "nachher": after})
        db.get_db().commit()
        return jsonify(ok=True)

    @app.delete("/api/types/<int:type_id>")
    @roles_required("admin")
    def delete_type(type_id):
        t = get_type(type_id)
        if db.q("SELECT 1 FROM entries WHERE type_id = ? LIMIT 1", (type_id,), one=True):
            raise ApiError("Diese Art wird noch verwendet. Bitte stattdessen deaktivieren.", 409)
        db.execute("UPDATE entry_types SET approve_to = NULL WHERE approve_to = ?", (type_id,))
        db.execute("DELETE FROM entry_types WHERE id = ?", (type_id,))
        db.audit("type_delete", f"Eintragsart „{t['name']}“ gelöscht", "type", type_id)
        db.get_db().commit()
        return jsonify(ok=True)

    # ------------------------------------------------------------------ Kalender & Import

    @app.get("/api/calendars")
    @roles_required("admin")
    def list_calendars():
        rows = db.q("SELECT c.*, COUNT(e.id) AS events, MIN(e.start_date) AS first, MAX(e.end_date) AS last"
                    " FROM calendars c LEFT JOIN calendar_events e ON e.calendar_id = c.id GROUP BY c.id ORDER BY c.kind, c.name")
        return jsonify([dict(r) for r in rows])

    @app.get("/api/calendars/<int:cal_id>/events")
    @roles_required("admin")
    def calendar_events(cal_id):
        rows = db.q("SELECT * FROM calendar_events WHERE calendar_id = ? ORDER BY start_date", (cal_id,))
        return jsonify([dict(r) for r in rows])

    def calendar_values(data):
        name = (data.get("name") or "").strip()[:80]
        kind = data.get("kind", "sonstig")
        color = (data.get("color") or "#f4a261").strip()
        if not name:
            raise ApiError("Bitte einen Namen für den Kalender angeben.")
        if kind not in ("feiertag", "ferien", "sonstig"):
            raise ApiError("Ungültige Kalenderart.")
        if not (len(color) == 7 and color.startswith("#")):
            raise ApiError("Ungültige Farbe.")
        return name, kind, color

    @app.post("/api/calendars")
    @roles_required("admin")
    def create_calendar():
        name, kind, color = calendar_values(body())
        if db.q("SELECT 1 FROM calendars WHERE name = ?", (name,), one=True):
            raise ApiError("Ein Kalender mit diesem Namen existiert bereits.")
        cal_id = db.execute("INSERT INTO calendars(name, kind, color, visible, source, created_at) VALUES(?,?,?,1,'Manuell',?)",
                            (name, kind, color, db.now())).lastrowid
        db.audit("calendar_create", f"Kalender „{name}“ angelegt", "calendar", cal_id,
                 details={"neu": {"Name": name, "Art": kind, "Farbe": color}})
        db.get_db().commit()
        return jsonify(id=cal_id)

    # ---- einzelne Termine (Teamleitung und Administration)

    def event_values(data):
        title = (data.get("title") or "").strip()[:200]
        if not title:
            raise ApiError("Bitte eine Bezeichnung angeben.")
        try:
            start = logic.d(data.get("start_date"))
            end = logic.d(data.get("end_date") or data.get("start_date"))
        except (TypeError, ValueError):
            raise ApiError("Bitte Beginn und Ende angeben.")
        if end < start:
            raise ApiError("Das Ende liegt vor dem Beginn.")
        if (end - start).days > 366:
            raise ApiError("Ein Termin darf höchstens ein Jahr umfassen.")
        return title, start.isoformat(), end.isoformat()

    def get_calendar(cal_id):
        cal = db.q("SELECT * FROM calendars WHERE id = ?", (cal_id,), one=True)
        if not cal:
            raise ApiError("Kalender nicht gefunden.", 404)
        return cal

    def event_snapshot(cal, title, start, end):
        return {"Kalender": cal["name"], "Bezeichnung": title, "Von": fmt(start), "Bis": fmt(end)}

    @app.get("/api/calendar-list")
    @roles_required("teamleiter", "admin")
    def calendar_list():
        return jsonify([dict(r) for r in db.q("SELECT id, name, kind, color, visible FROM calendars ORDER BY kind, name")])

    @app.post("/api/calendars/<int:cal_id>/events")
    @roles_required("teamleiter", "admin")
    def create_event(cal_id):
        cal = get_calendar(cal_id)
        title, start, end = event_values(body())
        ev_id = db.execute("INSERT INTO calendar_events(calendar_id, start_date, end_date, title) VALUES(?,?,?,?)",
                           (cal_id, start, end, title)).lastrowid
        db.audit("event_create", f"Termin „{title}“ in „{cal['name']}“ eingetragen: {span_text(start, end)}", "event", ev_id,
                 details={"neu": event_snapshot(cal, title, start, end)})
        db.get_db().commit()
        return jsonify(id=ev_id)

    @app.put("/api/events/<int:ev_id>")
    @roles_required("teamleiter", "admin")
    def update_event(ev_id):
        old = db.q("SELECT * FROM calendar_events WHERE id = ?", (ev_id,), one=True)
        if not old:
            raise ApiError("Termin nicht gefunden.", 404)
        data = body()
        cal = get_calendar(int(data.get("calendar_id") or old["calendar_id"]))
        title, start, end = event_values(data)
        db.execute("UPDATE calendar_events SET calendar_id = ?, start_date = ?, end_date = ?, title = ? WHERE id = ?",
                   (cal["id"], start, end, title, ev_id))
        before = event_snapshot(get_calendar(old["calendar_id"]), old["title"], old["start_date"], old["end_date"])
        after = event_snapshot(cal, title, start, end)
        if before != after:
            db.audit("event_update", f"Termin „{title}“ in „{cal['name']}“ geändert: {span_text(start, end)}", "event", ev_id,
                     details={"vorher": before, "nachher": after})
        db.get_db().commit()
        return jsonify(ok=True)

    @app.delete("/api/events/<int:ev_id>")
    @roles_required("teamleiter", "admin")
    def delete_event(ev_id):
        old = db.q("SELECT * FROM calendar_events WHERE id = ?", (ev_id,), one=True)
        if not old:
            raise ApiError("Termin nicht gefunden.", 404)
        cal = get_calendar(old["calendar_id"])
        db.execute("DELETE FROM calendar_events WHERE id = ?", (ev_id,))
        db.audit("event_delete", f"Termin „{old['title']}“ aus „{cal['name']}“ gelöscht: {span_text(old['start_date'], old['end_date'])}",
                 "event", ev_id, details={"vorher": event_snapshot(cal, old["title"], old["start_date"], old["end_date"])})
        db.get_db().commit()
        return jsonify(ok=True)

    @app.put("/api/calendars/<int:cal_id>")
    @roles_required("admin")
    def update_calendar(cal_id):
        old = db.q("SELECT * FROM calendars WHERE id = ?", (cal_id,), one=True)
        if not old:
            raise ApiError("Kalender nicht gefunden.", 404)
        data = body()
        name, kind, color = calendar_values({**dict(old), **data})
        visible = int(bool(data.get("visible", old["visible"])))
        if db.q("SELECT 1 FROM calendars WHERE name = ? AND id != ?", (name, cal_id), one=True):
            raise ApiError("Ein Kalender mit diesem Namen existiert bereits.")
        db.execute("UPDATE calendars SET name = ?, kind = ?, color = ?, visible = ? WHERE id = ?", (name, kind, color, visible, cal_id))
        db.audit("calendar_update", f"Kalender „{name}“ geändert" + ("" if visible else " (ausgeblendet)"), "calendar", cal_id,
                 details={"vorher": {"Name": old["name"], "Art": old["kind"], "Farbe": old["color"], "Aktiv": old["visible"]},
                          "nachher": {"Name": name, "Art": kind, "Farbe": color, "Aktiv": visible}})
        db.get_db().commit()
        return jsonify(ok=True)

    @app.delete("/api/calendars/<int:cal_id>")
    @roles_required("admin")
    def delete_calendar(cal_id):
        old = db.q("SELECT * FROM calendars WHERE id = ?", (cal_id,), one=True)
        if not old:
            raise ApiError("Kalender nicht gefunden.", 404)
        n = db.q("SELECT COUNT(*) c FROM calendar_events WHERE calendar_id = ?", (cal_id,), one=True)["c"]
        db.execute("DELETE FROM calendars WHERE id = ?", (cal_id,))
        db.audit("calendar_delete", f"Kalender „{old['name']}“ mit {n} Terminen gelöscht", "calendar", cal_id)
        db.get_db().commit()
        return jsonify(ok=True)

    @app.post("/api/calendars/import")
    @roles_required("admin")
    def import_calendar():
        if request.headers.get("X-Requested-With") != "urlaubsplaner":
            raise ApiError("Sicherheitsprüfung fehlgeschlagen.", 403)
        file = request.files.get("file")
        if not file or not file.filename:
            raise ApiError("Bitte eine Datei auswählen.")
        events, warnings = kalender.parse_file(file.filename, file.read())
        if not events:
            raise ApiError("In der Datei wurden keine Termine gefunden." + (" " + "; ".join(warnings[:3]) if warnings else ""))
        target = request.form.get("target", "new")
        con = db.get_db()
        if target == "new":
            name, kind, color = calendar_values(request.form)
            if db.q("SELECT 1 FROM calendars WHERE name = ?", (name,), one=True):
                raise ApiError("Ein Kalender mit diesem Namen existiert bereits – bitte als Ziel auswählen.")
            cal_id = db.execute("INSERT INTO calendars(name, kind, color, visible, source, created_at) VALUES(?,?,?,1,?,?)",
                                (name, kind, color, file.filename, db.now())).lastrowid
        else:
            cal = db.q("SELECT * FROM calendars WHERE id = ?", (int(target),), one=True)
            if not cal:
                raise ApiError("Zielkalender nicht gefunden.")
            cal_id, name = cal["id"], cal["name"]
            if request.form.get("replace") == "1":
                db.execute("DELETE FROM calendar_events WHERE calendar_id = ?", (cal_id,))
        added = skipped = 0
        for ev in events:
            exists = con.execute("SELECT 1 FROM calendar_events WHERE calendar_id = ? AND start_date = ? AND end_date = ? AND title = ?",
                                 (cal_id, ev["start"].isoformat(), ev["end"].isoformat(), ev["title"])).fetchone()
            if exists:
                skipped += 1
                continue
            con.execute("INSERT INTO calendar_events(calendar_id, start_date, end_date, title, uid) VALUES(?,?,?,?,?)",
                        (cal_id, ev["start"].isoformat(), ev["end"].isoformat(), ev["title"][:200], ev["uid"]))
            added += 1
        db.audit("calendar_import", f"„{file.filename}“ in Kalender „{name}“ importiert: {added} neu, {skipped} doppelt",
                 "calendar", cal_id, details={"Datei": file.filename, "Neu": added, "Doppelt": skipped, "Hinweise": warnings[:20]})
        con.commit()
        return jsonify(calendar_id=cal_id, added=added, skipped=skipped, warnings=warnings[:20])

    @app.post("/api/calendars/holidays")
    @roles_required("admin")
    def holidays():
        data = body()
        state = data.get("state")
        if state not in kalender.STATES:
            raise ApiError("Bitte ein Bundesland wählen.")
        y1, y2 = int(data.get("year_from")), int(data.get("year_to"))
        if y2 < y1 or y2 - y1 > 20 or y1 < 1990:
            raise ApiError("Ungültiger Jahresbereich (max. 20 Jahre).")
        cal_id, added = generate_holidays(db.get_db(), state, y1, y2, actor=g.user)
        db.get_db().commit()
        return jsonify(calendar_id=cal_id, added=added)

    # ------------------------------------------------------------------ Einstellungen

    @app.get("/api/settings")
    @login_required
    def get_settings():
        return jsonify(db.get_settings())

    @app.put("/api/settings")
    @roles_required("admin")
    def put_settings():
        data = body()
        old = db.get_settings()
        new = dict(old)
        if "app_title" in data:
            new["app_title"] = (data["app_title"] or "Urlaubsplanung").strip()[:60]
        if "min_staff" in data:
            try:
                new["min_staff"] = str(max(0, int(data["min_staff"] or 0)))
            except ValueError:
                raise ApiError("Mindestbesetzung muss eine Zahl sein.")
        if "max_weekends_quarter" in data:
            try:
                new["max_weekends_quarter"] = str(max(0, int(data["max_weekends_quarter"] or 0)))
            except ValueError:
                raise ApiError("Die Grenze für Wochenenddienste muss eine Zahl sein.")
        if "state" in data:
            if data["state"] not in kalender.STATES:
                raise ApiError("Ungültiges Bundesland.")
            new["state"] = data["state"]
        changed = {k: (old.get(k), new[k]) for k in new if old.get(k) != new[k]}
        for k, (_, value) in changed.items():
            db.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (k, value))
        if changed:
            db.audit("settings_update", "Einstellungen geändert: " + ", ".join(f"{k} {a} → {b}" for k, (a, b) in changed.items()),
                     "settings", None, details={"vorher": {k: a for k, (a, _) in changed.items()},
                                                "nachher": {k: b for k, (_, b) in changed.items()}})
        db.get_db().commit()
        return jsonify(new)


# =========================================================================== Demo-Daten

def seed_demo(con):
    today = dt.date.today()
    if con.execute("SELECT COUNT(*) FROM users WHERE username LIKE 'demo.%'").fetchone()[0]:
        print("Demo-Daten sind bereits vorhanden.")
        return
    pw_hash = auth.hash_password("Demo-2026!")
    team = [
        ("demo.becker", "Anna Becker", "teamleiter", 10),
        ("demo.weber", "Jonas Weber", "mitarbeiter", 20),
        ("demo.schmidt", "Lisa Schmidt", "mitarbeiter", 30),
        ("demo.yilmaz", "Mehmet Yilmaz", "mitarbeiter", 40),
        ("demo.klein", "Sarah Klein", "mitarbeiter", 50),
        ("demo.hofmann", "Tim Hofmann (Azubi)", "mitarbeiter", 60),
    ]
    ids = {}
    for username, name, role, order in team:
        ids[username] = con.execute(
            "INSERT INTO users(username, display_name, auth_type, password_hash, role, sort_order, default_allowance, created_at)"
            " VALUES(?,?,'local',?,?,?,?,?)",
            (username, name, pw_hash, role, order, 28 if "Azubi" in name else 30, db.now())).lastrowid
    types = {r["name"]: r["id"] for r in con.execute("SELECT id, name FROM entry_types")}
    actor = {"id": ids["demo.becker"], "display_name": "Anna Becker"}
    month0 = today.replace(day=1)

    def day(offset):
        return month0 + dt.timedelta(days=offset)

    def monday_on_or_after(x):
        return x + dt.timedelta(days=(7 - x.weekday()) % 7)

    def add(user, tname, start, end, note="", half=0):
        con.execute("INSERT INTO entries(user_id, type_id, start_date, end_date, half_day, note, created_by, created_at, approved_by, approved_at)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (ids[user], types[tname], start.isoformat(), end.isoformat(), half, note, actor["id"], db.now(),
                     actor["id"] if tname == "Urlaub genehmigt" else None, db.now() if tname == "Urlaub genehmigt" else None))

    add("demo.weber", "Urlaub genehmigt", day(2), day(8))
    add("demo.schmidt", "Urlaub genehmigt", day(22), day(34))
    add("demo.yilmaz", "Urlaub geplant", day(36), day(40), "Skiurlaub")
    add("demo.klein", "Urlaub geplant", day(23), day(27))
    add("demo.klein", "Schulung", day(13), day(14), "SQL Server 2025 Workshop")
    add("demo.becker", "Urlaub genehmigt", day(28), day(33))
    add("demo.weber", "Zeitausgleich", day(16), day(16), half=1)
    add("demo.yilmaz", "Nicht verfügbar", day(9), day(9), "Arzttermin")
    add("demo.becker", "Fusion", day(37), day(39), "Datenmigration Fusion")
    # Rufbereitschaft im Wochenwechsel
    rota = ["demo.yilmaz", "demo.klein", "demo.becker", "demo.weber", "demo.yilmaz", "demo.klein", "demo.weber", "demo.becker"]
    start = monday_on_or_after(day(-7))
    for i, who in enumerate(rota):
        s = start + dt.timedelta(days=7 * i)
        add(who, "Rufbereitschaft", s, s + dt.timedelta(days=6))
    # Wochenendeinsätze (Migrationen)
    sat = monday_on_or_after(day(0)) + dt.timedelta(days=5)
    add("demo.yilmaz", "Wochenendeinsatz", sat, sat + dt.timedelta(days=1), "Migration SQL-Cluster")
    add("demo.weber", "Wochenendeinsatz", sat + dt.timedelta(days=21), sat + dt.timedelta(days=21), "Patchwochenende")
    add("demo.klein", "Betriebsdienst", sat + dt.timedelta(days=14), sat + dt.timedelta(days=15))
    # Berufsschule jeden Dienstag
    tue = monday_on_or_after(day(-7)) + dt.timedelta(days=1)
    for i in range(9):
        add("demo.hofmann", "Berufsschule", tue + dt.timedelta(days=7 * i), tue + dt.timedelta(days=7 * i))
    # Beispiel-Projektkalender
    cal = con.execute("INSERT INTO calendars(name, kind, color, visible, source, created_at) VALUES('Projekttermine (Demo)', 'sonstig', '#f4a261', 1, 'Demo', ?)",
                      (db.now(),)).lastrowid
    con.execute("INSERT INTO calendar_events(calendar_id, start_date, end_date, title) VALUES(?,?,?,?)",
                (cal, day(14).isoformat(), day(24).isoformat(), "Change-Freeze (Demo)"))
    con.execute("INSERT INTO calendar_events(calendar_id, start_date, end_date, title) VALUES(?,?,?,?)",
                (cal, day(37).isoformat(), day(39).isoformat(), "Fusion Go-Live (Demo)"))
    con.execute("UPDATE settings SET value = '4' WHERE key = 'min_staff'")
    db.audit("demo", "Demo-Team mit Beispieleinträgen angelegt", actor={"id": None, "display_name": "System"}, con=con)
    con.commit()
    print("Demo-Team angelegt. Anmeldung z. B. mit 'demo.becker' (Teamleitung) oder 'demo.weber' – Passwort: Demo-2026!")


# =========================================================================== Start

def main():
    parser = argparse.ArgumentParser(description=f"Urlaubsplanung {__version__}")
    parser.add_argument("--demo", action="store_true", help="Demo-Team mit Beispieleinträgen anlegen")
    parser.add_argument("--reset-admin", action="store_true", help="Neues Startpasswort für 'admin' setzen")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--backup", metavar="ZIEL",
                        help="Datenbank sichern und beenden. ZIEL = .db-Datei oder Ordner (dann mit Zeitstempel)")
    parser.add_argument("--keep", type=int, default=0, metavar="N",
                        help="mit --backup in einen Ordner: nur die neuesten N Sicherungen behalten")
    parser.add_argument("--init", action="store_true", help="Datenbank und Admin-Konto anlegen und beenden")
    parser.add_argument("--version", action="version", version=f"Urlaubsplanung {__version__}")
    args = parser.parse_args()

    app = create_app()
    if args.backup:
        target = backup_database(args.backup, args.keep)
        print(f"Sicherung geschrieben: {target}")
        return 0
    if args.init and not (args.demo or args.reset_admin):
        print(f"Datenbank bereit: {db.DB_PATH}")
        return 0
    if args.demo or args.reset_admin:
        with app.app_context():
            con = db.connect()
            if args.demo:
                seed_demo(con)
            if args.reset_admin:
                pw = auth.random_password()
                con.execute("UPDATE users SET password_hash = ?, must_change_pw = 1, active = 1, auth_type = 'local', role = 'admin'"
                            " WHERE username = 'admin'", (auth.hash_password(pw),))
                db.audit("user_password_reset", "Passwort von 'admin' über die Kommandozeile zurückgesetzt",
                         actor={"id": None, "display_name": "Kommandozeile"}, con=con)
                con.commit()
                print(f"Neues Startpasswort für 'admin': {pw}")
            con.close()
        if args.init:
            return 0

    host = args.host or CFG.get("app", "host")
    port = args.port or CFG.getint("app", "port")
    print(f"Urlaubsplanung {__version__} läuft auf http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}  (Beenden mit Strg+C)")
    try:
        from waitress import serve
    except ImportError:
        app.run(host=host, port=port)
        return
    if host in ("127.0.0.1", "localhost") and ipv6_loopback_available():
        # IPv4 und IPv6 – manche Browser (z. B. Safari) versuchen "localhost" zuerst über ::1
        serve(app, listen=f"127.0.0.1:{port} [::1]:{port}", threads=8)
    else:
        serve(app, host="127.0.0.1" if host == "localhost" else host, port=port, threads=8)


def backup_database(target, keep=0):
    """Konsistente Kopie der SQLite-Datenbank (auch bei laufender Anwendung).

    target: Pfad einer .db-Datei oder eines Ordners. Bei einem Ordner wird
    urlaubsplaner-JJJJMMTT-HHMMSS.db angelegt und mit keep > 0 auf die neuesten
    keep Sicherungen aufgeräumt.
    """
    import glob
    import sqlite3
    target = os.path.abspath(target)
    is_dir = os.path.isdir(target) or not target.lower().endswith(".db")
    if is_dir:
        os.makedirs(target, exist_ok=True)
        folder = target
        target = os.path.join(folder, f"urlaubsplaner-{dt.datetime.now():%Y%m%d-%H%M%S}.db")
    else:
        os.makedirs(os.path.dirname(target), exist_ok=True)
    src = db.connect()
    dst = sqlite3.connect(target)
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    if is_dir and keep > 0:
        old = sorted(glob.glob(os.path.join(folder, "urlaubsplaner-*.db")))[:-keep]
        for path in old:
            os.remove(path)
    return target


def ipv6_loopback_available():
    import socket
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as s:
            s.bind(("::1", 0))
        return True
    except OSError:
        return False


if __name__ == "__main__":
    sys.exit(main())
