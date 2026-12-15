#!/usr/bin/env python3
"""Werkzeuge von office ohne lokalen MCP-Server, etwa in einer Organisation, die lokale Server sperrt.

Läuft in der Linux-VM von Cowork (dort, wo der Server fehlt) und am Mac. Ruft dieselben Funktionen auf wie server.py,
mit denselben Prüfungen der Angaben, nur über die Kommandozeile statt über MCP. Gilt für alle Dateiarten, die office
kennt. Zwei Wege führen in die VM: Bash, wenn es dort läuft und das Plugin dort liegt (Stufe 2), oder bei einer
Cloud-Session mit Gerätebrücke device_bash mit der Kopie dieses Skripts aus einem eingebundenen Ordner
(<Ordner>/werkzeuge/office, Stufe 3, gelegt mit paket.py --werkzeuge). Welche gilt, sagt diagnose in der Zeile Weg:

  python3 ohne_server.py diagnose                          was die Umgebung kann, ändert nichts
  python3 ohne_server.py einrichten --ablage <Ordner> [--suche <Ordner>]... [--mac <Ordner am Mac>]...
                                                           VM: Datenordner <Ablage>/.office-daten mit config.json,
                                                           --mac: Ordner am Mac je Einbindung, für Pfad im Chat
  python3 ohne_server.py liste                             Werkzeuge mit Stufe und Angaben
  python3 ohne_server.py <werkzeug> '<JSON>'               wie das Werkzeug des Servers, JSON auch als @datei.json
  python3 ohne_server.py --freigabe <werkzeug> '<JSON>'    Stufe nachfrage, nur nach Ja des Nutzers im Chat

Freigabe: Werkzeuge der Stufe nachfrage (arbeitskopie_uebertragen, office_einstellungen_schreiben) zeigen am Mac sonst
einen Dialog. Hier gibt es keinen. Ohne --freigabe direkt hinter dem Skript zeigt der Aufruf nur, was geschähe, und
endet mit Code 3. Claude zeigt das dem Nutzer und ruft erst nach dessen Ja für genau diese Datei mit --freigabe auf.

Datenordner: KITS_DATENORDNER, sonst in der VM der Ordner .office-daten in einem eingebundenen Ordner (einrichten legt
ihn an, so bleibt die Herkunft der Arbeitskopien über Sessions erhalten), am Mac der Standard des Servers. In der VM
schreibt jeder Aufruf Pfade einer früheren Session in der config.json auf die laufende um.

Pfad im Chat: Die Werkzeuge nennen zu jeder Datei die Zeile Pfad im Chat (unter iCloud Drive ab dessen Wurzel, sonst
der Pfad am Mac). Ist iCloud Drive selbst eingebunden, reicht das. Sonst kennt die VM den Pfad am Mac nicht.
einrichten --mac <Ordner am Mac> merkt ihn je eingebundenem Ordner (gleicher Name wie der Ordner unter
/sessions/<id>/mnt/) in vm.mac der config.json.

In der VM läuft der Motor mit dem Python der VM und ohne sandbox-exec: Die VM ist dort die Abschirmung.
Exit-Codes: 0 ok, 1 Fehler, 2 Aufruf falsch, 3 Freigabe nötig.
"""
from __future__ import annotations

import glob
import importlib.util
import json
import os
import re
import shutil
import sys
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True  # die Kopie im eingebundenen Ordner bleibt ohne __pycache__
WURZEL = Path(__file__).resolve().parent
sys.path.insert(0, str(WURZEL))

VM = sys.platform.startswith("linux")
DATEN_NAME = ".office-daten"
VM_EINHAENGUNGEN = "/sessions/*/mnt/*"
VM_VORN_RE = re.compile(r"/sessions/[^/]+/mnt/")
UMGEBUNG = "KITS_DATENORDNER"
FREIGABE = "--freigabe"
MODULE = ("pptx", "openpyxl", "lxml", "defusedxml")
KOPIE = "werkzeuge/office"  # Ort der Kopie in einem eingebundenen Ordner, wie WERKZEUGE_ORT in paket.py
STAND = "STAND.json"  # schreibt paket.py --werkzeuge neben die Kopie: Version und Commit
# Was je Dateiart geht: Name, nötige Module, nötige Programme (eines je Gruppe reicht)
KANN = (("Alle Dateien holen, anlegen, übertragen", (), ()),
        ("Sprache von PowerPoint und Word", (), ()),
        ("Excel ändern (excel_zellen, excel_skript)", ("openpyxl",), ()),
        ("PowerPoint lesen, ändern, prüfen (folien_*)", ("pptx", "lxml"), ()),
        ("Word lesen und ändern (word_*)", ("lxml",), ()),
        ("Vorschau als PDF und Excel nachrechnen", (), (("soffice",),)),
        ("Vorschau als Bild", (), (("soffice",), ("pdftoppm",))))


def falsch(text: str) -> None:
    print(text, file=sys.stderr)
    sys.exit(2)


def einhaengungen() -> list:
    """Eingebundene Ordner der VM ohne die eigenen der VM (Punkt vorn, Uploads, Ausgaben)."""
    return sorted(p for p in glob.glob(VM_EINHAENGUNGEN)
                  if os.path.isdir(p) and not os.path.basename(p).startswith(".")
                  and os.path.basename(p) not in ("outputs", "uploads"))


def vm_datenordner() -> Path | None:
    """Der eine Datenordner .office-daten mit config.json in den eingebundenen Ordnern, eine Ebene tief."""
    treffer = [Path(e) / DATEN_NAME for e in einhaengungen()]
    treffer += [Path(p) for e in einhaengungen() for p in glob.glob(os.path.join(glob.escape(e), "*", DATEN_NAME))]
    treffer = [t for t in treffer if (t / "config.json").is_file() and not t.is_symlink()]
    if len(treffer) > 1:
        raise SystemExit(f"Mehrere Datenordner {DATEN_NAME}: {', '.join(map(str, treffer))}. KITS_DATENORDNER setzen.")
    return treffer[0] if treffer else None


def vm_umschreiben(wert, vorn: str):
    if isinstance(wert, str):
        return VM_VORN_RE.sub(vorn, wert, count=1) if VM_VORN_RE.match(wert) else wert
    if isinstance(wert, dict):
        return {k: vm_umschreiben(v, vorn) for k, v in wert.items()}
    if isinstance(wert, list):
        return [vm_umschreiben(v, vorn) for v in wert]
    return wert


def config_nachziehen(daten: Path) -> None:
    """Pfade einer früheren Session in der config.json auf die laufende umschreiben (nur in der VM)."""
    vorn = VM_VORN_RE.match(str(daten))
    pfad = daten / "config.json"
    if not vorn or pfad.is_symlink() or not pfad.is_file():
        return
    try:
        alt = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return  # der Aufruf selbst meldet die kaputte Datei
    neu = vm_umschreiben(alt, vorn.group(0))
    if neu != alt:
        pfad.write_text(json.dumps(neu, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def datenordner_setzen() -> Path | None:
    """KITS_DATENORDNER für server.py und die Skripte, in der VM aus .office-daten. None, wenn keiner da ist."""
    wert = os.environ.get(UMGEBUNG, "").strip()
    if wert:
        return Path(wert).expanduser()
    if not VM:
        return None  # am Mac nimmt server.py seinen Standard im Datenordner
    daten = vm_datenordner()
    if daten is None:
        return None
    config_nachziehen(daten)
    os.environ[UMGEBUNG] = str(daten)
    return daten


# ---------- Umgebung ----------
def weg() -> tuple:
    """(Stufe, Satz): wo dieser Aufruf läuft. 0 heißt, hier sind keine Ordner des Nutzers eingebunden."""
    if not VM:
        return 1, ("am Mac. Hier gelten die MCP-Werkzeuge von office (Stufe 1), dieses Skript nur, wenn sie fehlen")
    ordner = [Path(e).resolve() for e in einhaengungen()]
    if not ordner:
        return 0, ("Cloud-Umgebung ohne Ordner des Nutzers, hier geht nichts. Gibt es das Werkzeug device_bash "
                   "(Gerätebrücke zum Mac): Stufe 3, dieses Skript dort aus der Kopie aufrufen: "
                   f"ls \"$HOME\"/mnt/*/{KOPIE}/ohne_server.py. Dateien nie hierher laden")
    if any(o in WURZEL.parents for o in ordner):
        return 3, "Gerätebrücke. Kopie aus einem eingebundenen Ordner, alle Aufrufe über device_bash"
    return 2, "Ordner und Plugin in derselben VM, alle Aufrufe über Bash"


def version() -> str:
    """Version aus server.py, bei der Kopie dazu ihr Stand."""
    try:
        m = re.search(r'^VERSION = "([^"]+)"', (WURZEL / "server.py").read_text(encoding="utf-8"), re.M)
    except OSError:
        m = None
    text = m.group(1) if m else "unbekannt"
    try:
        stand = json.loads((WURZEL / STAND).read_text(encoding="utf-8"))
        return f"{text} (Kopie, Stand {stand['stand']})"
    except (OSError, ValueError, KeyError, TypeError):
        return text


def faehigkeiten() -> list:
    """Zeilen je Dateiart: ja oder was fehlt."""
    zeilen = []
    for name, module, programme in KANN:
        fehlt = [m for m in module if not importlib.util.find_spec(m)]
        fehlt += [g[0] for g in programme if not any(shutil.which(p) for p in g)]
        zeilen.append(f"{name}: {'ja' if not fehlt else 'nein, fehlt: ' + ', '.join(fehlt)}")
    return zeilen


# ---------- Befehle ----------
def diagnose() -> int:
    """Nur lesen: Weg, Plattform, Python, Module, Programme, was je Dateiart geht, Ordner, Datenordner."""
    stufe, satz = weg()
    print(f"Weg: {f'Stufe {stufe}' if stufe else 'keiner'}, {satz}.")
    print(f"Plattform: {sys.platform}, {('VM mit Ordnern des Mac' if stufe else 'Cloud-Umgebung') if VM else 'Mac'}")
    print(f"Version: {version()}")
    if not stufe:
        heim = [p for p in glob.glob(os.path.join(os.path.expanduser("~"), "mnt", "*")) if os.path.isdir(p)]
        if heim:  # Ordner da, aber nicht unter /sessions/<id>/mnt: dieser Aufbau ist neu, nicht raten
            print(f"Unbekannter Aufbau: Ordner unter {os.path.dirname(heim[0])}, erwartet unter /sessions/<id>/mnt/. "
                  "Das dem Nutzer melden.")
        return 1
    print(f"Python: {sys.executable} {sys.version.split()[0]}")
    for name in MODULE:
        print(f"Modul {name}: {'ja' if importlib.util.find_spec(name) else 'fehlt'}")
    for programm in ("soffice", "libreoffice", "pdftoppm"):
        print(f"Programm {programm}: {shutil.which(programm) or 'fehlt'}")
    print("\n".join(faehigkeiten()))
    print(f"Plugin: {WURZEL}")
    try:
        daten = datenordner_setzen()
    except SystemExit as e:
        daten, fehler = None, str(e)
    else:
        fehler = ""
    mac = mac_orte(daten) if daten else {}
    if VM:
        for e in einhaengungen():
            am_mac = mac.get(os.path.basename(e), "unbekannt, einrichten --mac")
            print(f"Eingebunden: {e} ({'schreibbar' if os.access(e, os.W_OK) else 'nur lesen'}), am Mac: {am_mac}")
    if fehler:
        print(f"Datenordner: {fehler}")
        return 1
    print(f"Datenordner: {daten or ('fehlt, erst einrichten' if VM else 'Standard des Servers')}")
    return 0


def mac_orte(daten: Path) -> dict:
    """vm.mac aus der config.json im Datenordner: {Ordnername der Einbindung: Ordner am Mac}."""
    try:
        cfg = json.loads((daten / "config.json").read_text(encoding="utf-8"))
        orte = cfg.get("vm", {}).get("mac", {})
    except (OSError, ValueError, AttributeError):
        return {}
    return orte if isinstance(orte, dict) else {}


def einrichten(argv: list) -> int:
    """VM: <Ablage>/.office-daten/config.json mit ablage.ordner und suche.ordner. Vorhandenes bleibt, nur diese Werte
    ändern sich."""
    ablage, suche, mac, i = "", [], [], 0
    while i < len(argv):
        if argv[i] in ("--ablage", "--suche", "--mac") and i + 1 < len(argv):
            if argv[i] == "--ablage":
                ablage = argv[i + 1]
            else:
                (suche if argv[i] == "--suche" else mac).append(argv[i + 1])
            i += 2
        else:
            falsch(f"Unbekannt: {argv[i]}. einrichten --ablage <Ordner> [--suche <Ordner>]... "
                   f"[--mac <Ordner am Mac>]...")
    if not ablage:
        falsch("einrichten braucht --ablage <Ordner>, etwa den eingebundenen Ordner der Ablage.")
    ort = Path(ablage)
    if not ort.is_absolute() or not ort.is_dir() or ort.is_symlink():
        raise SystemExit(f"{ablage} ist kein vorhandener Ordner (absolut, kein Verweis).")
    if VM and not re.fullmatch(r"/sessions/[^/]+/mnt/[^/.][^/]*(?:/.*)?", str(ort.resolve())):
        raise SystemExit(f"{ablage} liegt nicht in einem eingebundenen Ordner des Mac. Den Ordner in Cowork freigeben.")
    for s in suche:
        if not os.path.isabs(s) or not os.path.isdir(s):
            raise SystemExit(f"Suchordner {s} gibt es nicht.")
    orte = mac_eintraege(mac)
    daten = ort.resolve() / DATEN_NAME
    if daten.is_symlink():
        raise SystemExit(f"{daten} ist ein Verweis.")
    daten.mkdir(exist_ok=True)
    pfad = daten / "config.json"
    cfg = json.loads(pfad.read_text(encoding="utf-8")) if pfad.is_file() else {}
    if not isinstance(cfg, dict):
        raise SystemExit(f"{pfad} ist kein JSON-Objekt.")
    cfg.setdefault("ablage", {})["ordner"] = str(ort.resolve())
    if suche:
        cfg.setdefault("suche", {})["ordner"] = suche
    if orte:
        vm = cfg.setdefault("vm", {})
        if not isinstance(vm, dict) or not isinstance(vm.setdefault("mac", {}), dict):
            raise SystemExit(f"{pfad}: Abschnitt vm ist kaputt.")
        vm["mac"].update(orte)
    pfad.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Datenordner: {daten}\nAblage: {ort.resolve()}" + (f"\nSuchordner: {', '.join(suche)}" if suche else "")
          + "".join(f"\nAm Mac: {n} -> {m}" for n, m in orte.items()))
    return 0


def mac_eintraege(mac: list) -> dict:
    """--mac je Ordner am Mac: {Name des Ordners: Pfad}. In der VM nur Namen, die eingebunden sind."""
    def glatt(n):  # der Mac nennt Umlaute mal als ein Zeichen, mal zerlegt
        return unicodedata.normalize("NFC", n)
    namen = {glatt(os.path.basename(e)): os.path.basename(e) for e in einhaengungen()} if VM else None
    orte = {}
    for m in mac:
        m = m.rstrip("/")
        if not m.startswith("/") or VM_VORN_RE.match(m) or ".." in m.split("/"):
            raise SystemExit(f"--mac {m}: den absoluten Pfad am Mac nehmen (/Users/...), nicht den der VM.")
        name = os.path.basename(m)
        if namen is not None and glatt(name) not in namen:
            raise SystemExit(f"--mac {m}: Kein eingebundener Ordner heißt {name}. Eingebunden: "
                             f"{', '.join(sorted(namen)) or 'keiner'}.")
        orte[namen[glatt(name)] if namen is not None else name] = m
    return orte


def liste(server) -> int:
    for w in server.WERKZEUGE:
        angaben = ", ".join(f"{n}{'*' if n in w.pflicht else ''}" for n in w.eigenschaften)
        print(f"{w.name} [{w.stufe}]: {w.beschreibung}\n  Angaben: {angaben or 'keine'} (* Pflicht)")
    return 0


def angaben_lesen(text: str) -> dict:
    if text.startswith("@"):
        try:
            text = Path(text[1:]).read_text(encoding="utf-8")
        except OSError as e:
            falsch(f"Angaben nicht lesbar: {e.strerror or e}.")
    try:
        wert = json.loads(text or "{}")
    except ValueError as e:
        falsch(f"Angaben sind kein gültiges JSON: {e}.")
    if not isinstance(wert, dict):
        falsch("Angaben müssen ein JSON-Objekt sein.")
    return wert


def werkzeug_aufrufen(server, name: str, angaben: dict, freigabe: bool) -> int:
    import mcp_basis as mb
    werkzeug = next((w for w in server.WERKZEUGE if w.name == name), None)
    if werkzeug is None:
        falsch(f"Werkzeug unbekannt: {name}. Alle mit: ohne_server.py liste")
    if werkzeug.stufe == "nachfrage" and not freigabe:
        try:
            vorschau = werkzeug.vorschau(angaben) if werkzeug.vorschau else ""
        except Exception:
            vorschau = ""
        print(mb.dialog_text(werkzeug, angaben, vorschau))
        print(f"\nFreigabe nötig: Das dem Nutzer zeigen. Erst nach seinem Ja für genau diesen Aufruf mit {FREIGABE} "
              f"direkt hinter dem Skript wiederholen. Nichts ausgeführt.")
        return 3
    if freigabe and werkzeug.stufe != "nachfrage":
        falsch(f"{FREIGABE} gilt nur für Werkzeuge der Stufe nachfrage, {name} hat {werkzeug.stufe}.")
    if freigabe:  # die Freigabe hat der Nutzer im Chat gegeben, der Dialog am Mac entfällt
        mb.bestaetigen = lambda _text: (True, "")
    instanz = mb.Server(server.NAME, server.VERSION, server.WERKZEUGE, server.ANLEITUNG)
    ist_fehler, text, bilder = instanz.ausfuehren(name, angaben)
    print(text)
    for bild in bilder:
        print(f"Bild: {bild}")
    return 1 if ist_fehler else 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    freigabe = bool(argv) and argv[0] == FREIGABE
    if freigabe:
        argv = argv[1:]
    if FREIGABE in argv:
        falsch(f"{FREIGABE} steht nur direkt hinter dem Skript. Nichts ausgeführt.")
    if not argv:
        falsch(__doc__.strip())
    befehl, rest = argv[0], argv[1:]
    if befehl == "diagnose":
        return diagnose()
    if befehl == "einrichten":
        return einrichten(rest)
    if VM and not os.environ.get(UMGEBUNG, "").strip() and not weg()[0]:
        print(f"Nichts ausgeführt: {weg()[1]}.", file=sys.stderr)
        return 1
    datenordner_setzen()
    import server  # erst jetzt: server.py und mcp_basis lesen KITS_DATENORDNER beim Aufruf
    if befehl == "liste":
        return liste(server)
    if len(rest) > 1:
        falsch("Angaben als ein JSON-Objekt in Anführungszeichen oder als @datei.json.")
    return werkzeug_aufrufen(server, befehl, angaben_lesen(rest[0] if rest else "{}"), freigabe)


if __name__ == "__main__":
    sys.exit(main())
