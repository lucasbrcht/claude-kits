#!/usr/bin/env python3
"""Claude-Ausgang: Aufträge für Apple Erinnerungen aus JSON-Dateien, für den Weg ohne lokalen Server (etwa Cowork in
einem Account, dessen Organisation lokale MCP-Server sperrt). Claude legt dort je Auftrag eine Datei in den Ordner
_ausgang der Ablage, der Kurzbefehl Claude-Ausgang führt sie am Mac auf Tastendruck aus. Schema und Ablauf in
referenzen/ausgang.md. Nie im Hintergrund: Jeder Lauf zeigt erst die Vorschau, ausgeführt wird nur nach OK.

Aufruf (startet als python3 und wechselt selbst in die .venv des Datenordners, dort liegt EventKit):
  ausgang.py vorschau --ordner "<_ausgang>"      Aufträge zeigen, nichts ändern. Letzte Zeile: Kennung
  ausgang.py ausfuehren --ordner "<_ausgang>" [--listen "<Liste>" ...]   liest die Kennung der Vorschau von stdin,
                                                 führt die Aufträge aus, verschiebt erledigte Dateien nach erledigt/
                                                 und schreibt den Stand nach erinnerungen.json
  ausgang.py stand --ordner "<_ausgang>" [--listen "<Liste>" ...]   nur den Stand schreiben

--listen: Listen, deren offene Erinnerungen in den Stand gehen (Standard Aufgaben), nie ausgeschlossene aus
reminders.excluded_lists. Der Stand nennt Titel, Liste, Fälligkeit und Priorität, nie Notizen.
Ausgeführt wird mit denselben Funktionen wie reminders.py add, done und aendern --frist: gleiche Dublettenprüfung,
gleiche Suche nach dem Titel, gleiche Sperren. Löschen kann das Skript nicht.
"""
import argparse
import contextlib
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
from pathlib import Path

import kit_basis
import reminders
from eventkit_basis import load_config, namen, store_with_access, venv_starten

SCHEMA = 1
STAND_DATEI = "erinnerungen.json"
ERLEDIGT = "erledigt"
MAX_DATEIEN = 30   # mehr Dateien auf einmal sind kein Alltag, sondern ein Fehler in Cowork
MAX_BYTES = 4096   # je Datei
TITEL_MAX, LISTE_MAX, NOTIZ_MAX, ERSTELLT_MAX = 200, 100, 500, 40
AKTIONEN = ("anlegen", "abhaken", "verschieben")
PFLICHT = {"anlegen": ("titel", "liste"), "abhaken": ("titel",), "verschieben": ("titel", "faellig")}
ERLAUBT = {"anlegen": {"titel", "liste", "faellig", "prioritaet", "notiz"},
           "abhaken": {"titel", "liste"},
           "verschieben": {"titel", "liste", "faellig"}}
IMMER = {"schema", "aktion", "erstellt"}
STANDARD_LISTEN = ("Aufgaben",)
KENNUNG_RE = re.compile(r"^Kennung: ([0-9a-f]{12})\s*$", re.M)
FRIST_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}))?$")


class Ungueltig(Exception):
    """Datei passt nicht zum Schema, der Grund ist die Meldung."""


def auftragsdateien(ordner: Path) -> list:
    """JSON-Dateien direkt im Ordner, nach Namen sortiert, ohne den Stand und ohne versteckte Dateien."""
    if not ordner.is_dir():
        return []
    return sorted(p for p in ordner.iterdir()
                  if p.suffix.lower() == ".json" and p.name != STAND_DATEI and not p.name.startswith("."))


def kennung(dateien: list) -> str:
    """Prüfsumme über Namen und Inhalt aller Auftragsdateien: Ändert sich zwischen Vorschau und OK etwas, führt
    ausfuehren nichts aus."""
    h = hashlib.sha256()
    for p in dateien:
        h.update(p.name.encode("utf-8") + b"\0")
        try:
            h.update(p.read_bytes()[:MAX_BYTES + 1] if not p.is_symlink() else b"<verweis>")
        except OSError:
            h.update(b"<unlesbar>")
        h.update(b"\0")
    return h.hexdigest()[:12]


def text_feld(daten: dict, feld: str, maximal: int) -> str:
    wert = daten.get(feld)
    if not isinstance(wert, str) or not reminders.sauber(wert):
        raise Ungueltig(f"{feld} fehlt oder ist leer")
    if len(wert) > maximal:
        raise Ungueltig(f"{feld} länger als {maximal} Zeichen")
    return kit_basis.ohne_steuerzeichen(wert).strip()


def frist(wert) -> tuple:
    """(Fälligkeit, mit Uhrzeit) aus 'JJJJ-MM-TT' oder 'JJJJ-MM-TT HH:MM', geprüft wie reminders.py."""
    m = FRIST_RE.match(wert.strip()) if isinstance(wert, str) else None
    if not m:
        raise Ungueltig("faellig als 'JJJJ-MM-TT' oder 'JJJJ-MM-TT HH:MM'")
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return reminders.parse_faellig(m.group(1), m.group(2), "")
    except SystemExit as e:
        raise Ungueltig(str(e.code).strip() or "faellig nicht lesbar")


def lies_auftrag(pfad: Path) -> dict:
    """Ein geprüfter Auftrag: aktion, titel, liste, frist ((Fälligkeit, mit Uhrzeit) oder None), prioritaet (Wert von
    EventKit oder None), notiz. Sonst Ungueltig mit dem Grund."""
    if pfad.is_symlink() or not pfad.is_file():
        raise Ungueltig("keine einfache Datei")
    roh = pfad.read_bytes()
    if len(roh) > MAX_BYTES:
        raise Ungueltig(f"größer als {MAX_BYTES} Byte")
    try:
        daten = json.loads(roh.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise Ungueltig("kein gültiges JSON in UTF-8")
    if not isinstance(daten, dict):
        raise Ungueltig("kein JSON-Objekt")
    if daten.get("schema") != SCHEMA:
        raise Ungueltig(f"schema muss {SCHEMA} sein")
    aktion = daten.get("aktion")
    if aktion not in AKTIONEN:
        raise Ungueltig(f"aktion ist {', '.join(AKTIONEN)}")
    fremd = sorted(set(daten) - ERLAUBT[aktion] - IMMER)
    if fremd:
        raise Ungueltig(f"Felder {', '.join(fremd)} gibt es bei {aktion} nicht")
    for feld in PFLICHT[aktion]:
        if daten.get(feld) in (None, ""):
            raise Ungueltig(f"{feld} fehlt")
    erstellt = daten.get("erstellt")
    if erstellt is not None and (not isinstance(erstellt, str) or len(erstellt) > ERSTELLT_MAX):
        raise Ungueltig("erstellt ist ein kurzer Text wie 2026-12-10 14:05")
    auftrag = {"aktion": aktion, "titel": text_feld(daten, "titel", TITEL_MAX), "liste": None, "frist": None,
               "prioritaet": None, "notiz": None}
    if daten.get("liste") is not None:
        auftrag["liste"] = text_feld(daten, "liste", LISTE_MAX)
    if daten.get("faellig") is not None:
        auftrag["frist"] = frist(daten["faellig"])
    if daten.get("prioritaet") is not None:
        if daten["prioritaet"] not in reminders.PRIORITAETEN:
            raise Ungueltig(f"prioritaet ist {', '.join(reminders.PRIORITAETEN)}")
        auftrag["prioritaet"] = reminders.PRIORITAETEN[daten["prioritaet"]]
    if daten.get("notiz") is not None:
        auftrag["notiz"] = text_feld(daten, "notiz", NOTIZ_MAX)
    return auftrag


def beschreibung(a: dict) -> str:
    """Eine Zeile für Vorschau und Ergebnis, mit !!!, !! oder ! wie in der App."""
    titel = reminders.ZEICHEN[reminders.stufe_von(a["prioritaet"])] + reminders.sauber(a["titel"])
    liste = reminders.sauber(a["liste"]) if a["liste"] else ""
    if a["aktion"] == "anlegen":
        zeile = f"Anlegen in {liste}: {titel}" + (reminders.faellig_text(*a["frist"]) if a["frist"] else "")
        return zeile + (", mit Notiz" if a["notiz"] else "")
    wo = f" ({liste})" if liste else ""
    if a["aktion"] == "abhaken":
        return f"Abhaken: {titel}{wo}"
    return f"Verschieben: {titel}{wo}, neu fällig {reminders.frist_kurz(*a['frist'])}"


def sichten(ordner: Path) -> tuple:
    """([(Datei, Auftrag)], [(Datei, Grund)], Kennung)."""
    dateien = auftragsdateien(ordner)
    gut, schlecht = [], []
    for p in dateien[:MAX_DATEIEN]:
        try:
            gut.append((p, lies_auftrag(p)))
        except (Ungueltig, OSError) as e:
            schlecht.append((p, str(e)))
    schlecht += [(p, f"mehr als {MAX_DATEIEN} Dateien, kommt beim nächsten Lauf") for p in dateien[MAX_DATEIEN:]]
    return gut, schlecht, kennung(dateien)


def cmd_vorschau(ordner: Path) -> None:
    gut, schlecht, ken = sichten(ordner)
    if gut:
        print(f"Claude-Ausgang: {len(gut)} " + ("Auftrag" if len(gut) == 1 else "Aufträge"))
        for n, (_p, a) in enumerate(gut, 1):
            print(f"{n}. {beschreibung(a)}")
    else:
        print("Claude-Ausgang: keine Aufträge.")
    for p, grund in schlecht:
        print(f"Übersprungen: {reminders.sauber(p.name)} ({grund})")
    print("OK führt alles aus und schreibt den Stand neu, Abbrechen lässt alles liegen." if gut
          else "OK schreibt nur den Stand der Erinnerungen neu.")
    print(f"Kennung: {ken}")


def ausfuehren_einer(store, exclude, a: dict) -> tuple:
    """(ok, Meldung) für einen Auftrag. Die Funktionen von reminders.py melden über print und sys.exit."""
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            if a["aktion"] == "anlegen":
                reminders.cmd_add(store, exclude, a["liste"], a["titel"], [a["frist"] or (None, False)], a["notiz"],
                                  a["prioritaet"])
            elif a["aktion"] == "abhaken":
                reminders.cmd_done(store, exclude, a["titel"], a["liste"])
            else:
                neu = {"frist": a["frist"], "ohne_frist": False, "neuer_titel": None, "notes": None,
                       "nach_liste": None, "wieder_offen": False, "prioritaet": None}
                reminders.cmd_aendern(store, exclude, a["titel"], a["liste"], neu)
    except SystemExit as e:
        text = out.getvalue().strip()
        grund = e.code if isinstance(e.code, str) else ""
        return False, " ".join(x for x in (text, grund) if x).replace("\n", " ") or f"Abbruch mit Code {e.code}"
    return True, " ".join(out.getvalue().split())


def wohin(ordner: Path, name: str) -> Path:
    """Ziel in erledigt/, bei gleichem Namen mit -2, -3 davor."""
    ziel_ordner = ordner / ERLEDIGT
    ziel_ordner.mkdir(exist_ok=True)
    ziel, n = ziel_ordner / name, 2
    while ziel.exists():
        ziel, n = ziel_ordner / f"{Path(name).stem}-{n}{Path(name).suffix}", n + 1
    return ziel


def frist_text(due) -> str:
    if not due:
        return None
    faellig, mit_zeit = due
    return f"{faellig:%Y-%m-%d %H:%M}" if mit_zeit else f"{faellig:%Y-%m-%d}"


def stand(store, exclude, namen_listen: list) -> dict:
    """Offene Erinnerungen der gewünschten Listen, ohne Notizen, Überfälliges und Fälliges zuerst."""
    gewollt = {reminders.name_norm(x) for x in namen_listen}
    cals = [c for c in reminders.listen(store, exclude) if reminders.name_norm(c.title()) in gewollt]
    gefunden = {reminders.name_norm(c.title()) for c in cals}
    offen = []
    for r in reminders.fetch(store, cals, exclude):
        due = reminders.due_of(r)
        offen.append({"titel": reminders.sauber(r.title()), "liste": reminders.sauber(r.calendar().title()),
                      "faellig": frist_text(due),
                      "prioritaet": reminders.STUFEN[reminders.stufe(r)]})
    offen.sort(key=lambda e: (e["faellig"] is None, e["faellig"] or "", e["liste"], e["titel"]))
    return {"listen": sorted({reminders.sauber(c.title()) for c in cals}),
            "listen_fehlen": [x for x in namen_listen if reminders.name_norm(x) not in gefunden],
            "offen": offen}


def schreibe_stand(ordner: Path, inhalt: dict) -> Path:
    """erinnerungen.json schreiben, erst in eine Datei daneben, dann ersetzen: Cowork liest nie eine halbe Datei."""
    ordner.mkdir(exist_ok=True)
    ziel = ordner / STAND_DATEI
    tmp = ordner / f".{STAND_DATEI}.tmp"
    tmp.write_text(json.dumps(inhalt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, ziel)
    return ziel


def exclude_aus_config() -> set:
    block = load_config().get("reminders", {})
    if not isinstance(block, dict):
        sys.exit("config.json: reminders muss ein Objekt sein.")
    return {reminders.name_norm(x) for x in namen(block, "excluded_lists")}


def kopf(inhalt: dict, erledigt: list, offen_geblieben: list) -> dict:
    return {"schema": SCHEMA, "stand": dt.datetime.now().isoformat(timespec="seconds"), **inhalt,
            "ausgefuehrt": erledigt, "nicht_ausgefuehrt": offen_geblieben}


def cmd_ausfuehren(ordner: Path, namen_listen: list, eingabe: str) -> None:
    m = KENNUNG_RE.search(eingabe or "")
    if not m:
        reminders.aufruf_falsch("Kennung der Vorschau fehlt: ausfuehren läuft nur über den Kurzbefehl nach der "
                                "Vorschau. Nichts ausgeführt.")
    if not ordner.parent.is_dir():
        sys.exit(f"Ordner {ordner.parent} fehlt. Nichts ausgeführt.")
    gut, schlecht, ken = sichten(ordner)
    if ken != m.group(1):
        sys.exit("Der Ausgang hat sich seit der Vorschau geändert. Nichts ausgeführt, Kurzbefehl erneut starten.")
    exclude = exclude_aus_config()
    store = store_with_access("reminders")
    erledigt, offen_geblieben = [], [{"datei": p.name, "grund": g} for p, g in schlecht]
    zeilen = []
    for p, a in gut:
        ok, meldung = ausfuehren_einer(store, exclude, a)
        if ok:
            os.replace(p, wohin(ordner, p.name))
            erledigt.append({"datei": p.name, "ergebnis": meldung})
            zeilen.append(f"OK: {meldung}")
        else:
            offen_geblieben.append({"datei": p.name, "grund": meldung})
            zeilen.append(f"Nicht ausgeführt: {beschreibung(a)}. {meldung}")
    inhalt = stand(store, exclude, namen_listen)
    schreibe_stand(ordner, kopf(inhalt, erledigt, offen_geblieben))
    for z in zeilen:
        print(z)
    for p, grund in schlecht:
        print(f"Übersprungen: {reminders.sauber(p.name)} ({grund})")
    print(f"Stand: {len(inhalt['offen'])} offene in {', '.join(inhalt['listen']) or 'keiner Liste'}"
          + (f", nicht gefunden: {', '.join(inhalt['listen_fehlen'])}" if inhalt["listen_fehlen"] else "") + ".")


def cmd_stand(ordner: Path, namen_listen: list) -> None:
    if not ordner.parent.is_dir():
        sys.exit(f"Ordner {ordner.parent} fehlt. Nichts geschrieben.")
    exclude = exclude_aus_config()
    inhalt = stand(store_with_access("reminders"), exclude, namen_listen)
    schreibe_stand(ordner, kopf(inhalt, [], []))
    print(f"Stand: {len(inhalt['offen'])} offene in {', '.join(inhalt['listen']) or 'keiner Liste'}.")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    p = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    p.add_argument("cmd", choices=("vorschau", "ausfuehren", "stand"))
    p.add_argument("--ordner", required=True)
    p.add_argument("--listen", action="append", default=None)
    try:
        a = p.parse_args(argv)
    except SystemExit:
        reminders.aufruf_falsch(__doc__)
    ordner = Path(a.ordner).expanduser()
    listen_ = a.listen or list(STANDARD_LISTEN)
    if a.cmd == "vorschau":
        cmd_vorschau(ordner)
    elif a.cmd == "ausfuehren":
        cmd_ausfuehren(ordner, listen_, sys.stdin.read() if not sys.stdin.isatty() else "")
    else:
        cmd_stand(ordner, listen_)


if __name__ == "__main__":
    venv_starten(__file__)
    kit_basis.starten(main, __file__)
