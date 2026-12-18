"""Ende-zu-Ende-Tests über die HTTP-API: Anmeldung, Rechte, Genehmigung, Protokoll, Statistik.

Alle Datumswerte liegen im Jahr 2030, damit die (vom heutigen Datum abhängigen) Demo-Daten
die erwarteten Zahlen nicht beeinflussen.
"""
import io
import os
import sqlite3

import pytest

from conftest import H, login


def entry(client, user_id, type_id, start, end=None, **extra):
    payload = {"user_id": user_id, "type_id": type_id, "start_date": start, "end_date": end or start, **extra}
    return client.post("/api/entries", json=payload, headers=H)


def row_for(stats, user_id):
    return next(r for r in stats["rows"] if r["user_id"] == user_id)


# --------------------------------------------------------------------------- Anmeldung & Sicherheit

def test_falsches_passwort_wird_abgelehnt(ctx):
    c = ctx.app.test_client()
    assert login(c, "demo.weber", "falsch").startswith("/login?e")
    assert c.get("/api/bootstrap").status_code == 401


def test_admin_muss_startpasswort_aendern(ctx):
    c = ctx.app.test_client()
    assert login(c, "admin", ctx.admin_start_pw) == "/"
    r = c.get("/api/calendar?from=2030-01-01&to=2030-01-31")
    assert r.status_code == 403 and r.json.get("must_change_pw")
    assert c.post("/api/me/password", json={"old": ctx.admin_start_pw, "new": "kurz"}, headers=H).status_code == 400
    assert c.post("/api/me/password", json={"old": ctx.admin_start_pw, "new": "Neues-Admin-2030"}, headers=H).status_code == 200
    assert not os.path.exists(os.path.join(ctx.home, "data", "admin-startpasswort.txt"))


def test_csrf_header_ist_pflicht(ctx):
    assert ctx.tl.post("/api/entries", json={}).status_code == 403


def test_sperre_nach_fehlversuchen(ctx):
    c = ctx.app.test_client()
    for _ in range(5):
        login(c, "demo.klein", "falsch")
    assert "Fehlversuche" in login(c, "demo.klein", "Demo-2026!")


def test_deaktivierter_benutzer_wird_abgemeldet(ctx):
    emp = ctx.emp
    me = ctx.users["demo.weber"]
    r = ctx.admin.put(f"/api/users/{me}", json={"username": "demo.weber", "display_name": "Jonas Weber", "role": "mitarbeiter",
                                                "auth_type": "local", "active": False, "in_planner": True,
                                                "default_allowance": 30}, headers=H)
    assert r.status_code == 200
    assert emp.get("/api/bootstrap").status_code == 401


# --------------------------------------------------------------------------- Einträge & Rechte

def test_mitarbeiter_rechte(ctx):
    t, u = ctx.types, ctx.users
    me = u["demo.weber"]
    assert entry(ctx.emp, me, t["Urlaub geplant"], "2030-03-04", "2030-03-08").status_code == 200
    assert entry(ctx.emp, me, t["Urlaub genehmigt"], "2030-04-01").status_code == 403
    assert entry(ctx.emp, u["demo.klein"], t["Urlaub geplant"], "2030-04-01").status_code == 403
    assert entry(ctx.emp, me, t["Rufbereitschaft"], "2030-04-01").status_code == 403
    assert ctx.emp.get("/api/users").status_code == 403
    assert ctx.emp.get("/api/requests").status_code == 403


@pytest.mark.parametrize("payload, fehler", [
    ({"start_date": "2030-04-02", "end_date": "2030-04-01"}, "Ende"),
    ({"start_date": "2030-04-01", "end_date": "2030-04-02", "half_day": True}, "halber Tag"),
])
def test_eintrag_validierung(ctx, payload, fehler):
    me = ctx.users["demo.weber"]
    r = ctx.emp.post("/api/entries", json={"user_id": me, "type_id": ctx.types["Schulung"], **payload}, headers=H)
    assert r.status_code == 400 and fehler in r.json["error"]


def test_genehmigung_und_ablehnung(ctx):
    t, u = ctx.types, ctx.users
    me = u["demo.weber"]
    eid = entry(ctx.emp, me, t["Urlaub geplant"], "2030-03-04", "2030-03-08").json["id"]
    r = ctx.emp.put(f"/api/entries/{eid}", json={"user_id": me, "type_id": t["Urlaub geplant"],
                                                 "start_date": "2030-03-04", "end_date": "2030-03-07"}, headers=H)
    assert r.status_code == 200
    assert ctx.emp.post(f"/api/entries/{eid}/approve", json={}, headers=H).status_code == 403
    assert any(i["id"] == eid for i in ctx.tl.get("/api/requests").json["items"])
    assert ctx.tl.post(f"/api/entries/{eid}/approve", json={}, headers=H).status_code == 200
    assert ctx.emp.delete(f"/api/entries/{eid}", headers=H).status_code == 403  # genehmigt = gesperrt

    other = entry(ctx.emp, me, t["Urlaub geplant"], "2030-05-06").json["id"]
    assert ctx.tl.post(f"/api/entries/{other}/reject", json={"reason": "Besetzung"}, headers=H).status_code == 200
    actions = {i["action"] for i in ctx.admin.get("/api/audit").json["items"]}
    assert {"entry_create", "entry_update", "entry_approve", "entry_reject"} <= actions


def test_arbeitstage_ueber_ostern(ctx):
    # 2030: Karfreitag 19.04., Ostermontag 22.04. (Feiertage Hessen werden beim Start erzeugt)
    ctx.admin.post("/api/calendars/holidays", json={"state": "HE", "year_from": 2030, "year_to": 2030}, headers=H)
    r = ctx.emp.get(f"/api/count?type_id={ctx.types['Urlaub geplant']}&start=2030-04-15&end=2030-04-26")
    assert r.json["days"] == 8.0


def test_mindestbesetzung_warnung(ctx):
    t, u = ctx.types, ctx.users
    for name in ("demo.klein", "demo.yilmaz"):
        assert entry(ctx.tl, u[name], t["Urlaub genehmigt"], "2030-06-04").status_code == 200
    r = entry(ctx.tl, u["demo.schmidt"], t["Urlaub geplant"], "2030-06-04")
    assert any("Mindestbesetzung" in w for w in r.json["warnings"])


# --------------------------------------------------------------------------- Protokoll

def test_protokoll_vorher_nachher_und_unveraenderlich(ctx):
    t, me = ctx.types, ctx.users["demo.weber"]
    eid = entry(ctx.emp, me, t["Schulung"], "2030-02-11", "2030-02-12").json["id"]
    ctx.emp.put(f"/api/entries/{eid}", json={"user_id": me, "type_id": t["Schulung"],
                                             "start_date": "2030-02-11", "end_date": "2030-02-13"}, headers=H)
    upd = next(i for i in ctx.admin.get("/api/audit?action=entry_update").json["items"])
    assert upd["details"]["vorher"]["Bis"] == "12.02.2030" and upd["details"]["nachher"]["Bis"] == "13.02.2030"
    own = ctx.emp.get("/api/audit").json["items"]
    assert own and all(i["actor_id"] == me or i["target_user_id"] == me for i in own)

    con = sqlite3.connect(os.path.join(ctx.home, "data", "urlaubsplaner.db"))
    try:
        with pytest.raises(sqlite3.DatabaseError, match="unveränderlich"):
            con.execute("DELETE FROM audit_log")
    finally:
        con.rollback()
        con.close()


# --------------------------------------------------------------------------- Statistik

def test_statistik_urlaub_nur_fuer_teamleitung(ctx):
    t, me = ctx.types, ctx.users["demo.weber"]
    eid = entry(ctx.emp, me, t["Urlaub geplant"], "2030-03-04", "2030-03-07").json["id"]
    ctx.tl.post(f"/api/entries/{eid}/approve", json={}, headers=H)
    ctx.tl.put("/api/allowances", json={"year": 2030, "items": [{"user_id": me, "days": 31, "carryover": 2.5}]}, headers=H)

    own = ctx.emp.get("/api/stats?year=2030").json
    assert len(own["rows"]) == 1 and not own["show_vacation"] and "vac_rest" not in own["rows"][0]
    csv_text = ctx.emp.get("/api/stats.csv?year=2030").data.decode("utf-8-sig")
    assert "Resturlaub" not in csv_text

    row = row_for(ctx.tl.get("/api/stats?year=2030").json, me)
    assert row["vac_approved"] == 4 and row["vac_rest"] == 31 + 2.5 - 4
    assert "Resturlaub" in ctx.tl.get("/api/stats.csv?year=2030").data.decode("utf-8-sig")


def test_wochenenden_einmal_zaehlen_und_quartalsgrenze(ctx):
    t, sid = ctx.types, ctx.users["demo.schmidt"]
    entry(ctx.tl, sid, t["Wochenendeinsatz"], "2030-04-06", "2030-04-07")   # Sa+So
    entry(ctx.tl, sid, t["Rufbereitschaft"], "2030-04-06")                   # gleiches WE
    row = row_for(ctx.tl.get("/api/stats?year=2030").json, sid)
    assert row["duty_weekends_q"] == [0, 1, 0, 0]

    for sat in ("2030-04-13", "2030-04-20", "2030-04-27"):
        r = entry(ctx.tl, sid, t["Wochenendeinsatz"], sat)
    assert not any("Wochenenddienste" in w for w in r.json["warnings"])
    r = entry(ctx.tl, sid, t["Rufbereitschaft"], "2030-05-06", "2030-05-12")  # Woche inkl. WE
    assert any("5 Wochenenddienste in Q2/2030" in w for w in r.json["warnings"])
    row = row_for(ctx.tl.get("/api/stats?year=2030").json, sid)
    assert row["duty_weekend_warn"] == [2] and row["duty_weekends"] == 5

    assert ctx.admin.put("/api/settings", json={"max_weekends_quarter": 6}, headers=H).status_code == 200
    assert row_for(ctx.tl.get("/api/stats?year=2030").json, sid)["duty_weekend_warn"] == []


# --------------------------------------------------------------------------- Verwaltung

def test_benutzer_und_admin_schutz(ctx):
    r = ctx.admin.post("/api/users", json={"username": "neu.user", "display_name": "Neu User", "auth_type": "local"}, headers=H)
    assert r.status_code == 200 and r.json["temp_password"]
    admin = next(u for u in ctx.admin.get("/api/users").json if u["username"] == "admin")
    assert ctx.admin.put(f"/api/users/{admin['id']}", json={**admin, "role": "mitarbeiter"}, headers=H).status_code == 400
    assert ctx.tl.post("/api/users", json={"username": "x", "display_name": "x"}, headers=H).status_code == 403


def test_eintragsarten(ctx):
    r = ctx.admin.post("/api/types", json={"name": "Homeoffice", "short": "HO", "color": "#123456",
                                           "count_mode": "workdays", "vacation": "", "absent": False}, headers=H)
    assert r.status_code == 200
    assert ctx.admin.delete(f"/api/types/{ctx.types['Berufsschule']}", headers=H).status_code == 409  # in Benutzung


def test_kalender_import_ics_und_csv(ctx):
    ics = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:a1\r\nDTSTART;VALUE=DATE:20300325\r\n"
           "DTEND;VALUE=DATE:20300406\r\nSUMMARY:Osterferien\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nUID:a2\r\n"
           "DTSTART;VALUE=DATE:20300701\r\nDTEND;VALUE=DATE:20300810\r\nSUMMARY:Sommer\r\n ferien\r\nEND:VEVENT\r\n"
           "END:VCALENDAR\r\n")
    form = {"file": (io.BytesIO(ics.encode()), "ferien.ics"), "target": "new", "name": "Schulferien",
            "kind": "ferien", "color": "#f4a261"}
    r = ctx.admin.post("/api/calendars/import", data=form, headers=H, content_type="multipart/form-data")
    assert r.status_code == 200 and r.json["added"] == 2
    events = ctx.admin.get(f"/api/calendars/{r.json['calendar_id']}/events").json
    assert {e["title"] for e in events} == {"Osterferien", "Sommerferien"}
    assert next(e for e in events if e["title"] == "Osterferien")["end_date"] == "2030-04-05"

    again = ctx.admin.post("/api/calendars/import", headers=H, content_type="multipart/form-data",
                           data={"file": (io.BytesIO(ics.encode()), "ferien.ics"), "target": str(r.json["calendar_id"])})
    assert again.json["added"] == 0 and again.json["skipped"] == 2

    csv_data = "Beginn;Ende;Bezeichnung\n23.12.2030;31.12.2030;Betriebsruhe\n".encode("cp1252")
    r = ctx.admin.post("/api/calendars/import", headers=H, content_type="multipart/form-data",
                       data={"file": (io.BytesIO(csv_data), "x.csv"), "target": "new", "name": "Betrieb",
                             "kind": "sonstig", "color": "#7aa6c2"})
    assert r.status_code == 200 and r.json["added"] == 1


def test_eigene_kalender_und_termine(ctx):
    r = ctx.admin.post("/api/calendars", json={"name": "Projekttermine", "kind": "sonstig", "color": "#7aa6c2"}, headers=H)
    assert r.status_code == 200
    cal = r.json["id"]
    assert ctx.tl.post("/api/calendars", json={"name": "X", "kind": "sonstig", "color": "#7aa6c2"}, headers=H).status_code == 403
    ev = ctx.tl.post(f"/api/calendars/{cal}/events", json={"title": "Go-Live", "start_date": "2030-02-11",
                                                           "end_date": "2030-02-13"}, headers=H).json["id"]
    assert ctx.emp.post(f"/api/calendars/{cal}/events", json={"title": "x", "start_date": "2030-02-11"}, headers=H).status_code == 403
    ctx.tl.put(f"/api/events/{ev}", json={"calendar_id": cal, "title": "Go-Live Fusion", "start_date": "2030-02-12",
                                          "end_date": "2030-02-13"}, headers=H)
    view = ctx.emp.get("/api/calendar?from=2030-02-01&to=2030-02-28").json
    assert any(e["id"] == ev and e["title"] == "Go-Live Fusion" for e in view["events"])
    assert ctx.tl.delete(f"/api/events/{ev}", headers=H).status_code == 200
    actions = {i["action"] for i in ctx.admin.get("/api/audit?action=event_").json["items"]}
    assert actions == {"event_create", "event_update", "event_delete"}


def test_version_in_bootstrap(ctx):
    from version import __version__
    assert ctx.emp.get("/api/bootstrap").json["version"] == __version__
