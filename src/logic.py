"""Tageszählung, Besetzung und Statistik."""
import datetime as dt

ONE_DAY = dt.timedelta(days=1)


def d(value) -> dt.date:
    return value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value))


def daterange(start, end):
    cur = d(start)
    end = d(end)
    while cur <= end:
        yield cur
        cur += ONE_DAY


def holiday_dates(con, start, end):
    """Alle Tage aus aktiven Feiertagskalendern im Zeitraum, als dict datum -> Bezeichnung."""
    rows = con.execute(
        "SELECT e.start_date, e.end_date, e.title FROM calendar_events e JOIN calendars c ON c.id = e.calendar_id"
        " WHERE c.kind = 'feiertag' AND c.visible = 1 AND e.end_date >= ? AND e.start_date <= ?",
        (d(start).isoformat(), d(end).isoformat()),
    ).fetchall()
    result = {}
    for r in rows:
        for day in daterange(max(d(r["start_date"]), d(start)), min(d(r["end_date"]), d(end))):
            result.setdefault(day, r["title"])
    return result


def is_free_day(day, holidays):
    return day.weekday() >= 5 or day in holidays


def count_days(start, end, mode, half_day, holidays, clip_from=None, clip_to=None):
    a, b = d(start), d(end)
    if clip_from:
        a = max(a, d(clip_from))
    if clip_to:
        b = min(b, d(clip_to))
    n = 0
    for day in daterange(a, b) if a <= b else []:
        free = is_free_day(day, holidays)
        if mode == "workdays" and not free:
            n += 1
        elif mode == "calendar":
            n += 1
        elif mode == "weekend" and free:
            n += 1
    return n * 0.5 if half_day else float(n)


def staffing(con, start, end, exclude_entry_id=None, extra_absent=None):
    """Anzahl anwesender Personen je Arbeitstag (abwesend = Eintragsart mit 'abwesend').

    extra_absent: optional (user_id, start, end, half_day) einer noch nicht gespeicherten Abwesenheit.
    Halbe Tage zählen als 0,5 abwesend.
    """
    start, end = d(start), d(end)
    holidays = holiday_dates(con, start, end)
    users = [r["id"] for r in con.execute("SELECT id FROM users WHERE active = 1 AND in_planner = 1")]
    rows = con.execute(
        "SELECT e.id, e.user_id, e.start_date, e.end_date, e.half_day FROM entries e"
        " JOIN entry_types t ON t.id = e.type_id JOIN users u ON u.id = e.user_id"
        " WHERE t.absent = 1 AND u.active = 1 AND u.in_planner = 1 AND e.end_date >= ? AND e.start_date <= ?",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    absences = [(r["user_id"], d(r["start_date"]), d(r["end_date"]), r["half_day"])
                for r in rows if r["id"] != exclude_entry_id]
    if extra_absent:
        uid, s, e, half = extra_absent
        absences.append((uid, d(s), d(e), half))
    result = {}
    for day in daterange(start, end):
        if is_free_day(day, holidays):
            continue
        away = {}
        for uid, s, e, half in absences:
            if s <= day <= e:
                away[uid] = max(away.get(uid, 0), 0.5 if half else 1.0)
        result[day] = len(users) - sum(away.values())
    return result


def allowance_for(con, user, year):
    row = con.execute("SELECT days, carryover FROM allowances WHERE user_id = ? AND year = ?",
                      (user["id"], year)).fetchone()
    if row:
        return float(row["days"]), float(row["carryover"]), True
    return float(user["default_allowance"]), 0.0, False


# --------------------------------------------------------------------------- Wochenenddienste

def weekend_key(day):
    """Samstag des Wochenendes, zu dem der Tag gehört (None an Werktagen)."""
    if day.weekday() == 5:
        return day
    if day.weekday() == 6:
        return day - ONE_DAY
    return None


def quarter_of(day):
    return (day.month - 1) // 3 + 1


def quarter_range(year, q):
    start = dt.date(year, 3 * q - 2, 1)
    nxt = dt.date(year + 1, 1, 1) if q == 4 else dt.date(year, 3 * q + 1, 1)
    return start, nxt - ONE_DAY


def weekend_limit(con):
    row = con.execute("SELECT value FROM settings WHERE key = 'max_weekends_quarter'").fetchone()
    try:
        return int(row["value"]) if row else 4
    except (TypeError, ValueError):
        return 4


def duty_weekends(con, user_id, start, end, exclude_entry_id=None, extra=None):
    """Wochenenden (als Samstag) im Zeitraum, an denen die Person mindestens einen Dienst hatte.

    Ein Wochenende zählt einmal – egal ob Samstag, Sonntag oder beide Tage belegt sind und
    wie viele Dienst-Einträge es gibt. Zugeordnet wird das Wochenende über seinen Samstag.
    extra: (start, end) eines noch nicht gespeicherten Dienstes.
    """
    start, end = d(start), d(end)
    rows = con.execute(
        "SELECT e.id, e.start_date, e.end_date FROM entries e JOIN entry_types t ON t.id = e.type_id"
        " WHERE t.duty = 1 AND e.user_id = ? AND e.end_date >= ? AND e.start_date <= ?",
        (user_id, start.isoformat(), (end + ONE_DAY).isoformat()),
    ).fetchall()
    spans = [(d(r["start_date"]), d(r["end_date"])) for r in rows if r["id"] != exclude_entry_id]
    if extra:
        spans.append((d(extra[0]), d(extra[1])))
    keys = set()
    for s, e in spans:
        for day in daterange(max(s, start), min(e, end + ONE_DAY)):
            k = weekend_key(day)
            if k and start <= k <= end:
                keys.add(k)
    return keys


def weekend_quarter_warnings(con, user_id, start, end, exclude_entry_id=None):
    """Quartale, die durch einen (neuen/geänderten) Dienst im Zeitraum über die Grenze kämen."""
    limit = weekend_limit(con)
    own = duty_weekends_raw(start, end)
    result = []
    for year, q in sorted({(k.year, quarter_of(k)) for k in own}):
        qs, qe = quarter_range(year, q)
        n = len(duty_weekends(con, user_id, qs, qe, exclude_entry_id, extra=(start, end)))
        if limit and n > limit:
            result.append((year, q, n, limit))
    return result


def duty_weekends_raw(start, end):
    return {weekend_key(day) for day in daterange(start, end) if weekend_key(day)}


def year_stats(con, year, user_ids=None):
    start, end = dt.date(year, 1, 1), dt.date(year, 12, 31)
    holidays = holiday_dates(con, start, end)
    types = [dict(r) for r in con.execute("SELECT * FROM entry_types ORDER BY sort_order, name")]
    type_by_id = {t["id"]: t for t in types}
    users = [dict(r) for r in con.execute(
        "SELECT * FROM users WHERE active = 1 OR id IN (SELECT user_id FROM entries WHERE end_date >= ? AND start_date <= ?)"
        " ORDER BY sort_order, display_name", (start.isoformat(), end.isoformat()))]
    if user_ids is not None:
        users = [u for u in users if u["id"] in user_ids]
    limit = weekend_limit(con)
    rows = []
    for u in users:
        per_type = {t["id"]: 0.0 for t in types}
        duty_holidays = set()
        entries = con.execute(
            "SELECT * FROM entries WHERE user_id = ? AND end_date >= ? AND start_date <= ?",
            (u["id"], start.isoformat(), end.isoformat()),
        ).fetchall()
        if not entries and not u["active"]:
            continue
        for e in entries:
            t = type_by_id.get(e["type_id"])
            if not t:
                continue
            per_type[t["id"]] += count_days(e["start_date"], e["end_date"], t["count_mode"], e["half_day"],
                                            holidays, start, end)
            if t["duty"]:
                for day in daterange(max(d(e["start_date"]), start), min(d(e["end_date"]), end)):
                    if day.weekday() < 5 and day in holidays:
                        duty_holidays.add(day)
        weekends = duty_weekends(con, u["id"], start, end)
        per_quarter = [sum(1 for k in weekends if quarter_of(k) == q) for q in (1, 2, 3, 4)]
        approved = sum(v for tid, v in per_type.items() if type_by_id[tid]["vacation"] == "genehmigt")
        planned = sum(v for tid, v in per_type.items() if type_by_id[tid]["vacation"] == "geplant")
        days, carry, explicit = allowance_for(con, u, year)
        rows.append({
            "user_id": u["id"],
            "display_name": u["display_name"],
            "in_planner": u["in_planner"],
            "active": u["active"],
            "allowance": days,
            "carryover": carry,
            "allowance_explicit": explicit,
            "vac_approved": approved,
            "vac_planned": planned,
            "vac_rest": days + carry - approved - planned,
            "duty_weekends": len(weekends),
            "duty_weekends_q": per_quarter,
            "duty_weekend_warn": [q + 1 for q, n in enumerate(per_quarter) if limit and n > limit],
            "duty_holidays": len(duty_holidays),
            "per_type": {str(k): v for k, v in per_type.items()},
        })
    return {
        "year": year,
        "types": [t for t in types if t["show_in_stats"]],
        "rows": rows,
        "holidays": len(holidays),
        "weekend_limit": limit,
    }
