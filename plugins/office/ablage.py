#!/usr/bin/env python3
"""Arbeitskopien von Dokumenten im Ablage-Ordner, für die Werkzeuge arbeitskopie und arbeitskopie_uebertragen des
Plugins office. sprache.py findet seine Datei über ablage_datei.

Aufruf (für den Server):
  ablage.py liste [--bereich=B]
  ablage.py holen [--bereich=B] --thema=T [--neu] -- <Original>
  ablage.py anlegen [--bereich=B] --thema=T [--vorlage=<Pfad>] -- <Dateiname>
  ablage.py zeigen [--finder] [--bereich=B] [--thema=T] [-- <Datei im Thema oder Pfad>]
  ablage.py herkunft [--bereich=B] --thema=T -- <Datei>
  ablage.py [--ausfuehren] uebertragen [--bereich=B] --thema=T [--metadaten] -- <Datei>

Ablage: ein Ordner, ablage.ordner in der config.json, ohne Einstellung ~/Claude. Wer mehrere Ordner will, trägt im
Abschnitt ablage weitere Einträge <name>: <Ordner> ein, das sind Bereiche, die --bereich=<name> wählt. Ort und Namen
sind frei wählbar.

Ablauf: Das Original bleibt, wo es ist. holen kopiert es nach <Ablage>/<Thema>/<Dateiname wie das Original>,
ein Ordner je Thema ohne Datum, ein vorhandener Themen-Ordner gleichen Namens wird wiederverwendet. Alle Iterationen
laufen in dieser Arbeitskopie. uebertragen schreibt ihren Inhalt in die Originaldatei am selben Ort, ohne Löschen und
Neuanlegen (gleiche Datei, gleicher Name): So bleiben Links und Versionsverlauf in SharePoint oder OneDrive.

Herkunft (Pfad des Originals, Stand beim Holen mit Änderungszeit, Größe und Prüfsumme) liegt in ablage.json im
Datenordner, nie neben der Arbeitskopie. Der alte Stand des Originals vor dem letzten Übertragen liegt in
ablage-sicherung/ im Datenordner (je Original nur der letzte, nach ablage.aufbewahren_tage, Standard 90, fallen
Sicherungen anderer Originale beim nächsten Übertragen weg). liste markiert Themen, die länger unverändert sind.

Neue Dateien ohne Original (anlegen): mit --vorlage eine Kopie der Vorlage (.potx, .dotx, .xltx werden zu .pptx, .docx,
.xlsx) unter neuem Namen im Thema, ohne --vorlage eine Datei, die schon im Thema liegt (etwa vom Skill pptx gebaut).
Die Herkunft hat kein Original, übertragen gibt es nicht. Den Stand beim Anlegen hebt ablage-ausgang/ im Datenordner
auf: Er dient den Runden von folien_aendern und excel_skript als Vergleich, so erkennt schon die erste Runde
Änderungen von Hand.

Pfade aus Cowork: Die VM bindet Ordner des Mac als /sessions/<id>/mnt/<Ordnername>/... ein. Ein solcher Pfad wird am
Mac über den Ordnernamen gesucht (Heimordner, iCloud Drive, ~/Library/CloudStorage), nur ein eindeutiger Treffer zählt.

Pfad im Chat: holen, anlegen, zeigen und uebertragen nennen zur Datei die Zeile Pfad im Chat. Claude nennt ihn als
Hinweis, den Klick zur Datei liefert die Karte aus SendUserFile (Skill dateien, references/ablage.md). Als Klick in
den Finder taugt er nur in Cloud-Threads, deren verbundener Ordner iCloud Drive ist: dort fett als reiner Text, für
Ordner und Office-Dateien. Unter iCloud Drive gilt der Pfad ab dessen Wurzel (Downloads/...), sonst der Pfad am Mac. In der VM kommt er aus der Einbindung von iCloud Drive oder aus vm.mac der config.json (Ordnername
der Einbindung -> Ordner am Mac, ohne_server.py einrichten --mac), fehlt er dort, sagt die Zeile, was fehlt.

Schutz: Originale nur unter dem Heimordner, aus ~/Library nur iCloud Drive und CloudStorage, keine versteckten Ordner,
keine Verweise, nur Dokumente (ENDUNGEN). zeigen nur unter den Ablage-Ordnern, öffnen nur Dokumente ohne Skripte und
Makros (OEFFNEN_ENDUNGEN) und Ordner, alles andere nur im Finder zeigen. uebertragen schreibt nur mit --ausfuehren
direkt hinter dem Skript, das der Server erst nach dem Dialog am Mac übergibt, und nur, wenn sich das Original seit dem
Holen nicht geändert hat und Office es nicht offen hat. Weicht es ab, vergleicht uebertragen die Teile der Datei (je
Teil eine Prüfsumme aus dem Holen): Sind nur docProps und customXml anders (Eigenschaften, die SharePoint beim
Speichern neu schreibt), schreibt es erst mit --metadaten, sonst nennt es die geänderten Teile. Löschen gibt es nicht. Exit-Codes: 0 ok, 1 Fehler, 2 Aufruf
falsch.
"""
import argparse
import datetime
import hashlib
import json
import os
import pwd
import re
import stat
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import kit_basis  # Datenordner, config.json, Fehlerprotokoll, gleich in apple, chat und office

KIT_DIR = Path(__file__).resolve().parent
DATEN_DIR = kit_basis.datenordner(KIT_DIR)
CONFIG_PATH = DATEN_DIR / "config.json"
HERKUNFT_DATEI = "ablage.json"
SICHERUNG_ORDNER = "ablage-sicherung"
AUSGANG_ORDNER = "ablage-ausgang"
# Vorlage -> Datei: Endung und Inhaltstyp des Hauptteils (Office öffnet eine .pptx mit dem Typ der Vorlage nicht)
VORLAGEN = {".potx": (".pptx", b"presentationml.template.main+xml", b"presentationml.presentation.main+xml"),
            ".dotx": (".docx", b"wordprocessingml.template.main+xml", b"wordprocessingml.document.main+xml"),
            ".xltx": (".xlsx", b"spreadsheetml.template.main+xml", b"spreadsheetml.sheet.main+xml")}
HEIM = Path(pwd.getpwuid(os.getuid()).pw_dir)  # aus der Benutzerdatenbank, nicht aus HOME
STANDARD_ORDNER = "~/Claude"  # Ablage ohne Einstellung: lokal im Heimordner
BEREICH_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,29}")
EINSTELLUNGEN = ("aufbewahren_tage",)  # Schlüssel im Abschnitt ablage, die kein Ordner sind
AUFBEWAHREN_STANDARD = 90  # Tage, danach schlägt liste das Aufräumen vor
ENDUNGEN = {".pptx", ".ppt", ".potx", ".docx", ".doc", ".dotx", ".xlsx", ".xlsm", ".xls", ".xltx", ".csv", ".pdf",
            ".key", ".pages", ".numbers", ".odt", ".ods", ".odp", ".rtf", ".txt", ".md", ".html", ".htm", ".vsdx",
            ".json", ".xml", ".png", ".jpg", ".jpeg", ".svg"}
# zeigen öffnet nur diese, alles andere (HTML mit Skripten, Makros) nur im Finder
OEFFNEN_ENDUNGEN = ENDUNGEN - {".html", ".htm", ".svg", ".xml", ".json", ".xlsm"}
GROESSE_MAX = 300_000_000  # Bytes je Datei
NAME_RE = re.compile(r"[^/\\:\x00-\x1f]{1,120}")
THEMA_RE = re.compile(r"[^/\\:\x00-\x1f]{1,80}")
VM_RE = re.compile(r"/sessions/[^/]+/mnt/([^/]+)/(.+)")
NUR_COWORK = ("outputs", "uploads", ".claude", ".skills")  # Ordner der VM ohne Gegenstück am Mac
# Ohne lokalen Server läuft das Skript selbst in der Linux-VM von Cowork (ohne_server.py). Dann sind Pfade der VM echt,
# Originale liegen in eingebundenen Ordnern des Mac, und die Kennung der Session im Pfad wechselt mit jeder Session.
VM = sys.platform.startswith("linux")
VM_VORN_RE = re.compile(r"/sessions/[^/]+/mnt/")
SUCHE_MAX = 40_000  # Ordner, die die Suche nach einem Pfad aus Cowork höchstens ansieht
FOLGE = "Nichts geändert."


def aufruf_falsch(text: str):
    print(text, file=sys.stderr)
    sys.exit(2)


def jetzt() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def zeit_text(sekunden: float) -> str:
    t = datetime.datetime.fromtimestamp(sekunden)
    return t.strftime("%d.%m. %H:%M") if t.year == datetime.date.today().year else t.strftime("%d.%m.%Y %H:%M")


def unter(pfad: Path, wurzel: Path) -> bool:
    return pfad == wurzel or wurzel in pfad.parents


# ---------- Einstellungen ----------
def config() -> dict:
    """config.json aus dem Datenordner, ohne Datei leer: Dann gilt die Ablage im Standardordner."""
    if not CONFIG_PATH.exists() and not CONFIG_PATH.is_symlink():
        return {}
    return kit_basis.lade_config(CONFIG_PATH, folge=FOLGE)


def ablage(cfg: dict) -> dict:
    """{bereich: Ordner} aus dem Abschnitt ablage, nicht aufgelöst (der Ordner darf noch fehlen). ablage.ordner ist die
    Ablage ohne Bereich (Schlüssel ""), jeder weitere Eintrag mit einem Ordner ist ein Bereich unter seinem Namen.
    Ohne Abschnitt oder ohne Eintrag gilt STANDARD_ORDNER."""
    block = cfg.get("ablage", {})
    if not isinstance(block, dict):
        raise kit_basis.abbruch("config.json: Abschnitt ablage muss ein Objekt sein.", FOLGE)
    aus = {}
    for name, wert in block.items():
        if name.startswith("_") or name in EINSTELLUNGEN or wert in (None, ""):
            continue
        if not isinstance(wert, str) or not os.path.isabs(os.path.expanduser(wert)):
            raise kit_basis.abbruch(f"config.json: ablage.{name} muss ein Ordner sein, absolut oder mit ~.", FOLGE)
        if name != "ordner" and not BEREICH_RE.fullmatch(name):
            raise kit_basis.abbruch(f"config.json: ablage.{name} ist kein Name für einen Bereich (Kleinbuchstaben, "
                                    f"Ziffern, - und _).", FOLGE)
        aus["" if name == "ordner" else name] = Path(os.path.expanduser(wert))
    return aus or {"": HEIM / STANDARD_ORDNER[2:]}


def bereich_text(bereich: str) -> str:
    return f"Bereich {bereich}" if bereich else "Ablage"


def bereich_ordner(cfg: dict, bereich: str, anlegen: bool = False) -> Path:
    orte = ablage(cfg)
    if bereich not in orte:
        namen = ", ".join(n for n in orte if n)
        if not bereich:
            raise kit_basis.abbruch(f"Die Ablage hat Bereiche, bereich angeben: {namen}.", FOLGE)
        raise kit_basis.abbruch(f"Bereich {bereich} gibt es nicht. " + (f"Vorhanden: {namen}." if namen else
                                "Die Ablage hat keine Bereiche, bereich weglassen."), FOLGE)
    ort = orte[bereich]
    if ort.is_symlink() or (ort.exists() and not ort.is_dir()):
        raise kit_basis.abbruch(f"{ort} ist ein Verweis oder kein Ordner.", FOLGE)
    if not ort.exists():
        if not anlegen:
            raise kit_basis.abbruch(f"Noch keine Arbeitskopien in {ort}.", FOLGE)
        ort.mkdir(parents=True)
    return ort.resolve()


def thema_ordner(basis: Path, thema: str, anlegen: bool = False) -> Path:
    """Themen-Ordner direkt unter basis. Gleicher Name ohne Rücksicht auf Groß- und Kleinschreibung wird wiederverwendet."""
    thema = thema.strip()
    if not THEMA_RE.fullmatch(thema) or thema.startswith(".") or thema in (".", ".."):
        aufruf_falsch(f"thema ist ein Ordnername ohne / und ohne Punkt vorn, nicht {thema!r}. {FOLGE}")
    for ordner in sorted(basis.iterdir()):
        if ordner.name.casefold() == thema.casefold() and ordner.is_dir() and not ordner.is_symlink():
            return ordner
    if not anlegen:
        themen = [o.name for o in sorted(basis.iterdir()) if o.is_dir() and not o.name.startswith(".")]
        raise kit_basis.abbruch(f"Thema {thema} gibt es in {basis} nicht. Vorhanden: {', '.join(themen) or 'keine'}.",
                                FOLGE)
    ordner = basis / thema
    ordner.mkdir()
    return ordner


def dateiname(name: str) -> str:
    name = name.strip()
    if not NAME_RE.fullmatch(name) or name.startswith(".") or name.startswith("~$"):
        aufruf_falsch(f"datei ist nur ein Dateiname ohne Ordner, nicht {name!r}. {FOLGE}")
    return name


# ---------- Pfade aus Cowork ----------
def suchwurzeln() -> list:
    """(Ordner, Tiefe): wo ein in Cowork eingebundener Ordner am Mac liegen kann."""
    return [(HEIM, 4), (HEIM / "Library" / "CloudStorage", 4),
            (HEIM / "Library" / "Mobile Documents" / "com~apple~CloudDocs", 4)]


def vm_aufloesen(ordnername: str, rest: str) -> Path:
    """Pfad am Mac zu /sessions/<id>/mnt/<ordnername>/<rest>: alle Ordner dieses Namens in den Suchwurzeln, in denen
    rest liegt. Nur ein Treffer zählt."""
    treffer, gesehen = set(), 0
    for wurzel, tiefe in suchwurzeln():
        stapel = [(wurzel, 0)]
        while stapel and gesehen < SUCHE_MAX:
            ordner, ebene = stapel.pop()
            gesehen += 1
            if ordner.name == ordnername and (ordner / rest).exists():
                treffer.add(ordner / rest)
            if ebene >= tiefe:
                continue
            try:
                eintraege = list(os.scandir(ordner))
            except OSError:
                continue
            for e in eintraege:
                if e.name.startswith(".") or e.name.endswith(".app") or not e.is_dir(follow_symlinks=False):
                    continue
                if ordner == HEIM and e.name == "Library":  # eigene Wurzeln für iCloud Drive und CloudStorage
                    continue
                stapel.append((Path(e.path), ebene + 1))
    if len(treffer) == 1:
        return treffer.pop()
    if not treffer:
        raise kit_basis.abbruch(f"Den Ordner {ordnername} aus Cowork mit {rest} finde ich am Mac nicht. Den Pfad am Mac "
                                f"angeben oder den Nutzer fragen.", FOLGE)
    beispiele = ", ".join(str(t) for t in sorted(treffer)[:4])
    raise kit_basis.abbruch(f"{ordnername}/{rest} gibt es am Mac mehrfach ({beispiele}). Den Pfad am Mac angeben.", FOLGE)


def mac_pfad(angabe: str) -> Path:
    """Absoluter Pfad am Mac, auch aus einem Pfad der VM von Cowork. Nicht aufgelöst: Verweise prüft der Aufrufer."""
    angabe = angabe.strip()
    treffer = VM_RE.fullmatch(angabe)
    if VM:  # in der VM selbst ist der Pfad der VM der echte
        if treffer and treffer.group(1) in NUR_COWORK:
            raise kit_basis.abbruch(f"{angabe} liegt nur in Cowork (Upload oder Ausgabe), am Mac gibt es kein Original "
                                    f"dazu.", FOLGE)
        if not os.path.isabs(angabe):
            raise kit_basis.abbruch(f"Pfad muss absolut sein: {angabe}.", FOLGE)
        return Path(angabe)
    if treffer:
        ordnername, rest = treffer.groups()
        if ordnername in NUR_COWORK:
            raise kit_basis.abbruch(f"{angabe} liegt nur in Cowork (Upload oder Ausgabe), am Mac gibt es kein Original "
                                    f"dazu.", FOLGE)
        return vm_aufloesen(ordnername, rest.rstrip("/"))
    pfad = Path(os.path.expanduser(angabe))
    if not pfad.is_absolute():
        raise kit_basis.abbruch(f"Pfad muss absolut sein: {angabe}.", FOLGE)
    return pfad


# ---------- Herkunft ----------
def vm_vorn() -> str:
    """In der VM der Anfang /sessions/<id>/mnt/ der laufenden Session (aus dem Datenordner), sonst leer."""
    if not VM:
        return ""
    treffer = VM_VORN_RE.match(str(DATEN_DIR))
    return treffer.group(0) if treffer else ""


def vm_umschreiben(wert, vorn: str):
    """Pfade einer früheren Session auf die laufende umschreiben, in Schlüsseln und Texten, auch verschachtelt."""
    if isinstance(wert, str):
        return VM_VORN_RE.sub(vorn, wert, count=1) if VM_VORN_RE.match(wert) else wert
    if isinstance(wert, dict):
        return {vm_umschreiben(k, vorn): vm_umschreiben(v, vorn) for k, v in wert.items()}
    if isinstance(wert, list):
        return [vm_umschreiben(v, vorn) for v in wert]
    return wert


def herkunft_laden() -> dict:
    pfad = DATEN_DIR / HERKUNFT_DATEI
    if pfad.is_symlink():
        raise kit_basis.abbruch(f"{HERKUNFT_DATEI} im Datenordner ist ein Verweis.", FOLGE)
    if not pfad.is_file():
        return {}
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise kit_basis.abbruch(f"{HERKUNFT_DATEI} im Datenordner ist nicht lesbar.", FOLGE) from None
    kopien = daten.get("kopien") if isinstance(daten, dict) else None
    if not isinstance(kopien, dict):
        return {}
    vorn = vm_vorn()
    return vm_umschreiben(kopien, vorn) if vorn else kopien


def herkunft_speichern(kopien: dict) -> None:
    """Ganz oder gar nicht, Einträge ohne Arbeitskopie fallen weg."""
    kopien = {k: v for k, v in kopien.items() if Path(k).is_file()}
    pfad = DATEN_DIR / HERKUNFT_DATEI
    if pfad.is_symlink():
        raise kit_basis.abbruch(f"{HERKUNFT_DATEI} im Datenordner ist ein Verweis.", FOLGE)
    temp = pfad.with_name(f".{HERKUNFT_DATEI}.neu")
    temp.write_text(json.dumps({"kopien": kopien}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, pfad)


def pruefsumme(pfad: Path) -> str:
    summe = hashlib.sha256()
    with open(pfad, "rb") as f:
        for stueck in iter(lambda: f.read(1_000_000), b""):
            summe.update(stueck)
    return summe.hexdigest()


def stand(pfad: Path) -> dict:
    st = pfad.stat()
    return {"mtime": st.st_mtime, "groesse": st.st_size, "sha256": pruefsumme(pfad)}


def schnell_geaendert(pfad: Path, alt: dict) -> bool:
    """Ohne die Datei zu lesen (ein Original in der Cloud würde sonst geladen): Zeit oder Größe weichen ab."""
    try:
        st = pfad.stat()
    except OSError:
        return True
    return st.st_size != alt.get("groesse") or abs(st.st_mtime - float(alt.get("mtime") or 0)) > 0.001


# ---------- Teile einer Office-Datei (Stand-Schutz beim Übertragen) ----------
# SharePoint und OneDrive schreiben beim Speichern oft nur Eigenschaften neu (docProps, customXml), der Inhalt bleibt.
# Die Prüfsumme der ganzen Datei schlägt dann an. Je Teil eine Prüfsumme zeigt, ob nur diese Metadaten abweichen.
META_VORN = ("docProps/", "customXml/")
TEILE_MAX = 2000  # Teile je Datei
ENTPACKT_MAX = 1_000_000_000  # Bytes entpackt je Datei, sonst kein Vergleich
VERZEICHNIS_MAX = 2_000_000  # Bytes je [Content_Types].xml oder .rels, die normalisiert werden


def meta_teil(name: str) -> bool:
    return name.startswith(META_VORN)


def meta_ziel(ziel: str) -> bool:
    """Ziel in [Content_Types].xml oder einer .rels, das auf docProps oder customXml zeigt (auch ../customXml/...)."""
    teile = [t for t in ziel.replace("\\", "/").split("/") if t not in ("", ".", "..")]
    return bool(teile) and teile[0] + "/" in META_VORN


def verzeichnis_normal(daten: bytes) -> bytes:
    """[Content_Types].xml und .rels ohne Einträge, die auf Metadaten zeigen, Reihenfolge egal. Nicht lesbar: roh."""
    if len(daten) > VERZEICHNIS_MAX or b"<!DOCTYPE" in daten or b"<!ENTITY" in daten:
        return daten
    try:
        wurzel = ElementTree.fromstring(daten)
    except ElementTree.ParseError:
        return daten
    eintraege = sorted(e.tag + repr(sorted(e.attrib.items())) for e in wurzel
                       if not meta_ziel(e.get("PartName") or e.get("Target") or ""))
    return "\n".join([wurzel.tag, *eintraege]).encode()


def teile(pfad: Path):
    """{Teil: Prüfsumme (16 Zeichen)} ohne die Metadaten, Verzeichnisse normalisiert. None ohne ZIP oder zu groß."""
    try:
        with zipfile.ZipFile(pfad) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > TEILE_MAX or sum(i.file_size for i in infos) > ENTPACKT_MAX:
                return None
            aus = {}
            for i in infos:
                if meta_teil(i.filename):
                    continue
                if i.filename == "[Content_Types].xml" or i.filename.endswith(".rels"):
                    summe = hashlib.sha256(verzeichnis_normal(z.read(i)))
                else:
                    summe = hashlib.sha256()
                    with z.open(i) as f:
                        for stueck in iter(lambda: f.read(1_000_000), b""):
                            summe.update(stueck)
                aus[i.filename] = summe.hexdigest()[:16]
            return aus
    except (OSError, zipfile.BadZipFile, RuntimeError, ValueError, NotImplementedError):
        return None


def teile_vergleich(alt, pfad: Path):
    """Geänderte Teile ohne Metadaten, sortiert. [] heißt: nur Metadaten anders. None: kein Vergleich möglich."""
    if not isinstance(alt, dict) or not alt:
        return None
    neu = teile(pfad)
    if neu is None:
        return None
    return sorted(n for n in set(alt) | set(neu) if alt.get(n) != neu.get(n))


# ---------- Prüfungen ----------
def quelle_pruefen(pfad: Path, cfg: dict, aus_ablage: bool = False) -> Path:
    """Original (oder mit aus_ablage eine Vorlage, die auch in der Ablage liegen darf) als aufgelöster Pfad."""
    if pfad.is_symlink():
        raise kit_basis.abbruch(f"{pfad} ist ein Verweis. Nur das Original selbst.", FOLGE)
    try:
        echt = pfad.resolve(strict=True)
    except (OSError, RuntimeError):
        raise kit_basis.abbruch(f"Original nicht gefunden: {pfad}.", FOLGE) from None
    if not echt.is_file():
        raise kit_basis.abbruch(f"{echt.name} ist keine Datei.", FOLGE)
    if VM:  # in der VM nur aus eingebundenen Ordnern des Mac, nie aus Uploads, Ausgaben und Ordnern der VM
        treffer = VM_RE.fullmatch(str(echt))
        if not treffer or treffer.group(1) in NUR_COWORK or treffer.group(1).startswith("."):
            raise kit_basis.abbruch(f"Originale nur aus Ordnern des Mac, die Cowork eingebunden hat, nicht aus "
                                    f"{echt.parent}.", FOLGE)
        teile = (treffer.group(1), *Path(treffer.group(2)).parts)
    else:
        heim = HEIM.resolve()
        bibliothek = heim / "Library"
        cloud = (bibliothek / "CloudStorage", bibliothek / "Mobile Documents")
        if not unter(echt, heim) or (unter(echt, bibliothek) and not any(unter(echt, c) for c in cloud)):
            raise kit_basis.abbruch(f"Originale nur aus dem eigenen Heimordner, iCloud Drive oder CloudStorage, nicht "
                                    f"aus {echt.parent}.", FOLGE)
        teile = echt.relative_to(heim).parts
    if any(t.startswith(".") for t in teile) or echt.name.startswith("~$"):
        raise kit_basis.abbruch(f"{echt.name} liegt in einem versteckten Ordner oder ist eine Sperrdatei.", FOLGE)
    if echt.suffix.lower() not in ENDUNGEN:
        raise kit_basis.abbruch(f"Nur Dokumente ({', '.join(sorted(ENDUNGEN))}), nicht {echt.name}.", FOLGE)
    for ort in ablage(cfg).values():
        if ort.exists() and unter(echt, ort.resolve()) and not aus_ablage:
            raise kit_basis.abbruch(f"{echt.name} liegt schon in der Ablage, dort direkt weiterarbeiten. Eine neue Datei "
                                    f"dort mit arbeitskopie anlegen aufnehmen.", FOLGE)
    if echt.stat().st_size > GROESSE_MAX:
        raise kit_basis.abbruch(f"{echt.name} ist größer als {GROESSE_MAX // 1_000_000} MB.", FOLGE)
    return echt


def office_offen(original: Path) -> bool:
    """Sperrdatei von Office neben dem Original: ~$ vor dem Namen, bei langen Namen ersetzt sie die ersten zwei Zeichen."""
    return any((original.parent / n).exists() for n in {f"~${original.name}", f"~${original.name[2:]}"})


def kopie_pruefen(cfg: dict, bereich: str, thema: str, datei: str) -> Path:
    ordner = thema_ordner(bereich_ordner(cfg, bereich), thema)
    kopie = ordner / dateiname(datei)
    if kopie.is_symlink() or not kopie.is_file():
        raise kit_basis.abbruch(f"{datei} gibt es in {ordner} nicht als Datei.", FOLGE)
    return kopie


def in_ablage(echt: Path, cfg: dict) -> bool:
    """Aufgelöster Pfad liegt unter einem vorhandenen Ablage-Ordner."""
    return any(unter(echt, o.resolve()) for o in ablage(cfg).values() if o.is_dir() and not o.is_symlink())


def ablage_datei(cfg: dict, bereich: str, thema: str, angabe: str) -> Path:
    """Datei in der Ablage für andere Skripte des Plugins (sprache.py): mit thema (und bereich, wenn die Ablage Bereiche
    hat) ein Dateiname im Thema, sonst ein Pfad am Mac oder aus Cowork. Nur eine normale Datei unter einem Ordner der
    Ablage, kein Verweis."""
    if thema:
        return kopie_pruefen(cfg, bereich, thema, angabe)
    if not angabe:
        aufruf_falsch(f"pfad oder thema und datei angeben. {FOLGE}")
    pfad = mac_pfad(angabe)
    if pfad.is_symlink():
        raise kit_basis.abbruch(f"{pfad.name} ist ein Verweis.", FOLGE)
    try:
        echt = pfad.resolve(strict=True)
    except (OSError, RuntimeError):
        raise kit_basis.abbruch(f"Nicht gefunden: {pfad}.", FOLGE) from None
    if not echt.is_file():
        raise kit_basis.abbruch(f"{echt.name} ist keine Datei.", FOLGE)
    if not in_ablage(echt, cfg):
        raise kit_basis.abbruch(f"Nur Arbeitskopien in der Ablage, nicht {echt.parent}. Erst mit arbeitskopie holen.",
                                FOLGE)
    return echt


def cowork_pfad(kopie: Path, cfg: dict) -> str:
    """Wie Claude in Cowork die Arbeitskopie findet: ab dem Ordner der Ablage, <Ablage>/<Thema>/<Datei>. Cowork bindet
    ihn selbst oder einen Ordner darüber ein."""
    for ort in ablage(cfg).values():
        if ort.exists() and unter(kopie, ort.resolve()):
            return str(kopie.relative_to(ort.resolve().parent))
    return kopie.name


# ---------- Pfad für den Chat ----------
VM_ORT_RE = re.compile(r"/sessions/[^/]+/mnt/([^/]+)(/.*)?")
ICLOUD_NAME = "com~apple~CloudDocs"
ICLOUD_RE = re.compile(r"/Users/[^/]+/Library/Mobile Documents/com~apple~CloudDocs/(.+)")


def vm_mac_orte(cfg: dict) -> dict:
    """{Ordnername der Einbindung: Ordner am Mac} aus vm.mac der config.json, nur absolute Pfade außerhalb der VM."""
    block = cfg.get("vm", {})
    orte = block.get("mac", {}) if isinstance(block, dict) else {}
    if not isinstance(orte, dict):
        return {}
    return {n: w.rstrip("/") for n, w in orte.items()
            if isinstance(n, str) and isinstance(w, str) and w.startswith("/") and not VM_VORN_RE.match(w)}


def mac_ort(pfad: Path, cfg: dict) -> str:
    """Pfad am Mac zu einem Pfad, den das Skript sieht. Am Mac derselbe, in der VM über vm.mac, sonst leer."""
    if not VM:
        return str(pfad)
    treffer = VM_ORT_RE.fullmatch(str(pfad))
    if not treffer or treffer.group(1) in NUR_COWORK:
        return ""
    ordner = vm_mac_orte(cfg).get(treffer.group(1))
    return ordner + (treffer.group(2) or "") if ordner else ""


def chat_pfad(pfad: Path, cfg: dict) -> str:
    """Pfad als Hinweis im Chat, in Cloud-Threads mit iCloud Drive auch Klick in den Finder: unter iCloud Drive ab dessen Wurzel
    (Downloads/...), sonst der Pfad am Mac. In der VM ist eine Einbindung von iCloud Drive selbst schon die Wurzel.
    Leer, wenn der Pfad am Mac unbekannt ist."""
    treffer = VM_ORT_RE.fullmatch(str(pfad)) if VM else None
    if treffer and treffer.group(1) == ICLOUD_NAME and treffer.group(2):
        return treffer.group(2).lstrip("/")
    mac = mac_ort(pfad, cfg)
    icloud = ICLOUD_RE.fullmatch(mac.rstrip("/")) if mac else None
    return icloud.group(1) if icloud else mac.rstrip("/")


def pfad_zeilen(pfad: Path, cfg: dict) -> list:
    """Zeile Pfad im Chat: reiner Text, Hinweis zur Karte aus SendUserFile, nie Markdown-Link oder computer://."""
    text = chat_pfad(pfad, cfg)
    if not text:
        treffer = VM_ORT_RE.fullmatch(str(pfad))
        name = treffer.group(1) if treffer else str(pfad)
        return [f"Pfad im Chat: fehlt, den Ordner {name} am Mac kennt die Einrichtung nicht (ohne_server.py "
                f"einrichten --mac <Ordner am Mac>). Thema und Datei nennen."]
    return [f"Pfad im Chat: {text}"]


def pfad_zeigen(pfad: Path, cfg: dict) -> None:
    print("\n".join(pfad_zeilen(pfad, cfg)))


def sicherungen_aufraeumen(wurzel: Path, tage: int, behalten: Path) -> None:
    """Sicherungen anderer Originale im Datenordner, die älter als tage sind, fallen weg (eigene Dateien des Plugins,
    nie in der Ablage). 0 behält alle."""
    if not tage or wurzel.is_symlink() or not wurzel.is_dir():
        return
    grenze = datetime.datetime.now().timestamp() - tage * 86400
    for ordner in wurzel.iterdir():
        if ordner == behalten or ordner.is_symlink() or not ordner.is_dir():
            continue
        dateien = [d for d in ordner.iterdir() if d.is_file() and not d.is_symlink()]
        if dateien and all(d.stat().st_mtime < grenze for d in dateien) and len(dateien) == len(list(ordner.iterdir())):
            for d in dateien:
                d.unlink()
            ordner.rmdir()


def aufbewahren_tage(cfg: dict) -> int:
    block = cfg.get("ablage") if isinstance(cfg.get("ablage"), dict) else {}
    wert = block.get("aufbewahren_tage", AUFBEWAHREN_STANDARD)
    if isinstance(wert, bool) or not isinstance(wert, int) or wert < 0:
        raise kit_basis.abbruch("config.json: ablage.aufbewahren_tage ist eine Zahl von Tagen, 0 schaltet Hinweis und "
                                "Aufräumen ab.", FOLGE)
    return wert


# ---------- Befehle ----------
def kopieren(quelle: Path, ziel: Path) -> str:
    """Kopiert quelle nach ziel und liefert die Prüfsumme dessen, was geschrieben wurde. ziel ist danach eine eigene,
    neue Datei (kein Verweis)."""
    summe = hashlib.sha256()
    fd = os.open(ziel, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    try:
        with open(quelle, "rb") as ein, os.fdopen(fd, "wb", closefd=False) as aus:
            for stueck in iter(lambda: ein.read(1_000_000), b""):
                summe.update(stueck)
                aus.write(stueck)
    finally:
        os.close(fd)
    return summe.hexdigest()


def cmd_holen(cfg: dict, bereich: str, thema: str, angabe: str, neu: bool) -> None:
    quelle = quelle_pruefen(mac_pfad(angabe), cfg)
    ordner = thema_ordner(bereich_ordner(cfg, bereich, anlegen=True), thema, anlegen=True)
    kopie = ordner / quelle.name
    kopien = herkunft_laden()
    eintrag = kopien.get(str(kopie))
    vorhanden = kopie.exists() or kopie.is_symlink()
    if vorhanden:
        if kopie.is_symlink() or not kopie.is_file():
            raise kit_basis.abbruch(f"{kopie.name} in {ordner.name} ist ein Verweis oder keine Datei.", FOLGE)
        if not eintrag or eintrag.get("original") != str(quelle):
            woher = (eintrag.get("original") or "neu angelegt") if eintrag else "ohne bekannte Herkunft"
            raise kit_basis.abbruch(f"{kopie.name} liegt in {ordner.name} schon ({woher}). Ein anderes Thema wählen.",
                                    FOLGE)
        if not neu:
            print(f"Arbeitskopie gibt es schon, darin weiterarbeiten: {kopie}")
            print(f"In Cowork: {cowork_pfad(kopie, cfg)}")
            pfad_zeigen(kopie, cfg)
            print(f"Original: {quelle}")
            if schnell_geaendert(quelle, eintrag.get("stand") or {}):
                print("Achtung: Das Original hat sich seit dem Holen geändert. Übertragen bricht dann ab, mit neu "
                      "frisch holen (nur ohne offene Änderungen).")
            return
        if pruefsumme(kopie) != eintrag.get("kopie_sha256"):
            raise kit_basis.abbruch(f"Die Arbeitskopie {kopie.name} hat Änderungen, die nicht übertragen sind. Erst "
                                    f"übertragen, oder der Nutzer verwirft sie selbst im Finder.", FOLGE)
    vorher = quelle.stat()
    try:
        summe = kopieren(quelle, kopie)
    except OSError as e:
        if not vorhanden:
            try:
                kopie.unlink()  # nur die eigene, halb geschriebene Kopie
            except OSError:
                pass
        raise kit_basis.abbruch(f"Kopieren fehlgeschlagen: {e.strerror or e}.", FOLGE) from None
    kopien[str(kopie)] = {"original": str(quelle), "bereich": bereich, "thema": ordner.name, "geholt": jetzt(),
                          "stand": {"mtime": vorher.st_mtime, "groesse": vorher.st_size, "sha256": summe,
                                    "teile": teile(kopie)},
                          "kopie_sha256": summe, "uebertragen": None}
    herkunft_speichern(kopien)
    print(f"Arbeitskopie: {kopie}")
    print(f"In Cowork: {cowork_pfad(kopie, cfg)}")
    pfad_zeigen(kopie, cfg)
    print(f"Original: {quelle}")
    print(f"Stand des Originals: {zeit_text(vorher.st_mtime)}" + (", frisch geholt" if vorhanden else ""))


def vorlage_kopieren(quelle: Path, ziel: Path) -> str:
    """Vorlage als neue Datei: .potx, .dotx, .xltx mit dem Inhaltstyp der Datei, sonst Byte für Byte. Liefert die
    Prüfsumme."""
    art = VORLAGEN.get(quelle.suffix.lower())
    if not art:
        return kopieren(quelle, ziel)
    try:
        with zipfile.ZipFile(quelle) as ein:
            infos = ein.infolist()
            inhalt = {i.filename: ein.read(i) for i in infos}
    except (zipfile.BadZipFile, OSError) as e:
        raise kit_basis.abbruch(f"{quelle.name} ist keine lesbare Vorlage ({type(e).__name__}).", FOLGE) from None
    typen = inhalt.get("[Content_Types].xml", b"")
    if art[1] not in typen:
        raise kit_basis.abbruch(f"{quelle.name}: Inhaltstyp der Vorlage nicht gefunden.", FOLGE)
    inhalt["[Content_Types].xml"] = typen.replace(art[1], art[2])
    fd = os.open(ziel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "wb") as aus, zipfile.ZipFile(aus, "w") as z:
        for info in infos:
            z.writestr(info, inhalt[info.filename], compress_type=info.compress_type)
    return pruefsumme(ziel)


def ausgang_ordner(kopie: Path) -> Path:
    """Ordner für den Stand beim Anlegen, je Datei der Ablage einer, im Datenordner."""
    wurzel = DATEN_DIR / AUSGANG_ORDNER
    if wurzel.is_symlink():
        raise kit_basis.abbruch(f"{AUSGANG_ORDNER} im Datenordner ist ein Verweis.", FOLGE)
    return wurzel / hashlib.sha256(str(kopie).encode()).hexdigest()[:16]


def ausgang_aufraeumen(kopien: dict) -> None:
    """Stände beim Anlegen, zu denen es keine Datei in der Herkunft mehr gibt, fallen weg (nur im Datenordner)."""
    wurzel = DATEN_DIR / AUSGANG_ORDNER
    if not wurzel.is_dir() or wurzel.is_symlink():
        return
    genutzt = {Path(e["ausgang"]).parent.name for k, e in kopien.items() if e.get("ausgang") and Path(k).is_file()}
    for ordner in wurzel.iterdir():
        if ordner.name in genutzt or ordner.is_symlink() or not ordner.is_dir():
            continue
        for datei in ordner.iterdir():
            if datei.is_file() or datei.is_symlink():
                datei.unlink()
        ordner.rmdir()


def cmd_anlegen(cfg: dict, bereich: str, thema: str, datei: str, vorlage: str) -> None:
    name = dateiname(datei)
    endung = Path(name).suffix.lower()
    if endung not in ENDUNGEN or endung in VORLAGEN:
        raise kit_basis.abbruch(f"datei braucht die Endung eines Dokuments (.pptx, .docx, .xlsx), nicht {name}.", FOLGE)
    ordner = thema_ordner(bereich_ordner(cfg, bereich, anlegen=True), thema, anlegen=True)
    kopie = ordner / name
    kopien = herkunft_laden()
    eintrag = kopien.get(str(kopie))
    if eintrag and kopie.is_file():
        woher = eintrag.get("original") or "neu angelegt"
        raise kit_basis.abbruch(f"{name} ist schon Arbeitskopie in {ordner.name} ({woher}), darin weiterarbeiten.",
                                FOLGE)
    quelle = None
    if vorlage:
        quelle = quelle_pruefen(mac_pfad(vorlage), cfg, aus_ablage=True)
        ziel_endung = VORLAGEN.get(quelle.suffix.lower(), (quelle.suffix.lower(),))[0]
        if ziel_endung != endung:
            raise kit_basis.abbruch(f"Aus {quelle.name} wird eine {ziel_endung}, datei endet auf {endung}.", FOLGE)
        if kopie.exists() or kopie.is_symlink():
            raise kit_basis.abbruch(f"{name} liegt in {ordner.name} schon. Einen anderen Namen wählen, oder ohne "
                                    f"vorlage die vorhandene Datei aufnehmen.", FOLGE)
        summe = vorlage_kopieren(quelle, kopie)
    else:
        if kopie.is_symlink() or not kopie.is_file():
            raise kit_basis.abbruch(f"{name} gibt es in {ordner.name} nicht. Mit vorlage aus einer Vorlage anlegen, oder "
                                    f"die Datei erst dort ablegen.", FOLGE)
        summe = pruefsumme(kopie)
    ausgang = ausgang_ordner(kopie)
    ausgang.mkdir(parents=True, exist_ok=True)
    for alt in ausgang.iterdir():
        if alt.is_file() or alt.is_symlink():
            alt.unlink()
    if pruefsumme_kopieren(kopie, ausgang / name) != summe:
        raise kit_basis.abbruch(f"{name} hat sich beim Anlegen geändert, erneut versuchen.", FOLGE)
    kopien[str(kopie)] = {"original": None, "neu": True, "vorlage": str(quelle) if quelle else None,
                          "bereich": bereich, "thema": ordner.name, "geholt": jetzt(), "ausgang": str(ausgang / name),
                          "stand": None, "kopie_sha256": summe, "uebertragen": None}
    herkunft_speichern(kopien)
    ausgang_aufraeumen(kopien)
    print(f"Neue Datei: {kopie}")
    print(f"In Cowork: {cowork_pfad(kopie, cfg)}")
    pfad_zeigen(kopie, cfg)
    print(f"Vorlage: {quelle}" if quelle else "Aufgenommen, wie sie im Thema liegt")
    print("Kein Original, nicht übertragbar. Weitere Runden darin mit folien_aendern oder excel_skript, nie neu bauen.")


def cmd_liste(cfg: dict, nur: str) -> None:
    kopien = herkunft_laden()
    orte = ablage(cfg)
    if nur and nur not in orte:
        bereich_ordner(cfg, nur)  # bricht mit den vorhandenen Bereichen ab
    tage = aufbewahren_tage(cfg)
    grenze = datetime.datetime.now().timestamp() - tage * 86400
    zeilen, alt = [], 0
    for bereich, ort in orte.items():
        if nur and bereich != nur:
            continue
        if not ort.is_dir() or ort.is_symlink():
            zeilen.append(f"{bereich_text(bereich)}: {ort} (noch leer)")
            continue
        themen = [o for o in sorted(ort.iterdir()) if o.is_dir() and not o.is_symlink() and not o.name.startswith(".")]
        zeilen.append(f"{bereich_text(bereich)}: {ort} ({len(themen)} Themen)")
        for thema in themen:
            dateien = [d for d in sorted(thema.iterdir()) if d.is_file() and not d.is_symlink()
                       and not d.name.startswith((".", "~$"))]
            zuletzt = max((d.stat().st_mtime for d in dateien), default=thema.stat().st_mtime)
            if tage and zuletzt < grenze:
                alt += 1
                zeilen.append(f"- {thema.name} (zuletzt {zeit_text(zuletzt)}, älter als {tage} Tage)")
            else:
                zeilen.append(f"- {thema.name} (zuletzt {zeit_text(zuletzt)})")
            for d in dateien:
                e = kopien.get(str(d.resolve()))
                if not e:
                    zeilen.append(f"  - {d.name}: ohne Herkunft, nicht übertragbar, mit anlegen aufnehmen")
                    continue
                if e.get("neu"):
                    vorlage = f", aus Vorlage {Path(e['vorlage']).name}" if e.get("vorlage") else ""
                    zeilen.append(f"  - {d.name}: neu angelegt{vorlage}, nicht übertragbar")
                    continue
                teile = [f"aus {Path(e['original']).parent.name}"]
                teile.append("geändert, nicht übertragen" if pruefsumme(d) != e.get("kopie_sha256")
                             else ("übertragen" if e.get("uebertragen") else "unverändert"))
                if not Path(e["original"]).is_file():
                    teile.append("Original fehlt am alten Ort")
                elif schnell_geaendert(Path(e["original"]), e.get("stand") or {}):
                    teile.append("Original seit dem Holen geändert")
                zeilen.append(f"  - {d.name}: {', '.join(teile)}")
    if alt:
        zeilen.append(f"{alt} Themen ohne Änderung seit mehr als {tage} Tagen: dem Nutzer das Aufräumen vorschlagen "
                      f"(Skill dateien, references/aufraeumen.md).")
    print("\n".join(zeilen) if zeilen else "Keine Ablage eingerichtet.")


def cmd_herkunft(cfg: dict, bereich: str, thema: str, datei: str) -> None:
    kopie = kopie_pruefen(cfg, bereich, thema, datei)
    e = herkunft_laden().get(str(kopie))
    if not e:
        raise kit_basis.abbruch(f"{kopie.name} hat keine bekannte Herkunft, sie kam nicht über arbeitskopie. Eine neue "
                                f"Datei mit arbeitskopie anlegen aufnehmen.", FOLGE)
    print(f"Arbeitskopie: {kopie}")
    if e.get("neu"):
        print("Neu angelegt: ohne Original, nicht übertragbar")
        if e.get("vorlage"):
            print(f"Vorlage: {e['vorlage']}")
        ausgang = Path(e.get("ausgang") or "")
        if e.get("ausgang") and ausgang.is_file() and not ausgang.is_symlink():
            print(f"Ausgang: {ausgang}")
    else:
        print(f"Original: {e['original']}")
    print(f"Geholt: {e.get('geholt', '')}")


def in_place_schreiben(ziel: Path, quelle: Path) -> None:
    """Inhalt von quelle in die vorhandene Datei ziel: dieselbe Datei, kein Löschen und Neuanlegen, kein Verweis."""
    fd = os.open(ziel, os.O_RDWR | os.O_NOFOLLOW)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("keine normale Datei")
        with open(quelle, "rb") as ein, os.fdopen(fd, "r+b", closefd=False) as aus:
            aus.seek(0)
            for stueck in iter(lambda: ein.read(1_000_000), b""):
                aus.write(stueck)
            aus.truncate()
            aus.flush()
            os.fsync(aus.fileno())
    finally:
        os.close(fd)


def original_pruefen(original: Path, kopie: Path, alt: dict, metadaten: bool):
    """Erwartete Prüfsumme des Originals vor dem Schreiben, oder None: nichts zu tun. Hat sich das Original seit dem
    Holen geändert, bricht es ab. Ausnahme: Nur die Metadaten sind anders (Teile ohne docProps und customXml gleich),
    dann mit metadaten erst nach Ja des Nutzers."""
    erwartet = alt.get("sha256")
    jetzt_summe = pruefsumme(original)
    if jetzt_summe == erwartet:
        return erwartet
    geaendert = teile_vergleich(alt.get("teile"), original)
    zuletzt = zeit_text(original.stat().st_mtime)
    if geaendert == []:
        if pruefsumme(kopie) == erwartet:
            print(f"Arbeitskopie unverändert, am Original nur Metadaten neu, nichts zu übertragen: {original}")
            return None
        if not metadaten:
            raise kit_basis.abbruch(f"Am Original haben sich seit dem Holen nur Metadaten geändert (zuletzt {zuletzt}, "
                                    f"docProps und customXml, etwa Eigenschaften aus SharePoint), der Inhalt ist "
                                    f"gleich. Übertragen ersetzt diese Metadaten durch die der Arbeitskopie. Den Nutzer "
                                    f"fragen, erst nach seinem Ja mit metadaten übertragen.", FOLGE)
        return jetzt_summe
    liste = ""
    if geaendert:
        liste = f" Geändert: {', '.join(geaendert[:12])}" + (f" und {len(geaendert) - 12} weitere"
                                                               if len(geaendert) > 12 else "") + "."
    raise kit_basis.abbruch(f"Das Original hat sich seit dem Holen geändert (zuletzt {zuletzt}), etwa durch andere in "
                            f"SharePoint.{liste} Den Nutzer fragen: neu holen und Änderungen nachziehen, oder er "
                            f"überträgt selbst.", FOLGE)


def cmd_uebertragen(cfg: dict, bereich: str, thema: str, datei: str, ausfuehren: bool,
                    metadaten: bool = False) -> None:
    kopie = kopie_pruefen(cfg, bereich, thema, datei)
    kopien = herkunft_laden()
    e = kopien.get(str(kopie))
    if not e:
        raise kit_basis.abbruch(f"{kopie.name} hat keine bekannte Herkunft, sie kam nicht über arbeitskopie.", FOLGE)
    if e.get("neu") or not e.get("original"):
        raise kit_basis.abbruch(f"{kopie.name} ist neu angelegt und hat kein Original. Wohin sie soll, entscheidet der "
                                f"Nutzer und legt sie selbst dort ab.", FOLGE)
    original = Path(e["original"])
    if original.is_symlink() or not original.is_file():
        raise kit_basis.abbruch(f"Das Original fehlt am alten Ort ({original}), verschoben oder umbenannt. Den Nutzer "
                                f"fragen.", FOLGE)
    if office_offen(original):
        raise kit_basis.abbruch(f"{original.name} ist in Office geöffnet. Erst dort schließen.", FOLGE)
    alt = e.get("stand") or {}
    erwartet = original_pruefen(original, kopie, alt, metadaten)
    if erwartet is None:
        return
    nur_metadaten = erwartet != alt.get("sha256")
    hinweis = " Die Metadaten des Originals (docProps, customXml) ersetzt die Arbeitskopie." if nur_metadaten else ""
    neu = pruefsumme(kopie)
    if neu == erwartet:
        print(f"Arbeitskopie und Original sind gleich, nichts zu übertragen: {original}")
        return
    if not ausfuehren:
        print(f"Vorschau, nichts geändert: {kopie.name} ersetzt den Inhalt von {original}.{hinweis}")
        return
    sicherung = DATEN_DIR / SICHERUNG_ORDNER / hashlib.sha256(str(original).encode()).hexdigest()[:16]
    if sicherung.is_symlink() or (DATEN_DIR / SICHERUNG_ORDNER).is_symlink():
        raise kit_basis.abbruch("Der Ordner für die Sicherung ist ein Verweis.", FOLGE)
    sicherung.mkdir(parents=True, exist_ok=True)
    sicherungen_aufraeumen(sicherung.parent, aufbewahren_tage(cfg), behalten=sicherung)
    alt_datei = sicherung / original.name
    for weg in sicherung.iterdir():  # nur der letzte Stand je Original
        if weg != alt_datei and weg.is_file() and not weg.is_symlink():
            weg.unlink()
    if pruefsumme_kopieren(original, alt_datei) != erwartet:
        raise kit_basis.abbruch("Das Original hat sich gerade geändert.", FOLGE)
    try:
        in_place_schreiben(original, kopie)
    except OSError as fehler:
        try:
            in_place_schreiben(original, alt_datei)
            zurueck = "Der alte Stand ist zurückgeschrieben."
        except OSError:
            zurueck = f"Achtung: Das Original kann halb geschrieben sein, der alte Stand liegt in {alt_datei}."
        raise kit_basis.abbruch(f"Übertragen fehlgeschlagen: {fehler.strerror or fehler}. {zurueck}") from None
    if pruefsumme(original) != neu:
        raise kit_basis.abbruch(f"Nach dem Übertragen weicht das Original von der Arbeitskopie ab. Alter Stand in "
                                f"{alt_datei}.")
    st = original.stat()
    e.update({"stand": {"mtime": st.st_mtime, "groesse": st.st_size, "sha256": neu, "teile": teile(kopie)},
              "kopie_sha256": neu, "uebertragen": jetzt()})
    herkunft_speichern(kopien)
    print(f"Übertragen: {original}")
    pfad_zeigen(original, cfg)
    print(f"Gleiche Datei am selben Ort, Links bleiben. Alter Stand gesichert: {alt_datei}{hinweis}")


def pruefsumme_kopieren(quelle: Path, ziel: Path) -> str:
    if ziel.is_symlink():
        ziel.unlink()
    return kopieren(quelle, ziel)


OEFFNEN = "/usr/bin/open"


def cmd_zeigen(cfg: dict, bereich: str, thema: str, angabe: str, finder: bool) -> None:
    if thema:
        ordner = thema_ordner(bereich_ordner(cfg, bereich), thema)
        pfad = ordner / dateiname(angabe) if angabe else ordner
    elif angabe:
        pfad = mac_pfad(angabe)
    else:
        pfad = bereich_ordner(cfg, bereich)  # der Ordner der Ablage selbst
    if pfad.is_symlink():
        raise kit_basis.abbruch(f"{pfad.name} ist ein Verweis.", FOLGE)
    try:
        echt = pfad.resolve(strict=True)
    except (OSError, RuntimeError):
        raise kit_basis.abbruch(f"Nicht gefunden: {pfad}.", FOLGE) from None
    if not in_ablage(echt, cfg):
        raise kit_basis.abbruch(f"Zeigen nur in der Ablage, nicht {echt.parent}.", FOLGE)
    if VM:  # die VM kann am Mac nichts öffnen: Pfad im Chat nennen, Claude sendet die Datei als Karte
        print(f"In der VM nicht zu öffnen, Pfad im Chat zeigen: {echt}")
        pfad_zeigen(echt, cfg)
        return
    dokument = echt.is_dir() or (echt.is_file() and echt.suffix.lower() in OEFFNEN_ENDUNGEN)
    im_finder = finder or not dokument
    befehl = [os.environ.get("KITS_OEFFNEN", "").strip() or OEFFNEN, *(["-R"] if im_finder else []), str(echt)]
    try:
        lauf = subprocess.run(befehl, capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise kit_basis.abbruch(f"Öffnen nicht möglich: {type(e).__name__}.", FOLGE) from None
    if lauf.returncode != 0:
        raise kit_basis.abbruch(f"Öffnen nicht möglich: {' '.join(lauf.stderr.split())[:200]}.", FOLGE)
    print(f"{'Im Finder gezeigt' if im_finder else 'Geöffnet'}: {echt}")
    pfad_zeigen(echt, cfg)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] and argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    vorn, rest = kit_basis.schalter_vorn(argv, schalter=("--ausfuehren",))
    p = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    p.add_argument("befehl", choices=("liste", "holen", "anlegen", "zeigen", "herkunft", "uebertragen"))
    p.add_argument("--bereich", default="")
    p.add_argument("--thema", default="")
    p.add_argument("--vorlage", default="")
    p.add_argument("--neu", action="store_true")
    p.add_argument("--finder", action="store_true")
    p.add_argument("--metadaten", action="store_true")
    p.add_argument("angabe", nargs="?", default="")
    # Python 3.9 nimmt -- vor dem zweiten Positionsargument nicht an: den Teil dahinter selbst abtrennen
    nach = rest[rest.index("--") + 1:] if "--" in rest else None
    vor = rest[:rest.index("--")] if "--" in rest else rest
    if nach is not None and len(nach) != 1:
        aufruf_falsch(f"Hinter -- genau eine Angabe. {FOLGE}")
    try:
        a = p.parse_args(vor)
    except SystemExit:
        aufruf_falsch(__doc__)
    if nach is not None:
        if a.angabe:
            aufruf_falsch(f"Die Angabe steht hinter --. {FOLGE}")
        a.angabe = nach[0]
    if vorn and a.befehl != "uebertragen":
        aufruf_falsch(f"--ausfuehren gilt nur für uebertragen. {FOLGE}")
    cfg = config()
    if a.befehl == "liste":
        return cmd_liste(cfg, a.bereich)
    if a.befehl == "zeigen":
        return cmd_zeigen(cfg, a.bereich, a.thema, a.angabe, a.finder)
    if not (a.thema and a.angabe):
        aufruf_falsch(f"thema und {'das Original' if a.befehl == 'holen' else 'datei'} angeben. {FOLGE}")
    if a.vorlage and a.befehl != "anlegen":
        aufruf_falsch(f"--vorlage gilt nur für anlegen. {FOLGE}")
    if a.metadaten and a.befehl != "uebertragen":
        aufruf_falsch(f"--metadaten gilt nur für uebertragen. {FOLGE}")
    if a.befehl == "holen":
        return cmd_holen(cfg, a.bereich, a.thema, a.angabe, a.neu)
    if a.befehl == "anlegen":
        return cmd_anlegen(cfg, a.bereich, a.thema, a.angabe, a.vorlage)
    if a.befehl == "herkunft":
        return cmd_herkunft(cfg, a.bereich, a.thema, a.angabe)
    return cmd_uebertragen(cfg, a.bereich, a.thema, a.angabe, "--ausfuehren" in vorn, a.metadaten)


if __name__ == "__main__":
    kit_basis.starten(main, __file__)
