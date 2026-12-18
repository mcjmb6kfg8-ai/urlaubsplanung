"""Unit-Tests für Feiertage, Kalenderimport und Tageszählung."""
import datetime as dt

import pytest

import kalender
import logic

D = dt.date


@pytest.mark.parametrize("year, easter", [(2024, D(2024, 3, 31)), (2026, D(2026, 4, 5)), (2027, D(2027, 3, 28)),
                                          (2030, D(2030, 4, 21))])
def test_ostersonntag(year, easter):
    assert kalender.easter_sunday(year) == easter


@pytest.mark.parametrize("state, count", [("HE", 10), ("BY", 12), ("BE", 10), ("SN", 11), ("NW", 11)])
def test_anzahl_feiertage_2027(state, count):
    assert len(kalender.german_holidays(2027, state)) == count


def test_bussundbettag_sachsen():
    names = dict((n, d) for d, n in kalender.german_holidays(2027, "SN"))
    assert names["Buß- und Bettag"] == D(2027, 11, 17)


def test_ics_ganztaegig_folding_und_wiederholung():
    text = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20300101\r\nDTEND;VALUE=DATE:20300102\r\n"
            "RRULE:FREQ=YEARLY;COUNT=3\r\nSUMMARY:Neu\r\n jahr\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nDTSTART:20300310T090000\r\nDTEND:20300310T170000\r\nSUMMARY:Termin\\, wichtig\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20300401\r\nSTATUS:CANCELLED\r\nSUMMARY:Abgesagt\r\nEND:VEVENT\r\n"
            "END:VCALENDAR\r\n")
    events, warnings = kalender.parse_ics(text, max_year=2040)
    years = sorted(e["start"].year for e in events if e["title"] == "Neujahr")
    assert years == [2030, 2031, 2032]
    assert all(e["start"] == e["end"] for e in events if e["title"] == "Neujahr")
    termin = next(e for e in events if e["title"] == "Termin, wichtig")
    assert termin["start"] == termin["end"] == D(2030, 3, 10)
    assert not any(e["title"] == "Abgesagt" for e in events)
    assert warnings == []


def test_ics_nicht_unterstuetzte_wiederholung_meldet_warnung():
    text = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20300107\r\nRRULE:FREQ=WEEKLY\r\n"
            "SUMMARY:Jour fixe\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    events, warnings = kalender.parse_ics(text)
    assert len(events) == 1 and warnings and "Jour fixe" in warnings[0]


def test_csv_import_formate():
    events, warnings = kalender.parse_csv("Beginn;Ende;Text\n01.02.2030;03.02.2030;A\n2030-03-01;;B\nkaputt;x;y\n")
    assert [(e["start"], e["end"], e["title"]) for e in events] == [
        (D(2030, 2, 1), D(2030, 2, 3), "A"), (D(2030, 3, 1), D(2030, 3, 1), "B")]
    assert warnings and "Zeile 4" in warnings[0]


def test_tageszaehlung():
    holidays = {D(2030, 4, 19): "Karfreitag", D(2030, 4, 22): "Ostermontag"}
    s, e = D(2030, 4, 15), D(2030, 4, 26)
    assert logic.count_days(s, e, "workdays", False, holidays) == 8
    assert logic.count_days(s, e, "calendar", False, holidays) == 12
    assert logic.count_days(s, e, "weekend", False, holidays) == 4
    assert logic.count_days(D(2030, 4, 16), D(2030, 4, 16), "workdays", True, holidays) == 0.5


def test_wochenend_schluessel_und_quartale():
    assert logic.weekend_key(D(2030, 3, 30)) == D(2030, 3, 30)    # Samstag
    assert logic.weekend_key(D(2030, 3, 31)) == D(2030, 3, 30)    # Sonntag -> Samstag
    assert logic.weekend_key(D(2030, 4, 1)) is None               # Montag
    assert logic.quarter_of(D(2030, 3, 30)) == 1
    assert logic.quarter_range(2030, 4) == (D(2030, 10, 1), D(2030, 12, 31))
    assert logic.quarter_range(2030, 1) == (D(2030, 1, 1), D(2030, 3, 31))
