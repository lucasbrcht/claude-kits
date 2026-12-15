#!/usr/bin/env python3
"""Baut den Kurzbefehl Claude-Ausgang für den Weg ohne lokalen Server (referenzen/ausgang.md). Nur im Code-Tab oder
Terminal am Mac, von Hand, nie über den Server.

  kurzbefehl.py --ordner "<_ausgang>" --ziel "<Ordner>" [--listen "<Liste>" ...] [--ohne-signatur]

1. Kopiert ausgang.py mit reminders.py, eventkit_basis.py und kit_basis.py nach bin/ausgang/ im Datenordner
   (KITS_DATENORDNER, sonst ~/Library/Application Support/Claude Kits/apple). Dort liegt auch die .venv mit EventKit.
   So hängt der Kurzbefehl nicht am Ort des Plugins, der sich mit jeder Version ändert.
2. Schreibt den Kurzbefehl als Plist nach bin/ausgang/Claude-Ausgang.unsigniert.shortcut.
3. Signiert ihn mit `shortcuts sign --mode anyone` nach <Ziel>/Claude-Ausgang.shortcut. Geht das nicht (Sandbox, kein
   Netz), nennt das Skript den Befehl für das Terminal.

Der Kurzbefehl: Shell-Skript ausgang.py vorschau, Hinweis mit der Liste (Abbrechen beendet), Shell-Skript ausgang.py
ausfuehren mit der Vorschau als Eingabe (Kennung), Ergebnis zeigen. In der Menüleiste, Tastenkürzel setzt der Nutzer in
den Details des Kurzbefehls. Nach einem Update des Plugins erneut bauen, wenn sich ausgang.py geändert hat.
"""
import argparse
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import kit_basis

PLUGIN = Path(__file__).resolve().parent
MODULE = ("ausgang.py", "reminders.py", "eventkit_basis.py", "kit_basis.py")
STANDARD_DATEN = Path.home() / "Library" / "Application Support" / "Claude Kits" / "apple"
PYTHON = "/Library/Developer/CommandLineTools/usr/bin/python3"  # wie der Server, wechselt selbst in die .venv
NAME = "Claude-Ausgang"


def datenordner() -> Path:
    return kit_basis.datenordner(PLUGIN) if os.environ.get(kit_basis.DATENORDNER_UMGEBUNG, "").strip() \
        else STANDARD_DATEN


def skript(daten: Path, befehl: str, ordner: Path, listen: list) -> str:
    """zsh-Zeilen für die Aktion Shell-Skript ausführen, alle Werte gequotet."""
    teile = [shlex.quote(PYTHON), "-B", shlex.quote(str(daten / "bin" / "ausgang" / "ausgang.py")), befehl,
             "--ordner", shlex.quote(str(ordner))]
    if befehl == "ausfuehren":
        for name in listen:
            teile += ["--listen", shlex.quote(name)]
    return f"export KITS_DATENORDNER={shlex.quote(str(daten))}\nexec {' '.join(teile)}\n"


def variable(ausgabe_uuid: str, name: str) -> dict:
    return {"OutputName": name, "OutputUUID": ausgabe_uuid, "Type": "ActionOutput"}


def text_mit(ausgabe_uuid: str, name: str) -> dict:
    """Text, der nur aus der Ausgabe einer Aktion besteht (WFTextTokenString mit Platzhalter U+FFFC)."""
    return {"Value": {"string": "￼", "attachmentsByRange": {"{0, 1}": variable(ausgabe_uuid, name)}},
            "WFSerializationType": "WFTextTokenString"}


def kurzbefehl(daten: Path, ordner: Path, listen: list) -> dict:
    vorschau, ausfuehren = str(uuid.uuid4()).upper(), str(uuid.uuid4()).upper()
    ergebnis = "Shell Script Result"
    aktionen = [
        {"WFWorkflowActionIdentifier": "is.workflow.actions.runshellscript",
         "WFWorkflowActionParameters": {"UUID": vorschau, "Shell": "/bin/zsh", "InputMode": "to stdin",
                                        "Script": skript(daten, "vorschau", ordner, listen)}},
        {"WFWorkflowActionIdentifier": "is.workflow.actions.alert",
         "WFWorkflowActionParameters": {"WFAlertActionTitle": NAME, "WFAlertActionCancelButtonShown": True,
                                        "WFAlertActionMessage": text_mit(vorschau, ergebnis)}},
        {"WFWorkflowActionIdentifier": "is.workflow.actions.runshellscript",
         "WFWorkflowActionParameters": {"UUID": ausfuehren, "Shell": "/bin/zsh", "InputMode": "to stdin",
                                        "Input": {"Value": variable(vorschau, ergebnis),
                                                  "WFSerializationType": "WFTextTokenAttachment"},
                                        "Script": skript(daten, "ausfuehren", ordner, listen)}},
        {"WFWorkflowActionIdentifier": "is.workflow.actions.showresult",
         "WFWorkflowActionParameters": {"Text": text_mit(ausfuehren, ergebnis)}},
    ]
    return {"WFWorkflowActions": aktionen,
            "WFWorkflowClientVersion": "2607.0.2",
            "WFWorkflowMinimumClientVersion": 900,
            "WFWorkflowMinimumClientVersionString": "900",
            "WFWorkflowIcon": {"WFWorkflowIconStartColor": 463140863, "WFWorkflowIconGlyphNumber": 59446},
            "WFWorkflowImportQuestions": [],
            "WFWorkflowInputContentItemClasses": [],
            "WFWorkflowOutputContentItemClasses": [],
            "WFWorkflowHasOutputFallback": False,
            "WFWorkflowHasShortcutInputVariables": False,
            "WFWorkflowTypes": ["MenuBar"],
            "WFQuickActionSurfaces": []}


def kopiere_module(daten: Path) -> Path:
    ziel = daten / "bin" / "ausgang"
    ziel.mkdir(parents=True, exist_ok=True)
    for name in MODULE:
        shutil.copyfile(PLUGIN / name, ziel / name)
    return ziel


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    p = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    p.add_argument("--ordner", required=True)
    p.add_argument("--ziel", required=True)
    p.add_argument("--listen", action="append", default=None)
    p.add_argument("--ohne-signatur", action="store_true")
    a = p.parse_args(argv)
    ordner, ziel = Path(a.ordner).expanduser().resolve(), Path(a.ziel).expanduser().resolve()
    if not ordner.parent.is_dir():
        raise kit_basis.abbruch(f"Ordner {ordner.parent} fehlt, darin entsteht _ausgang.", "Nichts gebaut.")
    if not ziel.is_dir():
        raise kit_basis.abbruch(f"Ziel {ziel} fehlt.", "Nichts gebaut.")
    daten = datenordner()
    if not (daten / ".venv" / "bin" / "python3").exists():
        print(f"Hinweis: {daten / '.venv'} fehlt, ohne EventKit legt der Kurzbefehl nichts an (README, "
              "Voraussetzungen).")
    bin_ordner = kopiere_module(daten)
    roh = bin_ordner / f"{NAME}.unsigniert.shortcut"
    with roh.open("wb") as f:
        plistlib.dump(kurzbefehl(daten, ordner, a.listen or ["Aufgaben"]), f, fmt=plistlib.FMT_BINARY)
    print(f"Module und unsignierter Kurzbefehl in {bin_ordner}")
    fertig = ziel / f"{NAME}.shortcut"
    befehl = ["shortcuts", "sign", "--mode", "anyone", "--input", str(roh), "--output", str(fertig)]
    if a.ohne_signatur:
        print("Signieren im Terminal:\n" + " ".join(shlex.quote(x) for x in befehl))
        return
    try:
        lauf = subprocess.run(befehl, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        lauf = subprocess.CompletedProcess(befehl, 1, "", "keine Antwort nach 120 Sekunden")
    if lauf.returncode != 0 or not fertig.is_file():
        print(f"Signieren ging nicht ({(lauf.stderr or lauf.stdout).strip() or lauf.returncode}). Im Terminal:\n"
              + " ".join(shlex.quote(x) for x in befehl))
        sys.exit(1)
    print(f"Signiert: {fertig}. Doppelklick importiert ihn in Kurzbefehle.")


if __name__ == "__main__":
    kit_basis.starten(main, __file__)
