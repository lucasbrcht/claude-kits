"""Werte in einzelne Zellen einer Mappe schreiben, ohne sie mit openpyxl neu zu speichern (excel_zellen).

setzen(pfad, werte, ersetzen) ändert nur das XML der genannten Zellen. Alles andere im Blatt (extLst mit
x14:dataValidation und neuerer bedingter Formatierung, Tabellen, Formeln, Stile) und alle übrigen Teile der Datei
bleiben Byte für Byte, wie sie sind. Zwei Ausnahmen, weil Excel sonst alte Ergebnisse zeigt oder die Datei repariert:
workbook.xml bekommt fullCalcOnLoad, wenn die Mappe Formeln hat, und fällt eine Formel weg, entfällt calcChain.xml (die
Reihenfolge der Berechnung baut Excel neu).

Eintrag in werte: {"blatt": "Plan", "zelle": "B3", "wert": ...} oder {"blatt": "Plan", "tabelle": "Aufgaben",
"zeile": 29, "spalte": "Status", "wert": ...}. zeile ist die Zeilennummer in Excel, nicht die Nummer in der Tabelle.
wert: Text, Zahl, true oder false, null leert die Zelle. Text mit = vorn ist eine Formel (englische Namen, Komma
zwischen den Argumenten). Ein Datum (11.02.2027, 2027-02-11, mit Uhrzeit, auch nur 14:30) wird in einer Zelle mit
Datumsformat ein Datum, sonst bleibt es Text. typ erzwingt text, zahl, datum oder formel.

Das Format der Zelle bleibt. Eine fehlende Zelle übernimmt das Format der Zeile oder Spalte, wie in Excel. Abgelehnt
wird, was nur Excel oder excel_skript sauber ändern kann: Überschriften und Ergebniszeilen von Tabellen (stehen auch im
Teil der Tabelle), Matrixformeln, Ausgangszellen geteilter Formeln, verdeckte Teile verbundener Zellen. Nur
Standardbibliothek.
"""
import datetime
import math
import os
import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET
from xml.parsers import expat
from xml.sax.saxutils import escape

HAUPT = ("http://schemas.openxmlformats.org/spreadsheetml/2006/main", "http://purl.oclc.org/ooxml/spreadsheetml/main")
TYPEN = ("text", "zahl", "datum", "formel")
ZEILEN_MAX, SPALTEN_MAX, TEXT_MAX, FORMEL_MAX = 1048576, 16384, 32767, 8192
ZEIGEN_MAX = 40  # Zellen in der Meldung
LISTE_MAX = 5000  # Zellen einer Auswahlliste, die verglichen werden
TAG_RE = re.compile(rb"<(?:[^<>\"']|\"[^\"]*\"|'[^']*')*>")
ZELLE_RE = re.compile(r"\$?([A-Z]{1,3})\$?([1-9]\d{0,6})")
BEREICH_RE = re.compile(r"(?:(?:'((?:[^']|'')+)'|([^'!:,()\s]+))!)?(\$?[A-Z]{1,3}\$?\d+)(?::(\$?[A-Z]{1,3}\$?\d+))?")
DATUM_RE = re.compile(r"(?:(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})\.(\d{1,2})\.(\d{4}))(?:[T ]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?")
ZEIT_RE = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?")
DATUMSFORMATE = {*range(14, 23), *range(27, 37), *range(45, 48), *range(50, 59)}  # eingebaute numFmtId
STEUER_RE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿\ud800-\udfff]")


class Falsch(Exception):
    """Ein Eintrag geht so nicht. Nichts geschrieben."""


class Formel(Exception):
    """Ein Wert würde eine Formel ersetzen. Nur mit ersetzen."""


# ---------- Adressen ----------
def spalte_zahl(buchstaben: str) -> int:
    n = 0
    for ch in buchstaben:
        n = n * 26 + ord(ch) - 64
    return n


def spalte_text(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def adresse(text: str) -> tuple:
    """(Zeile, Spalte) aus B3 oder $B$3."""
    m = ZELLE_RE.fullmatch(text.strip().upper())
    if not m:
        raise Falsch(f"zelle {text!r} ist keine Adresse wie B3.")
    z, s = int(m.group(2)), spalte_zahl(m.group(1))
    if z > ZEILEN_MAX or s > SPALTEN_MAX:
        raise Falsch(f"zelle {text!r} liegt außerhalb des Blatts.")
    return z, s


def name_von(z: int, s: int) -> str:
    return f"{spalte_text(s)}{z}"


def bereich(ref: str) -> tuple:
    """(Zeile von, Spalte von, Zeile bis, Spalte bis) aus A1 oder A1:C9."""
    teile = ref.replace("$", "").split(":")
    (z1, s1), (z2, s2) = adresse(teile[0]), adresse(teile[-1])
    return min(z1, z2), min(s1, s2), max(z1, z2), max(s1, s2)


def bereiche(sqref: str) -> list:
    """Bereiche einer Liste wie A1 B2:C3, ganze Spalten und anderes Unbekanntes fallen weg."""
    aus = []
    for teil in (sqref or "").split():
        try:
            aus.append(bereich(teil))
        except Falsch:
            continue
    return aus


def drin(z: int, s: int, b: tuple) -> bool:
    return b[0] <= z <= b[2] and b[1] <= s <= b[3]


# ---------- Blatt lesen ----------
class Zelle:
    def __init__(self, zeile, spalte, start, kopf_ende, attr):
        self.zeile, self.spalte, self.start, self.kopf_ende, self.attr = zeile, spalte, start, kopf_ende, attr
        self.ende = kopf_ende
        self.formel, self.formel_attr, self.wert, self.inline, self.ext = None, {}, None, None, b""


class Blatt:
    """Lage der Zeilen und Zellen im XML eines Blatts (Byte-Stellen über expat), dazu alles, was Werte schützt:
    verbundene Zellen, Matrixformeln, Auswahllisten. Zellen nur für die Zeilen in zeilen."""

    def __init__(self, daten: bytes, zeilen):
        kopf = daten[:200]
        kodierung = re.search(rb"encoding\s*=\s*[\"']([\w-]+)", kopf)
        if b"\x00" in kopf or kodierung and kodierung.group(1).lower() not in (b"utf-8", b"utf8", b"us-ascii"):
            raise Falsch("Das Blatt ist nicht in UTF-8 gespeichert, einmal in Excel speichern.")
        self.daten, self.gesucht = daten, set(zeilen)
        self.zeilen, self.zellen = [], {}  # [(Nummer, Start, Ende Kopf, Ende, Attribute)], {Zeile: [Zelle]}
        self.daten_ort = None  # sheetData: [Start, Ende Kopf, Ende]
        self.spalten, self.verbunden, self.matrix, self.listen = [], [], [], []
        self.dimension = None
        self.vorsatz = b""
        self._pfad, self._text, self._zeile, self._zelle, self._liste = [], None, None, None, None
        self._nr = self._sp = 0
        p = expat.ParserCreate(namespace_separator=" ")
        p.buffer_text = True
        p.StartElementHandler, p.EndElementHandler = self._auf, self._zu
        p.CharacterDataHandler = self._zeichen
        p.StartDoctypeDeclHandler = self._doctype
        self._p = p
        try:
            p.Parse(daten, True)
        except expat.ExpatError as x:
            raise Falsch(f"Das Blatt ist nicht lesbar ({x}).") from None
        del self._p
        if self.daten_ort is None:
            raise Falsch("Das Blatt hat keinen Bereich für Zellen.")

    def _doctype(self, *_a):
        raise Falsch("Das Blatt enthält eine DTD, das schreibt Excel nie.")

    def _kopf(self) -> tuple:
        start = self._p.CurrentByteIndex
        return start, TAG_RE.match(self.daten, start).end()

    def _ende(self, kopf_ende: int) -> int:
        """Ende des Elements, das gerade schließt. Bei <c/> ist das der Kopf selbst."""
        if self.daten[kopf_ende - 2:kopf_ende] == b"/>":
            return kopf_ende
        return self.daten.index(b">", self._p.CurrentByteIndex) + 1

    def _auf(self, name, attr):
        ns, _, lokal = name.rpartition(" ")
        haupt = ns in HAUPT
        self._pfad.append(lokal)
        tiefe = len(self._pfad)
        if not haupt:
            if lokal == "dataValidation":
                self._liste = {"type": attr.get("type"), "sqref": "", "quelle": ""}
            elif self._liste is not None and lokal in ("f", "sqref"):
                self._text = ""
            return
        if lokal == "worksheet" and tiefe == 1:
            m = re.match(rb"<([\w.-]+:)?worksheet", self.daten[self._p.CurrentByteIndex:][:100])
            self.vorsatz = (m.group(1) or b"") if m else b""
        elif lokal == "sheetData" and tiefe == 2:
            self.daten_ort = [*self._kopf(), None]
        elif lokal == "row" and tiefe == 3:
            self._nr = int(attr["r"]) if attr.get("r") else self._nr + 1
            self._sp = 0
            self._zeile = [self._nr, *self._kopf(), None, attr]
        elif lokal == "c" and tiefe == 4:
            self._sp = adresse(attr["r"])[1] if attr.get("r") else self._sp + 1
            self._zelle = Zelle(self._nr, self._sp, *(self._kopf() if self._nr in self.gesucht else (0, 0)), attr)
        elif self._zelle is not None and tiefe == 5 and lokal in ("f", "v", "extLst"):
            self._text = ""
            if lokal == "f":
                self._zelle.formel_attr = attr
                if attr.get("t") in ("array", "dataTable") and attr.get("ref"):
                    self.matrix.append(bereich(attr["ref"]))
            elif lokal == "extLst" and self._nr in self.gesucht:
                self._ext = self._kopf()
        elif self._zelle is not None and lokal == "t" and "rPh" not in self._pfad:
            self._text = ""
        elif lokal == "col":
            if attr.get("style"):
                self.spalten.append((int(attr["min"]), int(attr["max"]), attr["style"]))
        elif lokal == "mergeCell" and attr.get("ref"):
            self.verbunden.append(bereich(attr["ref"]))
        elif lokal == "dimension" and tiefe == 2:
            self.dimension = (*self._kopf(), attr.get("ref", ""))
        elif lokal == "dataValidation":
            self._liste = {"type": attr.get("type"), "sqref": attr.get("sqref", ""), "quelle": ""}
        elif self._liste is not None and lokal == "formula1":
            self._text = ""

    def _zeichen(self, text):
        if self._text is not None:
            self._text += text

    def _zu(self, name):
        ns, _, lokal = name.rpartition(" ")
        haupt, tiefe = ns in HAUPT, len(self._pfad)
        eltern = self._pfad[-2] if tiefe > 1 else ""
        self._pfad.pop()
        if self._liste is not None and lokal in ("formula1", "f", "sqref") and self._text is not None:
            if lokal == "sqref":
                self._liste["sqref"] = self._text
            elif lokal == "formula1" or eltern == "formula1":
                self._liste["quelle"] = self._text.strip() or self._liste["quelle"]
            self._text = None
        elif lokal == "dataValidation" and self._liste is not None:
            if self._liste["type"] == "list":
                self.listen.append((bereiche(self._liste["sqref"]), self._liste["quelle"]))
            self._liste = None
        elif not haupt:
            return
        elif self._zelle is not None and lokal in ("f", "v", "t", "extLst") and self._text is not None:
            if lokal == "f":
                self._zelle.formel = self._text
            elif lokal == "v":
                self._zelle.wert = self._text
            elif lokal == "t":
                self._zelle.inline = (self._zelle.inline or "") + self._text
            elif self._nr in self.gesucht:
                self._zelle.ext = self.daten[self._ext[0]:self._ende(self._ext[1])]
            self._text = None
        elif lokal == "c" and tiefe == 4:
            if self._nr in self.gesucht:
                self._zelle.ende = self._ende(self._zelle.kopf_ende)
                self.zellen.setdefault(self._nr, []).append(self._zelle)
            self._zelle = None
        elif lokal == "row" and tiefe == 3:
            self._zeile[3] = self._ende(self._zeile[2])
            self.zeilen.append(tuple(self._zeile))
        elif lokal == "sheetData" and tiefe == 2:
            self.daten_ort[2] = self._ende(self.daten_ort[1])

    def zeile(self, nr: int):
        return next((z for z in self.zeilen if z[0] == nr), None)

    def zelle(self, z: int, s: int):
        return next((c for c in self.zellen.get(z, []) if c.spalte == s), None)

    def stil(self, z: int, s: int) -> str:
        """Stil einer Zelle, einer fehlenden aus Zeile oder Spalte, wie Excel es beim Eintippen tut."""
        c = self.zelle(z, s)
        if c is not None:
            return c.attr.get("s", "0")
        zeile = self.zeile(z)
        if zeile and zeile[4].get("s") and zeile[4].get("customFormat") in ("1", "true"):
            return zeile[4]["s"]
        return next((stil for von, bis, stil in self.spalten if von <= s <= bis), "0")


# ---------- Mappe lesen ----------
def lokal(el) -> str:
    return el.tag.rpartition("}")[2] if isinstance(el.tag, str) else ""


def attribut(el, name: str) -> str:
    """Attribut ohne Rücksicht auf den Namensraum (r:id in den zwei Fassungen von OOXML)."""
    return next((w for k, w in el.attrib.items() if k.rpartition("}")[2] == name and k.startswith("{")), "")


class Mappe:
    def __init__(self, pfad: str):
        self.pfad = pfad
        with zipfile.ZipFile(pfad) as z:
            self.infos = z.infolist()
            self.teile = {i.filename: z.read(i.filename) for i in self.infos}
        self.buch = self._buch_teil()
        wurzel = ET.fromstring(self.teile[self.buch])
        rels = self.rels(self.buch)
        self.blaetter = {s.get("name"): rels.get(attribut(s, "id"), ("", ""))[1]
                         for s in wurzel.iter() if lokal(s) == "sheet"}
        self.ab_1904 = any(lokal(e) == "workbookPr" and e.get("date1904") in ("1", "true") for e in wurzel.iter())
        self.namen = {e.get("name"): (e.text or "").strip() for e in wurzel.iter()
                      if lokal(e) == "definedName" and not e.get("localSheetId")}
        self.kette = next((ziel for typ, ziel in rels.values() if typ.endswith("/calcChain")), "")
        self._texte_teil = next((ziel for typ, ziel in rels.values() if typ.endswith("/sharedStrings")), "")
        self._stile_teil = next((ziel for typ, ziel in rels.values() if typ.endswith("/styles")), "")
        self._texte = self._datumsstile = None
        self._tabellen, self.auswahlen = {}, {}  # je Blatt und je Quelle eines Dropdowns nur einmal lesen

    def _buch_teil(self) -> str:
        for typ, ziel in self.rels("").values():
            if typ.endswith("/officeDocument") and ziel in self.teile:
                return ziel
        raise Falsch("Keine Arbeitsmappe in der Datei.")

    def rels(self, teil: str) -> dict:
        ordner, name = posixpath.split(teil)
        pfad = posixpath.join(ordner, "_rels", name + ".rels")
        aus = {}
        if pfad in self.teile:
            for r in ET.fromstring(self.teile[pfad]):
                ziel = r.get("Target") or ""
                if r.get("TargetMode") != "External":
                    ziel = ziel.lstrip("/") if ziel.startswith("/") else posixpath.normpath(posixpath.join(ordner, ziel))
                    aus[r.get("Id")] = (r.get("Type") or "", ziel)
        return aus

    def blatt_name(self, name: str) -> str:
        if name in self.blaetter:
            treffer = [name]
        else:
            treffer = [b for b in self.blaetter if b.strip().casefold() == name.strip().casefold()]
        if len(treffer) != 1:
            raise Falsch(f"Blatt {name!r} gibt es nicht. Vorhanden: {', '.join(self.blaetter)}.")
        if self.blaetter[treffer[0]] not in self.teile or "/worksheets/" not in "/" + self.blaetter[treffer[0]]:
            raise Falsch(f"Blatt {name!r} hat keine Zellen (Diagrammblatt).")
        return treffer[0]

    def tabellen(self, blatt: str) -> list:
        if blatt in self._tabellen:
            return self._tabellen[blatt]
        aus = self._tabellen[blatt] = []
        for typ, ziel in self.rels(self.blaetter[blatt]).values():
            if typ.endswith("/table") and ziel in self.teile:
                t = ET.fromstring(self.teile[ziel])
                z1, s1, z2, s2 = bereich(t.get("ref"))
                aus.append({"name": t.get("displayName") or t.get("name"), "blatt": blatt, "ref": t.get("ref"),
                            "kopf": z1 + int(t.get("headerRowCount", "1")) - 1, "von": (z1, s1), "bis": (z2, s2),
                            "ende": z2 - int(t.get("totalsRowCount", "0")),
                            "spalten": [ohne_x(c.get("name") or "") for c in t.iter() if lokal(c) == "tableColumn"]})
        return aus

    def texte(self) -> list:
        """[(Text, mit Formaten im Text)] aus sharedStrings.xml."""
        if self._texte is None:
            self._texte = []
            if self._texte_teil in self.teile:
                for si in ET.fromstring(self.teile[self._texte_teil]):
                    laeufe = [k for k in si if lokal(k) == "r"]
                    direkt = [k for k in si if lokal(k) == "t"]
                    text = "".join(t.text or "" for t in direkt)
                    text += "".join(t.text or "" for r in laeufe for t in r if lokal(t) == "t")
                    self._texte.append((ohne_x(text), len(laeufe) > 1))
        return self._texte

    def datumsstil(self, stil: str) -> bool:
        if self._datumsstile is None:
            self._datumsstile = []
            if self._stile_teil in self.teile:
                wurzel = ET.fromstring(self.teile[self._stile_teil])
                eigene = {f.get("numFmtId"): f.get("formatCode") or "" for f in wurzel.iter() if lokal(f) == "numFmt"}
                for xfs in (e for e in wurzel if lokal(e) == "cellXfs"):
                    self._datumsstile = [ist_datumsformat(x.get("numFmtId") or "0", eigene) for x in xfs]
        nr = int(stil or "0")
        return nr < len(self._datumsstile) and self._datumsstile[nr]

    def anzeige(self, c, blatt: Blatt) -> str:
        """Bisheriger Inhalt einer Zelle für die Meldung."""
        if c is None:
            return "leer"
        if c.formel is not None or c.formel_attr:
            return f"={c.formel}" if c.formel else "Formel (geteilt)"
        wert = self.inhalt(c)
        if wert is None:
            return "leer"
        if isinstance(wert, float):
            return self.datum_text(wert) if self.datumsstil(c.attr.get("s", "0")) else zahl_text(wert)
        return kurz(wert)

    def inhalt(self, c):
        """Text, Zahl (float) oder None einer Zelle."""
        art = c.attr.get("t", "n")
        if art == "inlineStr":
            return ohne_x(c.inline or "") or None
        if c.wert in (None, ""):
            return None
        if art == "s":
            texte = self.texte()
            return texte[int(c.wert)][0] if int(c.wert) < len(texte) else None
        if art == "b":
            return "WAHR" if c.wert == "1" else "FALSCH"
        if art in ("str", "e", "d"):
            return c.wert
        try:
            return float(c.wert)
        except ValueError:
            return c.wert

    def datum_text(self, zahl: float) -> str:
        if not self.ab_1904 and zahl < 1 or self.ab_1904 and zahl < 0:
            d = datetime.datetime(2000, 1, 1) + datetime.timedelta(days=zahl % 1)
            return f"{d:%H:%M}"
        try:
            basis = datetime.datetime(1904, 1, 1) if self.ab_1904 else datetime.datetime(1899, 12, 30)
            d = basis + datetime.timedelta(seconds=round(zahl * 86400))
        except (OverflowError, ValueError):
            return zahl_text(zahl)
        return f"{d:%d.%m.%Y %H:%M}" if d.hour or d.minute else f"{d:%d.%m.%Y}"

    def schreiben(self, neu: dict, weg=()):
        """Datei mit den Teilen aus neu und ohne die in weg, alle anderen Teile unverändert und in alter Folge."""
        tmp = self.pfad + ".neu"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for i in self.infos:
                if i.filename not in weg:
                    z.writestr(i, neu.get(i.filename, self.teile[i.filename]))
        os.replace(tmp, self.pfad)


def ist_datumsformat(nr: str, eigene: dict) -> bool:
    if nr not in eigene:
        return int(nr) in DATUMSFORMATE
    code = re.sub(r'"[^"]*"|\\.|_.|\*.|\[(?!h+\]|m+\]|s+\])[^\]]*\]', "", eigene[nr], flags=re.I)
    return "general" not in code.lower() and bool(re.search(r"[dmyhsjt]", code.split(";")[0], re.I))


def ohne_x(text: str) -> str:
    """_x000a_ und Verwandte zurück in Zeichen, so maskiert Excel Steuerzeichen in Texten und Spaltennamen."""
    return re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m.group(1), 16)), text)


def kurz(text: str, maximal: int = 80) -> str:
    text = " ".join(str(text).split())
    return '"' + (text if len(text) <= maximal else text[:maximal] + " [gekürzt]") + '"'


def zahl_text(wert) -> str:
    return str(int(wert)) if float(wert).is_integer() and abs(wert) < 1e15 else repr(float(wert))


# ---------- Neue Werte ----------
def datum_zahl(text: str, ab_1904: bool):
    """Zahl, unter der Excel ein Datum oder eine Uhrzeit speichert, None, wenn text keins ist."""
    text = text.strip()
    m = ZEIT_RE.fullmatch(text)
    if m:
        h, mi, s = (int(x or 0) for x in m.groups())
        return (h * 3600 + mi * 60 + s) / 86400 if h < 24 and mi < 60 and s < 60 else None
    m = DATUM_RE.fullmatch(text)
    if not m:
        return None
    j, mo, t = (int(x) for x in (m.group(1, 2, 3) if m.group(1) else (m.group(6), m.group(5), m.group(4))))
    try:
        d = datetime.datetime(j, mo, t, *(int(x or 0) for x in m.group(7, 8, 9)))
    except ValueError:
        return None
    if d < (datetime.datetime(1904, 1, 1) if ab_1904 else datetime.datetime(1900, 3, 1)):
        return None  # davor zählt Excel einen Tag, den es nie gab
    delta = d - (datetime.datetime(1904, 1, 1) if ab_1904 else datetime.datetime(1899, 12, 30))
    return delta.days + delta.seconds / 86400 if delta.seconds else delta.days


def xml_text(text: str) -> bytes:
    """Text für <t> und <f>: Literale wie _x0041_ maskiert, Steuerzeichen lehnt wert_xml vorher ab."""
    return escape(text).encode("utf-8")


def wert_xml(wert, typ: str, datumsformat: bool, ab_1904: bool, v: bytes) -> tuple:
    """(Attribut t, Inhalt der Zelle, Art, Anzeige). v ist der Vorsatz der Elemente (meist leer)."""
    if typ and typ not in TYPEN:
        raise Falsch(f"typ {typ!r} gibt es nicht, möglich: {', '.join(TYPEN)}.")
    if wert is None:
        return b"", b"", "leer", "leer"
    if isinstance(wert, bool):
        if typ:
            raise Falsch("true und false gehen nur ohne typ.")
        return b"b", b"<%sv>%d</%sv>" % (v, wert, v), "wahrheit", "WAHR" if wert else "FALSCH"
    if isinstance(wert, (int, float)):
        if typ == "text":
            wert = zahl_text(wert)
        elif typ in ("datum", "formel"):
            raise Falsch(f"typ {typ} braucht einen Text.")
        elif not math.isfinite(wert):
            raise Falsch("wert ist keine endliche Zahl.")
        else:
            return b"", b"<%sv>%s</%sv>" % (v, repr(wert).encode(), v), "zahl", zahl_text(wert)
    if not isinstance(wert, str):
        raise Falsch("wert muss Text, Zahl, true, false oder null sein.")
    if STEUER_RE.search(wert):
        raise Falsch("wert enthält Steuerzeichen.")
    if typ == "zahl":
        try:
            zahl = float(wert)
        except ValueError:
            zahl = math.nan
        if not math.isfinite(zahl):
            raise Falsch(f"{wert!r} ist keine Zahl (ohne Tausenderpunkt, Punkt vor den Nachkommastellen).")
        return b"", b"<%sv>%s</%sv>" % (v, repr(zahl).encode(), v), "zahl", zahl_text(zahl)
    if typ == "formel" or not typ and wert.startswith("=") and len(wert) > 1:
        formel = wert[1:] if wert.startswith("=") else wert
        if not formel.strip() or len(formel) > FORMEL_MAX:
            raise Falsch(f"Formel leer oder länger als {FORMEL_MAX} Zeichen.")
        if ";" in re.sub(r"\"[^\"]*\"|'[^']*'|\{[^}]*\}", "", formel):
            raise Falsch("Formel mit Semikolon: englische Namen und Komma zwischen den Argumenten nehmen, etwa "
                         "=IF(A1>0,1,0).")
        return b"", b"<%sf>%s</%sf>" % (v, xml_text(formel), v), "formel", "=" + formel
    if typ == "datum" or not typ and datumsformat:
        zahl = datum_zahl(wert, ab_1904)
        if zahl is not None:
            if not datumsformat:
                raise Falsch("Die Zelle hat kein Datumsformat, das Datum erschiene als Zahl. Mit typ text eintragen "
                             "oder das Format vorher setzen.")
            return b"", b"<%sv>%s</%sv>" % (v, repr(zahl).encode(), v), "datum", wert.strip()
        if typ:
            raise Falsch(f"{wert!r} ist kein Datum wie 11.02.2027, 2027-02-11 14:30 oder 14:30.")
    if wert == "":
        return b"", b"", "leer", "leer"
    text = wert.replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > TEXT_MAX:
        raise Falsch(f"Text länger als {TEXT_MAX} Zeichen.")
    text_x = re.sub(r"_(?=x[0-9A-Fa-f]{4}_)", "_x005F_", text)
    inhalt = b'<%sis><%st xml:space="preserve">%s</%st></%sis>' % (v, v, xml_text(text_x), v, v)
    return b"inlineStr", inhalt, "text", kurz(text)


# ---------- Ziel je Eintrag ----------
def ziel_von(mappe: Mappe, e: dict) -> tuple:
    """(Blatt, Zeile, Spalte) eines Eintrags."""
    blatt = e.get("blatt")
    if blatt is not None and not isinstance(blatt, str):
        raise Falsch("blatt muss ein Text sein.")
    if e.get("zelle") is not None:
        if not blatt:
            raise Falsch("blatt fehlt.")
        if not isinstance(e["zelle"], str) or any(e.get(k) is not None for k in ("tabelle", "zeile", "spalte")):
            raise Falsch("entweder zelle oder tabelle, zeile und spalte angeben.")
        return (mappe.blatt_name(blatt), *adresse(e["zelle"]))
    tabelle, zeile, spalte = e.get("tabelle"), e.get("zeile"), e.get("spalte")
    if not isinstance(tabelle, str) or not isinstance(spalte, str) or isinstance(zeile, bool) \
            or not isinstance(zeile, int):
        raise Falsch("zelle fehlt, oder tabelle (Name), zeile (Nummer in Excel) und spalte (Überschrift).")
    blaetter = [mappe.blatt_name(blatt)] if blatt else [b for b, teil in mappe.blaetter.items()
                                                        if "/worksheets/" in "/" + teil and teil in mappe.teile]
    alle = [t for b in blaetter for t in mappe.tabellen(b)]
    t = next((t for t in alle if t["name"].casefold() == tabelle.strip().casefold()), None)
    if t is None:
        raise Falsch(f"Tabelle {tabelle!r} gibt es nicht. Vorhanden: {', '.join(t['name'] for t in alle) or 'keine'}.")

    def glatt(s):
        return " ".join(s.split()).casefold()
    treffer = [i for i, n in enumerate(t["spalten"]) if n == spalte] or \
              [i for i, n in enumerate(t["spalten"]) if glatt(n) == glatt(spalte)]
    if len(treffer) != 1:
        raise Falsch(f"Spalte {spalte!r} in Tabelle {t['name']} "
                     + ("mehrdeutig, zelle angeben." if treffer else
                        f"gibt es nicht. Vorhanden: {', '.join(' '.join(n.split()) for n in t['spalten'])}."))
    if not t["kopf"] < zeile <= t["ende"]:
        raise Falsch(f"Zeile {zeile} gehört nicht zu den Daten der Tabelle {t['name']} "
                     f"(Zeilen {t['kopf'] + 1} bis {t['ende']} in Excel).")
    return t["blatt"], zeile, t["von"][1] + treffer[0]


def schutz(blatt: Blatt, tabellen: list, z: int, s: int):
    """Falsch, wenn ein Wert an dieser Stelle die Datei beschädigen oder unsichtbar bleiben würde."""
    for t in tabellen:
        if t["von"][1] <= s <= t["bis"][1]:
            if t["von"][0] <= z <= t["kopf"]:
                raise Falsch(f"Überschrift der Tabelle {t['name']}, ihr Name steht auch in der Tabelle selbst: "
                             "excel_skript nehmen.")
            if t["ende"] < z <= t["bis"][0]:
                raise Falsch(f"Ergebniszeile der Tabelle {t['name']}: in Excel oder mit excel_skript ändern.")
    for b in blatt.verbunden:
        if drin(z, s, b) and (z, s) != b[:2]:
            raise Falsch(f"gehört zu verbundenen Zellen, der Wert steht in {name_von(*b[:2])}.")
    if any(drin(z, s, b) for b in blatt.matrix):
        raise Falsch("gehört zu einer Matrixformel oder Datentabelle: in Excel ändern.")
    c = blatt.zelle(z, s)
    if c is not None and c.formel_attr.get("t") == "shared" and c.formel_attr.get("ref") not in (None, name_von(z, s)):
        raise Falsch(f"Formel der Zelle gilt auch für {c.formel_attr['ref']}: in Excel oder mit excel_skript ändern.")


def auswahl(mappe: Mappe, blatt_name: str, quelle: str):
    """Erlaubte Werte einer Auswahlliste als Liste von Texten, None, wenn sie sich nicht auflösen lässt."""
    if quelle.startswith('"') and quelle.endswith('"'):
        return [w.strip() for w in quelle[1:-1].replace('""', '"').split(",")]
    m = BEREICH_RE.fullmatch(mappe.namen.get(quelle, quelle).lstrip("="))
    if not m:
        return None
    name = (m.group(1) or m.group(2) or blatt_name).replace("''", "'")
    teil = mappe.blaetter.get(name)
    if teil not in mappe.teile:
        return None
    b = bereich(m.group(3) + (":" + m.group(4) if m.group(4) else ""))
    if (b[2] - b[0] + 1) * (b[3] - b[1] + 1) > LISTE_MAX:
        return None
    quelle_blatt = Blatt(mappe.teile[teil], range(b[0], b[2] + 1))
    werte = [mappe.inhalt(c) for z in range(b[0], b[2] + 1) for c in quelle_blatt.zellen.get(z, []) if drin(z, c.spalte, b)]
    return [zahl_text(w) if isinstance(w, float) else str(w).strip() for w in werte if w is not None]


def hinweise(mappe: Mappe, name: str, blatt: Blatt, tabellen: list, z: int, s: int, art: str, wert) -> list:
    aus, c = [], blatt.zelle(z, s)
    if art in ("text", "zahl"):
        text = zahl_text(wert) if isinstance(wert, (int, float)) else str(wert).strip()
        for orte, quelle in blatt.listen:
            if any(drin(z, s, b) for b in orte):
                if (name, quelle) not in mappe.auswahlen:
                    mappe.auswahlen[(name, quelle)] = auswahl(mappe, name, quelle)
                erlaubt = mappe.auswahlen[(name, quelle)]
                if erlaubt is None:
                    aus.append(f"Zelle hat ein Dropdown (Quelle {quelle}), prüfen, ob der Wert darin steht")
                elif text not in erlaubt:
                    aus.append("Wert steht nicht im Dropdown der Zelle, erlaubt: " + ", ".join(erlaubt[:15]))
    if art == "text" and c is not None:
        if c.attr.get("t") == "s" and c.wert and int(c.wert) < len(mappe.texte()) and mappe.texte()[int(c.wert)][1]:
            aus.append("Formate einzelner Wörter im alten Text entfallen")
        if c.attr.get("t", "n") == "n" and c.wert and re.fullmatch(r"-?[\d.,]+", str(wert).strip()):
            aus.append("vorher eine Zahl, jetzt als Text eingetragen")
    if art != "leer" and any(t["bis"][0] + 1 == z and t["von"][1] <= s <= t["bis"][1] for t in tabellen):
        aus.append("Zeile liegt unter der Tabelle und gehört nicht zu ihr")
    return aus


# ---------- XML ändern ----------
def zelle_xml(blatt: Blatt, z: int, s: int, stil: str, t: bytes, inhalt: bytes) -> bytes:
    """Ersatz für eine Zelle. Attribute einer vorhandenen bleiben, außer Typ und Verweisen auf Metadaten."""
    v, c = blatt.vorsatz, blatt.zelle(z, s)
    if c is not None:
        kopf = blatt.daten[c.start:c.kopf_ende]
        kopf = re.sub(rb"\s(?:t|cm|vm)\s*=\s*(?:\"[^\"]*\"|'[^']*')", b"", kopf)
        kopf = re.sub(rb"\s*/?>$", b"", kopf)
        inhalt += c.ext
    else:
        kopf = b'<%sc r="%s"' % (v, name_von(z, s).encode()) + (b' s="%s"' % stil.encode() if stil != "0" else b"")
    kopf += b' t="%s"' % t if t else b""
    return kopf + (b">" + inhalt + b"</%sc>" % v if inhalt else b"/>")


def blatt_aendern(blatt: Blatt, neu: dict) -> bytes:
    """XML des Blatts mit neu {(Zeile, Spalte): XML der Zelle}. Ersetzt oder fügt an der richtigen Stelle ein."""
    v, daten, schnitte = blatt.vorsatz, blatt.daten, []  # [(von, bis, Ersatz)]
    frei = {}  # {Zeile: [(Spalte, XML)]} für Zellen, die es noch nicht gibt
    for (z, s), xml in sorted(neu.items()):
        c = blatt.zelle(z, s)
        if c is not None:
            schnitte.append((c.start, c.ende, xml))
        else:
            frei.setdefault(z, []).append((s, xml))
    ohne_zeile = {}  # {Stelle: XML neuer Zeilen}
    for z, zellen in sorted(frei.items()):
        zeile = blatt.zeile(z)
        if zeile is None:
            danach = min((y for y in blatt.zeilen if y[0] > z), default=None)
            stelle = danach[1] if danach else -1
            ohne_zeile[stelle] = ohne_zeile.get(stelle, b"") + b'<%srow r="%d">' % (v, z) \
                + b"".join(x for _s, x in zellen) + b"</%srow>" % v
            continue
        _nr, start, kopf_ende, ende, _attr = zeile
        kopf = re.sub(rb"\sspans\s*=\s*(?:\"[^\"]*\"|'[^']*')", b"", daten[start:kopf_ende])  # nur ein Hinweis für Excel
        if daten[kopf_ende - 2:kopf_ende] == b"/>":
            schnitte.append((start, ende, re.sub(rb"\s*/>$", b">", kopf) + b"".join(x for _s, x in zellen)
                             + b"</%srow>" % v))
            continue
        schnitte.append((start, kopf_ende, kopf))
        stellen = {}
        for s, xml in zellen:
            rechts = min((c.start for c in blatt.zellen.get(z, []) if c.spalte > s), default=None)
            stelle = rechts if rechts is not None else daten.rindex(b"</", start, ende)
            stellen[stelle] = stellen.get(stelle, b"") + xml
        schnitte += [(stelle, stelle, xml) for stelle, xml in stellen.items()]
    start, kopf_ende, ende = blatt.daten_ort
    if daten[kopf_ende - 2:kopf_ende] == b"/>":
        if ohne_zeile:
            schnitte.append((start, ende, b"<%ssheetData>" % v + ohne_zeile[-1] + b"</%ssheetData>" % v))
    else:
        schnitte += [(p, p, xml) if p >= 0 else (daten.rindex(b"</", start, ende),) * 2 + (xml,)
                     for p, xml in ohne_zeile.items()]
    if frei and blatt.dimension and blatt.dimension[2]:
        z1, s1, z2, s2 = bereich(blatt.dimension[2])
        orte = [(z, s) for z, zellen in frei.items() for s, _x in zellen]
        ref = f"{name_von(min(z1, *(z for z, _s in orte)), min(s1, *(s for _z, s in orte)))}:" \
              f"{name_von(max(z2, *(z for z, _s in orte)), max(s2, *(s for _z, s in orte)))}"
        kopf = daten[blatt.dimension[0]:blatt.dimension[1]]
        schnitte.append((blatt.dimension[0], blatt.dimension[1],
                         re.sub(rb"(\sref\s*=\s*)(?:\"[^\"]*\"|'[^']*')", rb'\g<1>"' + ref.encode() + b'"', kopf)))
    aus, stelle = [], 0
    for von, bis, ersatz in sorted(schnitte, key=lambda x: x[:2]):
        aus += [daten[stelle:von], ersatz]
        stelle = bis
    return b"".join(aus) + daten[stelle:]


def neu_rechnen(daten: bytes) -> bytes:
    """workbook.xml mit fullCalcOnLoad: Excel rechnet beim Öffnen alles neu, statt gespeicherte Ergebnisse zu zeigen."""
    m = re.search(rb"<(?:[\w.-]+:)?calcPr\b(?:[^<>\"']|\"[^\"]*\"|'[^']*')*>", daten)
    if m:
        tag = re.sub(rb"\sfullCalcOnLoad\s*=\s*(?:\"[^\"]*\"|'[^']*')", b"", m.group(0))
        tag = re.sub(rb"(calcPr)\b", rb'\1 fullCalcOnLoad="1"', tag, count=1)
        return daten[:m.start()] + tag + daten[m.end():]
    stellen = list(re.finditer(rb"</([\w.-]+:)?(?:sheets|functionGroups|externalReferences|definedNames)\s*>", daten))
    if not stellen:
        return daten
    m = stellen[-1]
    return daten[:m.end()] + b'<%scalcPr fullCalcOnLoad="1"/>' % (m.group(1) or b"") + daten[m.end():]


def ohne_element(daten: bytes, name: bytes, attr: bytes, wert: bytes) -> bytes:
    """Daten ohne das leere Element name, dessen Attribut attr auf wert endet (Inhaltstyp, Beziehung)."""
    for m in re.finditer(rb"<(?:[\w.-]+:)?" + name + rb"\b(?:[^<>\"']|\"[^\"]*\"|'[^']*')*?(?:/>|>\s*</(?:[\w.-]+:)?"
                         + name + rb"\s*>)", daten):
        if re.search(rb"\s" + attr + rb"\s*=\s*[\"'][^\"']*" + re.escape(wert) + rb"[\"']", m.group(0)):
            return daten[:m.start()] + daten[m.end():]
    return daten


def setzen(pfad: str, werte: list, ersetzen: bool = False) -> list:
    """Werte in die Mappe schreiben, alle oder keinen. Meldung je Zelle mit altem und neuem Inhalt und Hinweisen.
    ersetzen lässt zu, dass ein Wert eine Formel ersetzt, sonst Formel."""
    mappe = Mappe(pfad)
    fehler, ziele = [], {}
    for nr, e in enumerate(werte, 1):
        try:
            if not isinstance(e, dict):
                raise Falsch("ist kein Objekt.")
            fremd = set(e) - {"blatt", "zelle", "tabelle", "zeile", "spalte", "wert", "typ"}
            if fremd or "wert" not in e:
                raise Falsch(f"unbekannt: {', '.join(sorted(fremd))}." if fremd else "wert fehlt.")
            ort = ziel_von(mappe, e)
            if ort in ziele:
                raise Falsch(f"{ort[0]}!{name_von(*ort[1:])} steht zweimal in der Liste.")
            ziele[ort] = (nr, e)
        except Falsch as x:
            fehler.append(f"Eintrag {nr}: {x}")
    je_blatt = {}
    for (name, z, s), (nr, e) in ziele.items():
        je_blatt.setdefault(name, {})[(z, s)] = (nr, e)
    meldungen, formeln, neu, formel_weg, formel_neu = [], [], {}, False, False
    for name, eintraege in je_blatt.items():
        teil = mappe.blaetter[name]
        try:
            blatt = Blatt(mappe.teile[teil], {z for z, _s in eintraege})
        except Falsch as x:
            fehler.append(f"Blatt {name}: {x}")
            continue
        tabellen, xml = mappe.tabellen(name), {}
        for (z, s), (nr, e) in sorted(eintraege.items()):
            ort, c, stil = f"{name}!{name_von(z, s)}", blatt.zelle(z, s), blatt.stil(z, s)
            try:
                schutz(blatt, tabellen, z, s)
                t, inhalt, art, anzeige = wert_xml(e["wert"], e.get("typ") or "", mappe.datumsstil(stil), mappe.ab_1904,
                                                   blatt.vorsatz)
            except Falsch as x:
                fehler.append(f"Eintrag {nr} ({ort}): {x}")
                continue
            alt = mappe.anzeige(c, blatt)
            war_formel = c is not None and (c.formel is not None or bool(c.formel_attr))
            if war_formel and art != "formel":
                formeln.append(f"{ort}: {alt}")
                formel_weg = True
            formel_neu |= art == "formel"
            if c is None and art == "leer":
                continue
            xml[(z, s)] = zelle_xml(blatt, z, s, stil, t, inhalt)
            meldungen.append(f"{ort}: {alt} -> {anzeige}")
            meldungen += [f"  HINWEIS  {h}" for h in hinweise(mappe, name, blatt, tabellen, z, s, art, e["wert"])]
        if xml:
            neu[teil] = blatt_aendern(blatt, xml)
    if fehler:
        raise Falsch("\n".join(fehler))
    if formeln and not ersetzen:
        raise Formel("\n".join(formeln))
    if not neu:
        return ["Zellen schon leer."]
    weg = []
    if formel_neu or any(re.search(rb"<(?:[\w.-]+:)?f[\s/>]", mappe.teile[t]) for t in mappe.blaetter.values()
                         if t in mappe.teile):
        neu[mappe.buch] = neu_rechnen(mappe.teile[mappe.buch])
    if formel_weg and mappe.kette in mappe.teile:
        weg = [mappe.kette]
        typen, ordner = "[Content_Types].xml", posixpath.split(mappe.buch)
        rels = posixpath.join(ordner[0], "_rels", ordner[1] + ".rels")
        neu[typen] = ohne_element(mappe.teile[typen], b"Override", b"PartName", b"/" + mappe.kette.encode())
        neu[rels] = ohne_element(mappe.teile[rels], b"Relationship", b"Type", b"/calcChain")
    mappe.schreiben(neu, weg)
    mehr = len(meldungen) - ZEIGEN_MAX
    return meldungen[:ZEIGEN_MAX] + ([f"und {mehr} weitere Zeilen"] if mehr > 0 else [])
