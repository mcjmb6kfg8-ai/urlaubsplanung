"""Import von Kalendern (ICS/iCalendar, CSV) und Berechnung gesetzlicher Feiertage."""
import csv
import datetime as dt
import io
import re

STATES = {
    "BW": "Baden-Württemberg", "BY": "Bayern", "BE": "Berlin", "BB": "Brandenburg",
    "HB": "Bremen", "HH": "Hamburg", "HE": "Hessen", "MV": "Mecklenburg-Vorpommern",
    "NI": "Niedersachsen", "NW": "Nordrhein-Westfalen", "RP": "Rheinland-Pfalz",
    "SL": "Saarland", "SN": "Sachsen", "ST": "Sachsen-Anhalt", "SH": "Schleswig-Holstein",
    "TH": "Thüringen",
}


def decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- ICS

def _parse_ics_date(value: str):
    """Liefert (datum, ist_reines_datum, uhrzeit_ist_mitternacht)."""
    value = value.strip()
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?Z?)?$", value)
    if not m:
        raise ValueError(f"Unbekanntes Datumsformat: {value}")
    d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if m.group(4) is None:
        return d, True, True
    midnight = m.group(4) == "00" and m.group(5) == "00"
    return d, False, midnight


def _unescape(text: str) -> str:
    return (text.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",")
            .replace("\\;", ";").replace("\\\\", "\\")).strip()


def _parse_duration_days(value: str) -> int:
    m = re.match(r"^P(?:(\d+)W)?(?:(\d+)D)?", value.strip())
    if not m:
        return 0
    return int(m.group(1) or 0) * 7 + int(m.group(2) or 0)


def parse_ics(text: str, max_year=None):
    """Liest VEVENTs aus einer ICS-Datei.

    Rückgabe: (events, warnungen); events = Liste von dicts mit start, end (inklusive), title, uid.
    Wiederholungen werden nur für FREQ=YEARLY aufgelöst (typisch für Feiertagskalender).
    """
    lines = []
    for raw in text.splitlines():
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)

    events, warnings = [], []
    current = None
    for line in lines:
        if line.upper() == "BEGIN:VEVENT":
            current = {}
            continue
        if line.upper() == "END:VEVENT":
            if current is not None:
                try:
                    built, warning = _build_events(current, max_year)
                    events.extend(built)
                    if warning:
                        warnings.append(warning)
                except ValueError as exc:
                    warnings.append(str(exc))
            current = None
            continue
        if current is None or ":" not in line:
            continue
        head, value = line.split(":", 1)
        name = head.split(";")[0].upper()
        if name in ("DTSTART", "DTEND", "SUMMARY", "UID", "RRULE", "DURATION", "STATUS") and name not in current:
            current[name] = value
    return events, warnings


def _build_events(props, max_year):
    if "DTSTART" not in props:
        raise ValueError("Termin ohne DTSTART übersprungen")
    if props.get("STATUS", "").upper() == "CANCELLED":
        return [], None
    start, is_date, _ = _parse_ics_date(props["DTSTART"])
    if "DTEND" in props:
        end, end_is_date, end_midnight = _parse_ics_date(props["DTEND"])
        # Bei ganztägigen Terminen (und Terminen bis 00:00) ist DTEND exklusiv
        if (end_is_date or end_midnight) and end > start:
            end -= dt.timedelta(days=1)
    elif "DURATION" in props:
        days = _parse_duration_days(props["DURATION"])
        end = start + dt.timedelta(days=max(days - 1, 0)) if is_date else start + dt.timedelta(days=days)
    else:
        end = start
    if end < start:
        end = start
    title = _unescape(props.get("SUMMARY", "")) or "(ohne Titel)"
    uid = props.get("UID")
    result = [{"start": start, "end": end, "title": title, "uid": uid}]

    rrule = props.get("RRULE")
    if rrule:
        parts = dict(p.split("=", 1) for p in rrule.split(";") if "=" in p)
        if parts.get("FREQ", "").upper() == "YEARLY" and int(parts.get("INTERVAL", "1")) == 1:
            count = int(parts["COUNT"]) if "COUNT" in parts else None
            until = _parse_ics_date(parts["UNTIL"])[0] if "UNTIL" in parts else None
            last_year = max_year or (dt.date.today().year + 3)
            length = end - start
            n = 1
            year = start.year + 1
            while year <= last_year and (count is None or n < count):
                try:
                    s = start.replace(year=year)
                except ValueError:  # 29. Februar
                    year += 1
                    continue
                if until and s > until:
                    break
                result.append({"start": s, "end": s + length, "title": title, "uid": uid})
                n += 1
                year += 1
        else:
            return result, f"Wiederholung bei „{title}“ wird nicht unterstützt (nur jährlich) – nur der erste Termin wurde übernommen"
    return result, None


# --------------------------------------------------------------------------- CSV

def _parse_any_date(value: str) -> dt.date:
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y", "%Y%m%d", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unbekanntes Datum: {value}")


def parse_csv(text: str):
    """CSV mit den Spalten Beginn; Ende; Bezeichnung (Kopfzeile optional, ; oder , getrennt)."""
    sample = text[:2000]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    events, warnings = [], []
    for lineno, row in enumerate(reader, start=1):
        row = [c.strip() for c in row]
        if not row or not any(row):
            continue
        try:
            start = _parse_any_date(row[0])
        except (ValueError, IndexError):
            if lineno == 1:
                continue  # Kopfzeile
            warnings.append(f"Zeile {lineno}: Beginn nicht lesbar")
            continue
        try:
            end = _parse_any_date(row[1]) if len(row) > 1 and row[1] else start
        except ValueError:
            warnings.append(f"Zeile {lineno}: Ende nicht lesbar, eintägig übernommen")
            end = start
        title = row[2] if len(row) > 2 and row[2] else "(ohne Titel)"
        if end < start:
            start, end = end, start
        events.append({"start": start, "end": end, "title": title, "uid": None})
    return events, warnings


def parse_file(filename: str, raw: bytes, max_year=None):
    text = decode_bytes(raw)
    if filename.lower().endswith((".ics", ".ical", ".ifb")) or "BEGIN:VCALENDAR" in text[:500].upper():
        return parse_ics(text, max_year=max_year)
    return parse_csv(text)


# --------------------------------------------------------------------------- Feiertage

def easter_sunday(year: int) -> dt.date:
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return dt.date(year, month, day + 1)


def german_holidays(year: int, state: str):
    """Gesetzliche Feiertage (landesweit gültige) für ein Bundesland."""
    e = easter_sunday(year)
    days = lambda n: e + dt.timedelta(days=n)  # noqa: E731
    hol = [
        (dt.date(year, 1, 1), "Neujahr"),
        (days(-2), "Karfreitag"),
        (days(1), "Ostermontag"),
        (dt.date(year, 5, 1), "Tag der Arbeit"),
        (days(39), "Christi Himmelfahrt"),
        (days(50), "Pfingstmontag"),
        (dt.date(year, 10, 3), "Tag der Deutschen Einheit"),
        (dt.date(year, 12, 25), "1. Weihnachtstag"),
        (dt.date(year, 12, 26), "2. Weihnachtstag"),
    ]
    if state in ("BW", "BY", "ST"):
        hol.append((dt.date(year, 1, 6), "Heilige Drei Könige"))
    if state == "BE" and year >= 2019 or state == "MV" and year >= 2023:
        hol.append((dt.date(year, 3, 8), "Internationaler Frauentag"))
    if state in ("BB",):
        hol.append((e, "Ostersonntag"))
        hol.append((days(49), "Pfingstsonntag"))
    if state in ("BW", "BY", "HE", "NW", "RP", "SL"):
        hol.append((days(60), "Fronleichnam"))
    if state == "SL":
        hol.append((dt.date(year, 8, 15), "Mariä Himmelfahrt"))
    if state == "TH" and year >= 2019:
        hol.append((dt.date(year, 9, 20), "Weltkindertag"))
    reformation = ("BB", "MV", "SN", "ST", "TH") + (("HB", "HH", "NI", "SH") if year >= 2018 else ())
    if state in reformation or year == 2017:
        hol.append((dt.date(year, 10, 31), "Reformationstag"))
    if state in ("BW", "BY", "NW", "RP", "SL"):
        hol.append((dt.date(year, 11, 1), "Allerheiligen"))
    if state == "SN":
        nov23 = dt.date(year, 11, 23)
        offset = (nov23.weekday() - 2) % 7 or 7  # Mittwoch vor dem 23.11.
        hol.append((nov23 - dt.timedelta(days=offset), "Buß- und Bettag"))
    return sorted(hol)
