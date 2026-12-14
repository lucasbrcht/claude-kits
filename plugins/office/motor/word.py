"""Word-Dokumente lesen (word_lesen) und in der Arbeitskopie ändern (word_aendern), direkt im XML.

Aufruf (der Server gibt die Pfade vor):
  word.py lesen <Datei.docx> [--absaetze 3,10-20] [--suche <Text>] [--voll]
      Nennt jeden Absatz mit Nummer, Formatvorlage und Text, in Tabellen mit Ort [T1 Z2 S3], dazu Kopf- und Fußzeilen,
      Fußnoten (Nummern wie header1:2) und Kommentare. Leere Absätze zählen mit, stehen aber nicht in der Ausgabe.
  word.py aendern <auftrag.json> <Arbeitskopie.docx> --zustand <Ordner> [--original <Original>] [--ueberschreiben]
      Eine Runde (stand.py): meldet Änderungen von Hand seit der letzten Runde, ändert eine Kopie im Temp-Ordner und
      schreibt sie nur zurück, wenn keine Änderung von Hand verloren ginge, sonst HALT. Danach die geänderten Absätze.
      Der Auftrag hat aenderungen (Liste) und optional skript (Pfad zu Code mit umbau(doc)).
Rückgabewert 0, 1 bei HALT oder einem Eintrag, der nicht geht (dann ist nichts geschrieben), 2 bei falschem Aufruf.

Einträge, absatz ist die Nummer aus word_lesen. Alle Nummern gelten für den Stand vor der Runde:
  {"absatz": 12, "alt": "bis Mai", "neu": "bis Juni"}        Stelle ersetzen, das Format der Stelle bleibt. Ohne absatz
                                                             muss alt im Haupttext genau einmal vorkommen
  {"alt": "Firma A", "neu": "Firma B", "alle": true}         alle Stellen im Dokument
  {"absatz": 12, "alt": "Anfang", "danach": ["Text", "Text"], "wie": 14}   neue Absätze nach 12, Format wie Absatz 14,
                                                             ohne wie das von 12
  {"absatz": 12, "alt": "Anfang", "loeschen": true}          ganzen Absatz löschen
  {"absatz": 30, "alt": "Anfang", "zeile_danach": ["A", "B"]}   neue Tabellenzeile unter der Zeile mit Absatz 30
  {"absatz": 30, "alt": "Anfang", "zeile_loeschen": true}    Tabellenzeile löschen
Bei danach, loeschen und den Zeilen ist alt der Anfang des Absatzes: So trifft eine veraltete Nummer nie den falschen.

Stand für stand.py (merkmale): Word hat keine festen Adressen wie Excel. Jeder Absatz bekommt deshalb eine Kennung, die
über die Runden mitwandert (kennungen): Der neue Stand wird mit dem letzten abgeglichen, gleiche Texte behalten ihre
Kennung, auch wenn davor Absätze dazukamen. Was Word beim Speichern selbst ändert (rsid, Sprache, Prüfmarken, Aufteilung
in Läufe), zählt nicht.
"""
import copy
import difflib
import json
import os
import re
import sys
import uuid
import zipfile
from collections import defaultdict

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ENDUNGEN = (".docx", ".docm")
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
w = "{%s}" % W
MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
HAUPT = "word/document.xml"
# Ort der Merkmale und Muster der Teile, in dieser Reihenfolge auch in word_lesen
ORTE = (("Haupttext", r"word/document\.xml"), ("Kopfzeile", r"word/header\d*\.xml"),
        ("Fußzeile", r"word/footer\d*\.xml"), ("Fußnote", r"word/footnotes\.xml"), ("Endnote", r"word/endnotes\.xml"))
KURZ = 300  # Zeichen je Absatz in word_lesen ohne voll
LANG = 20  # ab so vielen Zeichen gilt ein Text als eindeutig genug, um ein Wiederauftauchen zu melden
# Setzt Word beim Speichern selbst, zählt nicht als Änderung
FLUECHTIG = {"lang", "noProof", "proofErr", "lastRenderedPageBreak", "cnfStyle", "tcW", "tblW", "tblLook", "tblInd",
             "rsid", "webHidden", "divId"}
OBJEKTE = {"drawing", "pict", "object", "hyperlink", "fldSimple", "footnoteReference", "endnoteReference",
           "commentReference", "ins", "del", "moveFrom", "moveTo", "sdt", "oMath"}
ARTEN = {"text": "Text", "format": "Format", "inhalt": "Bilder, Felder, Kommentare oder Nachverfolgung",
         "seite": "Seiteneinrichtung", "vorlage": "Formatvorlage", "kommentare": "Kommentare"}


class Falsch(Exception):
    """Ein Eintrag geht nicht, nichts wird geschrieben."""


def _etree():
    from lxml import etree  # nur im Motor (.venv)
    return etree


def lokal(el) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


class Dokument:
    """Die Teile eines Dokuments. xml(name) liefert die Wurzel eines XML-Teils zum Ändern, daten[name] die Bytes.
    speichern schreibt nur Teile neu, die sich geändert haben, alle anderen bleiben Byte für Byte gleich."""

    def __init__(self, pfad: str):
        with zipfile.ZipFile(pfad) as z:
            self.infos = z.infolist()
            self.daten = {i.filename: z.read(i) for i in self.infos}
        if HAUPT not in self.daten:
            raise Falsch("Kein Word-Dokument: word/document.xml fehlt.")
        self._wurzeln, self._stand = {}, {}

    def xml(self, name: str):
        if name not in self._wurzeln:
            etree = _etree()
            parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
            self._wurzeln[name] = etree.fromstring(self.daten[name], parser)
            self._stand[name] = etree.tostring(self._wurzeln[name])
        return self._wurzeln[name]

    def teile(self, muster: str) -> list:
        """Passende Teile in der Reihenfolge ihrer Nummer (header2 vor header10)."""
        return sorted((n for n in self.daten if re.fullmatch(muster, n)),
                      key=lambda n: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", n)])

    def speichern(self, pfad: str):
        etree = _etree()
        for name, wurzel in self._wurzeln.items():
            if etree.tostring(wurzel) != self._stand[name]:
                self.daten[name] = etree.tostring(wurzel, xml_declaration=True, encoding="UTF-8", standalone=True)
        bekannt = {i.filename for i in self.infos}
        with zipfile.ZipFile(pfad, "w", zipfile.ZIP_DEFLATED) as z:
            for info in self.infos:
                if info.filename in self.daten:
                    z.writestr(info, self.daten[info.filename], compress_type=info.compress_type)
            for name in self.daten:
                if name not in bekannt:
                    z.writestr(name, self.daten[name])


# ---------- Absätze und Text ----------
def absaetze(wurzel) -> list:
    """Alle Absätze in der Reihenfolge des Dokuments, auch in Tabellen und Textfeldern, ohne die Doppel in
    mc:Fallback."""
    return [p for p in wurzel.iter(w + "p") if not any(a.tag == MC_FALLBACK for a in p.iterancestors())]


def _eigen(p, el) -> bool:
    """el gehört zu p selbst, nicht zu einem Textfeld darin, und ist nicht gelöscht (Nachverfolgung)."""
    for a in el.iterancestors():
        if a is p:
            return True
        if a.tag in (w + "p", w + "del", w + "moveFrom", MC_FALLBACK):
            return False
    return False


ZEICHEN = {w + "tab": "\t", w + "br": "\n", w + "cr": "\n", w + "noBreakHyphen": "-"}


def stuecke(p) -> list:
    """[(Element, Text)] der sichtbaren Textstellen eines Absatzes, Tabulator und Umbruch als ein Zeichen."""
    aus = []
    for el in p.iter(w + "t", *ZEICHEN):
        if el.getparent().tag == w + "r" and _eigen(p, el):  # w:tab steht auch in w:tabs, dort ist es kein Zeichen
            aus.append((el, (el.text or "") if el.tag == w + "t" else ZEICHEN[el.tag]))
    return aus


def text_von(p) -> str:
    return "".join(t for _e, t in stuecke(p))


def in_feldern(wurzel) -> set:
    """Textstellen, die das Ergebnis eines Felds sind (Verzeichnis, Verweis, Datum): Word ersetzt sie beim
    Aktualisieren."""
    aus, tiefe = set(), []
    for el in wurzel.iter(w + "fldChar", w + "t"):
        if el.tag == w + "t":
            if any(tiefe) or any(a.tag == w + "fldSimple" for a in el.iterancestors()):
                aus.add(el)
            continue
        art = el.get(w + "fldCharType")
        if art == "begin":
            tiefe.append(False)
        elif art == "separate" and tiefe:
            tiefe[-1] = True
        elif art == "end" and tiefe:
            tiefe.pop()
    return aus


def _vorfahr(el, name: str):
    return next((a for a in el.iterancestors() if a.tag == w + name), None)


def vorlagen(doc) -> dict:
    """{Kennung: Name} der Formatvorlagen."""
    if "word/styles.xml" not in doc.daten:
        return {}
    aus = {}
    for s in doc.xml("word/styles.xml").iter(w + "style"):
        name = s.find(w + "name")
        aus[s.get(w + "styleId")] = name.get(w + "val") if name is not None else s.get(w + "styleId")
    return aus


def vorlage_von(p) -> str:
    el = p.find(f"{w}pPr/{w}pStyle")
    return el.get(w + "val") if el is not None else ""


# ---------- Merkmale für stand.py ----------
NAMEN = {}  # Kennung: (Nummer, Textanfang) aus den letzten Läufen von merkmale, für die Meldungen
DA, NEU = set(), set()  # Kennungen im zuletzt gelesenen Stand, davon neu gegenüber dem Bezug


def _rein(el) -> bytes:
    """Element ohne das, was Word beim Speichern selbst setzt."""
    etree = _etree()
    k = copy.deepcopy(el)
    for e in list(k.iter()):
        if e is not k and lokal(e) in FLUECHTIG and e.getparent() is not None:
            e.getparent().remove(e)
            continue
        for a in [a for a in e.attrib if "rsid" in a or a.endswith(("}paraId", "}textId", "}hint"))]:
            del e.attrib[a]
    return etree.tostring(k, method="c14n", exclusive=True, with_tail=False) if len(k) or k.attrib else b""


def _format(p) -> list:
    """Absatzformat und Folge der Zeichenformate, gleiche Läufe hintereinander zählen einmal (Word teilt sie beim
    Speichern anders auf). Der erste Absatz einer Zelle trägt das Format von Zelle, Zeile und Tabelle mit."""
    aus = []
    ppr = p.find(w + "pPr")
    if ppr is not None:
        ppr = copy.deepcopy(ppr)
        for name in ("rPr", "sectPr"):
            for e in ppr.findall(w + name):
                ppr.remove(e)
        aus.append(_rein(ppr))
    letzte = None
    for el, t in stuecke(p):
        if not t:
            continue
        rpr = el.getparent().find(w + "rPr")
        stil = _rein(rpr) if rpr is not None else b""
        if stil != letzte:
            aus.append(stil)
            letzte = stil
    tc = p.getparent()
    if tc is not None and tc.tag == w + "tc" and tc.find(w + "p") is p:
        tr = _vorfahr(p, "tr")
        tbl = _vorfahr(p, "tbl")
        for eltern, name, erster in ((tc, "tcPr", True), (tr, "trPr", tr is not None and tr.find(w + "tc") is tc),
                                     (tbl, "tblPr", tbl is not None and next(tbl.iter(w + "tc")) is tc)):
            el = eltern.find(w + name) if erster and eltern is not None else None
            if el is not None:
                aus.append(_rein(el))
    return aus


def _inhalt(p) -> list:
    """Was außer Text im Absatz steckt: Bilder mit Größe, Felder, Links, Fußnoten, Kommentare, Nachverfolgung."""
    aus = []
    for el in p.iter():
        name = lokal(el)
        if name in OBJEKTE or name == "instrText":
            if not any(a.tag in (w + "p", MC_FALLBACK) and a is not p for a in _bis(el, p)):
                groesse = next(((e.get("cx"), e.get("cy")) for e in el.iter() if lokal(e) == "extent"), None)
                aus.append((name, groesse if name == "drawing" else None,
                            (el.text or "").strip() if name == "instrText" else ""))
    return aus


def _bis(el, p):
    for a in el.iterancestors():
        yield a
        if a is p:
            return


def kennungen(alt: list, neu: list) -> list:
    """Kennungen von alt [(Kennung, Prüfsumme)] auf die Prüfsummen neu übertragen, None für neue Absätze."""
    aus = [None] * len(neu)
    v = 0
    while v < len(alt) and v < len(neu) and alt[v][1] == neu[v]:
        aus[v] = alt[v][0]
        v += 1
    h = 0
    while h < len(alt) - v and h < len(neu) - v and alt[-1 - h][1] == neu[-1 - h]:
        aus[-1 - h] = alt[-1 - h][0]
        h += 1
    a, b = alt[v:len(alt) - h], neu[v:len(neu) - h]
    sm = difflib.SequenceMatcher(None, [x[1] for x in a], b, autojunk=False)
    treffer = sum(m.size for m in sm.get_matching_blocks())
    if len(a) == len(b) and sum(x[1] == y for x, y in zip(a, b)) >= treffer:
        paare = zip(range(len(a)), range(len(b)))  # nur Texte geändert, keine Absätze dazu oder weg
    else:
        paare = [(i1 + k, j1 + k) for art, i1, i2, j1, j2 in sm.get_opcodes() if art in ("equal", "replace")
                 for k in range(min(i2 - i1, j2 - j1))]
    for i, j in paare:
        aus[v + j] = a[i][0]
    return aus


def _summe(text: str) -> str:
    import stand
    return stand.kurz(text) + ("L" if len(text.strip()) >= LANG else "")


def merkmale(pfad: str, bezug: dict = None) -> dict:
    """Merkmale eines Dokuments: Haupttext!<Kennung>#text, #format, #inhalt je Absatz, Dokument!*#seite und
    #kommentare, Vorlage!<Kennung>#vorlage. Die Reihenfolge der Schlüssel ist die der Absätze, so reicht bezug (der
    letzte Stand) für den Abgleich."""
    import stand
    doc = Dokument(pfad)
    vorher = defaultdict(list)
    for k, wert in (bezug or {}).items():
        ort, ref, art = stand.teile(k)
        if art == "text":
            vorher[ort].append((ref, wert))
    m = {}
    DA.clear()
    NEU.clear()
    for ort, muster in ORTE:
        ps = [(nr, p) for n in doc.teile(muster) for nr, p in enumerate(absaetze(doc.xml(n)), 1)]
        texte = [text_von(p) for _nr, p in ps]
        summen = [_summe(t) for t in texte]
        for (nr, p), text, summe, kennung in zip(ps, texte, summen, kennungen(vorher[ort], summen)):
            if kennung is None:
                kennung = uuid.uuid4().hex[:12]
                if bezug:
                    NEU.add(kennung)
            DA.add(kennung)
            NAMEN[kennung] = (nr, " ".join(text.split())[:50])
            m[f"{ort}!{kennung}#text"] = summe
            m[f"{ort}!{kennung}#format"] = stand.kurz(_format(p))
            inhalt = _inhalt(p)
            if inhalt:
                m[f"{ort}!{kennung}#inhalt"] = stand.kurz(inhalt)
    seiten = []
    for s in doc.xml(HAUPT).iter(w + "sectPr"):
        s = copy.deepcopy(s)
        for e in s.findall(w + "headerReference") + s.findall(w + "footerReference"):
            s.remove(e)  # die Verweise nummeriert Word neu
        seiten.append(_rein(s))
    m["Dokument!*#seite"] = stand.kurz(seiten)
    if "word/styles.xml" in doc.daten:
        for s in doc.xml("word/styles.xml").iter(w + "style"):
            werte = [_rein(e) for e in s if lokal(e) in ("basedOn", "pPr", "rPr", "tblPr", "tcPr", "tblStylePr")]
            m[f"Vorlage!{s.get(w + 'styleId')}#vorlage"] = stand.kurz(werte)
    if "word/comments.xml" in doc.daten:
        texte = ["".join(t.text or "" for t in c.iter(w + "t")) for c in doc.xml("word/comments.xml").iter(w + "comment")]
        if texte:
            m["Dokument!*#kommentare"] = stand.kurz(texte)
    return m


def umgeschrieben(hand: set, aktuell: dict) -> set:
    """Schlüssel aus hand, die nur daher kommen, dass ein Programm das ganze Dokument in seiner Schreibweise neu
    gespeichert hat (Word bei neu gebauten Dokumenten, LibreOffice, Pages): Formate an mehr als der Hälfte der Absätze
    zugleich oder viele Formatvorlagen. Sie gelten nicht als Änderung von Hand, sonst hielte jede spätere Runde an.
    Verloren geht dabei nichts, word_aendern ändert nur die genannten Stellen des aktuellen Stands."""
    formate = {k for k in hand if k.endswith("#format") and k in aktuell}
    stile = {k for k in hand if k.endswith("#vorlage")}
    viele = sum(k.endswith("#format") for k in aktuell)
    aus = formate if len(formate) >= 5 and len(formate) * 2 > viele else set()
    if aus or len(stile) > 5:
        aus = aus | stile | {k for k in hand if k.endswith("#seite")}
    return aus


def weg(alt: dict, neu: dict) -> set:
    """Schlüssel für längere Texte aus alt, die es in neu nicht mehr gibt. Hat sie der Nutzer entfernt oder geändert,
    darf eine spätere Runde sie nicht als neuen Absatz zurückbringen."""
    da = {(k.split("!", 1)[0], v) for k, v in neu.items() if k.endswith("#text")}
    return {f"{k.split('!', 1)[0]}!~{v}#weg" for k, v in alt.items()
            if k.endswith("#text") and v.endswith("L") and (k.split("!", 1)[0], v) not in da}


def beschreiben(schluessel) -> list:
    """Zeilen für Meldungen, Nummern wie in word_lesen nach der Änderung. Gelöschte Absätze ohne gültige Nummer."""
    import stand
    je, rest, zurueck = defaultdict(set), [], 0
    for s in schluessel:
        ort, ref, art = stand.teile(s)
        if art == "weg":
            zurueck += 1
        elif ort == "Dokument":
            rest.append(ARTEN.get(art, art))
        elif ort == "Vorlage":
            rest.append(f"Formatvorlage {ref}")
        else:
            je[(ort, ref)].add(ARTEN.get(art, art))
    zeilen = []
    reihe = {ort: i for i, (ort, _m) in enumerate(ORTE)}
    for (ort, ref), arten in sorted(je.items(), key=lambda x: (reihe.get(x[0][0], 9), NAMEN.get(x[0][1], (0, ""))[0])):
        nr, anfang = NAMEN.get(ref, (0, ""))
        zitat = f' "{anfang}"' if anfang else " (leer)" if nr else ""
        if ref not in DA:
            zeilen.append(f"{ort}: Absatz gelöscht{zitat}")
        elif ref in NEU:
            zeilen.append(f"{ort}: Absatz {nr} neu{zitat}")
        else:
            zeilen.append(f"{ort}: Absatz {nr}{zitat} ({', '.join(sorted(arten))})")
    if zurueck:
        zeilen.append(f"{zurueck} von Hand entfernte oder geänderte Stelle(n) kämen im alten Wortlaut zurück")
    if len(zeilen) > 40:
        zeilen = zeilen[:40] + [f"und {len(zeilen) - 40} weitere"]
    return zeilen + sorted(rest)


# ---------- Lesen ----------
def _ort(p) -> str:
    """[T1 Z2 S3 ...] für Absätze in Tabellen, gezählt im Teil."""
    tc = _vorfahr(p, "tc")
    if tc is None:
        return ""
    tr, tbl = _vorfahr(tc, "tr"), _vorfahr(tc, "tbl")
    wurzel = tbl.getroottree().getroot()
    t = next(i for i, e in enumerate(wurzel.iter(w + "tbl"), 1) if e is tbl)
    z = next(i for i, e in enumerate(tbl.iter(w + "tr"), 1) if e is tr)
    s = next(i for i, e in enumerate(tr.iter(w + "tc"), 1) if e is tc)
    return f"T{t} Z{z} S{s}"


def nummern(wert: str) -> set:
    aus = set()
    for teil in wert.replace(" ", "").split(","):
        a, _strich, b = teil.partition("-")
        if not a.isdigit() or (b and not b.isdigit()):
            raise Falsch("absaetze wie 3 oder 3,7 oder 10-20.")
        aus.update(range(int(a), min(int(b or a), int(a) + 5000) + 1))
    return aus


def lesen(args: list) -> int:
    from excel import wert
    voll = "--voll" in args
    args = [a for a in args if a != "--voll"]
    auswahl, suche = wert(args, "--absaetze"), wert(args, "--suche")
    if len(args) != 1 or auswahl == "" or suche == "":
        return aufruf_falsch()
    datei = os.path.abspath(os.path.expanduser(args[0]))
    if not datei.lower().endswith(ENDUNGEN) or not os.path.isfile(datei):
        print(f"Erwartet wird ein Word-Dokument (.docx, .docm): {datei}", file=sys.stderr)
        return 2
    try:
        doc = Dokument(datei)
        nur = nummern(auswahl) if auswahl else None
    except (Falsch, zipfile.BadZipFile) as x:
        print(x, file=sys.stderr)
        return 1
    namen = vorlagen(doc)
    haupt = absaetze(doc.xml(HAUPT))
    print(f"{os.path.basename(datei)}: {len(haupt)} Absätze im Haupttext, "
          f"{sum(1 for _t in doc.xml(HAUPT).iter(w + 'tbl'))} Tabellen")
    if verfolgt(doc):
        print("Nachverfolgung ist eingeschaltet oder es gibt offene Änderungen.")
    for ort, muster in ORTE:
        for name in doc.teile(muster):
            if nur is not None and ort != "Haupttext":
                continue
            vorn = "" if ort == "Haupttext" else os.path.basename(name)[:-4] + ":"
            for nr, p in enumerate(absaetze(doc.xml(name)), 1):
                text = text_von(p)
                if (nur is not None and nr not in nur) or (suche and suche.lower() not in text.lower()):
                    continue
                zusatz = sorted({a for a, _g, _t in _inhalt(p)} - {"instrText"})
                if not text.strip() and not zusatz and nur is None:
                    continue
                stil = namen.get(vorlage_von(p), vorlage_von(p))
                marken = [x for x in (stil, _ort(p), *zusatz) if x]
                laenge = len(text)
                if not voll and laenge > KURZ:
                    text = f"{text[:KURZ]} [gekürzt, {laenge} Zeichen]"
                print(f"{vorn}{nr}{' [' + ', '.join(marken) + ']' if marken else ''} "
                      + text.replace("\n", "\\n").replace("\t", "\\t"))
    if "word/comments.xml" in doc.daten and nur is None and not suche:
        stellen = {e.get(w + "id"): nr for nr, p in enumerate(haupt, 1) for e in p.iter(w + "commentReference")}
        for c in doc.xml("word/comments.xml").iter(w + "comment"):
            text = " ".join("".join(t.text or "" for t in c.iter(w + "t")).split())
            zu = stellen.get(c.get(w + "id"))
            print(f"Kommentar {c.get(w + 'id')} ({c.get(w + 'author') or 'unbekannt'}"
                  f"{f', zu Absatz {zu}' if zu else ''}): {text}")
    return 0


def verfolgt(doc) -> bool:
    if "word/settings.xml" in doc.daten and doc.xml("word/settings.xml").find(w + "trackRevisions") is not None:
        return True
    return any(True for _e in doc.xml(HAUPT).iter(w + "ins", w + "del"))


# ---------- Ändern ----------
def knoten(text: str) -> list:
    """Text als Elemente eines Laufs, Umbruch und Tabulator als w:br und w:tab."""
    etree = _etree()
    aus = []
    for teil in re.split(r"([\n\t])", text):
        if teil in ("\n", "\t"):
            aus.append(etree.Element(w + ("br" if teil == "\n" else "tab")))
        elif teil:
            t = etree.Element(w + "t")
            t.text = teil
            t.set(XML_SPACE, "preserve")
            aus.append(t)
    return aus


def ersetzen(p, von: int, bis: int, neu: str) -> bool:
    """Zeichen von bis bis durch neu ersetzen, im Format der ersten Stelle. True, wenn die Stelle mehrere Formate
    hatte."""
    pos, erste, formate = 0, True, set()
    for el, t in stuecke(p):
        a, b = max(von, pos), min(bis, pos + len(t))
        start, pos = pos, pos + len(t)
        if a >= b:
            continue
        lauf = el.getparent()
        rpr = lauf.find(w + "rPr")
        formate.add(_rein(rpr) if rpr is not None else b"")
        ort = lauf.index(el)
        lauf.remove(el)
        ersatz = t[:a - start] + (neu if erste else "") + t[b - start:]
        for i, k in enumerate(knoten(ersatz)):
            lauf.insert(ort + i, k)
        erste = False
        if not [e for e in lauf if e.tag != w + "rPr"]:
            lauf.getparent().remove(lauf)
    return len(formate) > 1


def text_setzen(p, text: str):
    """Absatz auf einen Lauf mit text bringen, im Format des ersten Laufs. Nur für neue Absätze (Kopien)."""
    etree = _etree()
    erster = next((el.getparent() for el, _t in stuecke(p)), None)
    if erster is None:
        erster = next((r for r in p.iter(w + "r")), None)
    rpr = copy.deepcopy(erster.find(w + "rPr")) if erster is not None and erster.find(w + "rPr") is not None else None
    if rpr is None:  # leerer Absatz: Format der Absatzmarke
        marke = p.find(f"{w}pPr/{w}rPr")
        if marke is not None:
            rpr = etree.Element(w + "rPr")
            rpr.extend(copy.deepcopy(e) for e in marke if lokal(e) not in ("ins", "del", "moveFrom", "moveTo"))
    for e in list(p):
        if e.tag != w + "pPr":
            p.remove(e)
    for a in [a for a in p.attrib if a.endswith(("}paraId", "}textId"))]:
        del p.attrib[a]  # müssen eindeutig sein, Word vergibt neue
    if text:
        lauf = etree.SubElement(p, w + "r")
        if rpr is not None:
            lauf.append(rpr)
        lauf.extend(knoten(text))


def neuer_absatz(muster, text: str):
    p = copy.deepcopy(muster)
    p.tail = None
    ppr = p.find(w + "pPr")
    if ppr is not None:
        for e in ppr.findall(w + "sectPr"):
            ppr.remove(e)
    text_setzen(p, text)
    return p


class Auftrag:
    """Löst alle Nummern auf dem Stand vor der Runde auf, dann ändert er. Ein falscher Eintrag verwirft alle."""

    def __init__(self, doc: Dokument):
        self.doc, self.meldungen, self.hinweise = doc, [], []
        self.teile = {os.path.basename(n)[:-4]: absaetze(doc.xml(n)) for _o, m in ORTE for n in doc.teile(m)}
        self.felder = {e for _o, m in ORTE for n in doc.teile(m) for e in in_feldern(doc.xml(n))}
        self.ende = {}  # Anker: zuletzt dahinter eingefügtes Element, damit mehrere Einträge ihre Reihenfolge behalten

    def finden(self, ref) -> tuple:
        teil, _d, nr = str(ref).strip().rpartition(":")
        liste = self.teile.get(teil or "document")
        if liste is None or not nr.isdigit() or not 1 <= int(nr) <= len(liste):
            raise Falsch(f"Absatz {ref} gibt es nicht. Nummern mit word_lesen frisch lesen.")
        return f"{teil}:{nr}" if teil else nr, liste[int(nr) - 1]

    def anker(self, e: dict) -> tuple:
        if "absatz" not in e:
            raise Falsch("absatz fehlt (Nummer aus word_lesen).")
        name, p = self.finden(e["absatz"])
        alt, text = str(e.get("alt") or ""), text_von(p)
        if text.strip() and (not alt.strip() or not text.startswith(alt)):
            raise Falsch(f'Absatz {name}: alt muss der Anfang des Absatzes sein. Er beginnt mit "{text[:60]}".')
        return name, p

    def eintrag(self, e) -> None:
        if not isinstance(e, dict):
            raise Falsch("Jeder Eintrag ist ein Objekt.")
        arten = [k for k in ("neu", "danach", "loeschen", "zeile_danach", "zeile_loeschen") if e.get(k) is not None
                 and e.get(k) is not False]
        if len(arten) != 1:
            raise Falsch("Genau eines von neu, danach, loeschen, zeile_danach, zeile_loeschen angeben.")
        {"neu": self.stelle, "danach": self.danach, "loeschen": self.loeschen, "zeile_danach": self.zeile_danach,
         "zeile_loeschen": self.zeile_loeschen}[arten[0]](e)

    def stelle(self, e: dict) -> None:
        alt, neu = e.get("alt"), e["neu"]
        if not isinstance(neu, str) or not isinstance(alt, str):
            raise Falsch("alt und neu müssen Text sein.")
        if "absatz" in e:
            name, p = self.finden(e["absatz"])
            orte = [(name, p)]
        else:
            teile = self.teile if e.get("alle") else {"document": self.teile["document"]}
            orte = [(str(nr) if t == "document" else f"{t}:{nr}", p) for t, ps in teile.items()
                    for nr, p in enumerate(ps, 1)]
        if alt == "":
            if "absatz" not in e or text_von(orte[0][1]).strip():
                raise Falsch("alt fehlt (der jetzige Wortlaut). Leer geht nur mit absatz auf einen leeren Absatz.")
            self.leer_fuellen(*orte[0], neu)
            return
        treffer = [(name, p, m.start()) for name, p in orte for m in re.finditer(re.escape(alt), text_von(p))]
        if not treffer:
            jetzt = f' Er lautet jetzt: "{text_von(orte[0][1])[:200]}".' if "absatz" in e else ""
            raise Falsch(f'"{alt[:80]}" steht nicht {"in Absatz " + orte[0][0] if "absatz" in e else "im Text"}.{jetzt} '
                         "Den Wortlaut mit word_lesen frisch lesen.")
        if len(treffer) > 1 and not e.get("alle"):
            raise Falsch(f'"{alt[:80]}" kommt {len(treffer)} mal vor (Absatz '
                         f'{", ".join(dict.fromkeys(t[0] for t in treffer[:12]))}). Mehr Text in alt nehmen, absatz '
                         "nennen oder alle.")
        for name, p, pos in reversed(treffer):  # von hinten, so bleiben die Stellen davor gültig
            stand, beruehrt = 0, []
            for el, t in stuecke(p):
                if stand < pos + len(alt) and stand + len(t) > pos:
                    beruehrt.append(el)
                stand += len(t)
            if any(el in self.felder for el in beruehrt):
                self.hinweise.append(f"Absatz {name}: Die Stelle steht in einem Feld (Verzeichnis, Verweis, Datum). Word "
                                     "setzt sie beim Aktualisieren zurück, besser die Quelle ändern.")
            if ersetzen(p, pos, pos + len(alt), neu) and neu:
                self.hinweise.append(f"Absatz {name}: Die Stelle hatte mehrere Formate (etwa fett), neu ist alles wie "
                                     "ihr Anfang. Soll das bleiben, kürzere Stellen einzeln ersetzen.")
        wo = ", ".join(dict.fromkeys(t[0] for t in treffer))
        self.meldungen.append(f'Absatz {wo}: "{alt[:60]}" -> "{neu[:60]}"' + (f" ({len(treffer)} Stellen)"
                                                                           if len(treffer) > 1 else ""))

    def leer_fuellen(self, name: str, p, neu: str) -> None:
        if _inhalt(p):
            raise Falsch(f"Absatz {name} enthält Bilder oder Felder. Mit danach einen neuen Absatz einfügen.")
        ppr = p.find(w + "pPr")
        sect = ppr.find(w + "sectPr") if ppr is not None else None
        if sect is not None:
            raise Falsch(f"Absatz {name} trägt einen Abschnittswechsel. Einen anderen Absatz nehmen.")
        text_setzen(p, neu)
        self.meldungen.append(f'Absatz {name}: leer -> "{neu[:60]}"')

    def einfuegen(self, anker, el) -> None:
        self.ende.get(anker, anker).addnext(el)
        self.ende[anker] = el

    def danach(self, e: dict) -> None:
        name, p = self.anker(e)
        texte = [e["danach"]] if isinstance(e["danach"], str) else e["danach"]
        if not isinstance(texte, list) or not texte or not all(isinstance(t, str) for t in texte):
            raise Falsch("danach ist ein Text oder eine Liste von Texten, je Absatz einer.")
        if p.find(f"{w}pPr/{w}sectPr") is not None:
            raise Falsch(f"Absatz {name} trägt einen Abschnittswechsel, danach beginnt ein anderer Abschnitt. Den Absatz "
                         "davor oder danach nehmen.")
        muster = self.finden(e["wie"])[1] if e.get("wie") is not None else p
        if e.get("wie") is None and re.match(r"(?i)heading|überschrift|berschrift|title|titel", vorlage_von(p)):
            self.hinweise.append(f"Absatz {name} ist eine Überschrift, der neue Absatz auch. Für Fließtext wie nennen.")
        for text in texte:
            self.einfuegen(p, neuer_absatz(muster, text))
            self.meldungen.append(f'nach Absatz {name} neu: "{text[:60]}"')

    def loeschen(self, e: dict) -> None:
        name, p = self.anker(e)
        if p.find(f"{w}pPr/{w}sectPr") is not None:
            raise Falsch(f"Absatz {name} trägt einen Abschnittswechsel, mit ihm ginge die Seiteneinrichtung verloren. "
                         'Nur den Text leeren: alt und neu "".')
        eltern = p.getparent()
        if eltern.tag != w + "body" and len(eltern.findall(w + "p")) == 1:
            raise Falsch(f'Absatz {name} ist der einzige an seiner Stelle (Zelle, Textfeld). Nur den Text leeren: alt '
                         'und neu "".')
        arten = [c.get(w + "fldCharType") for c in p.iter(w + "fldChar")]
        if arten.count("begin") != arten.count("end"):
            raise Falsch(f"Absatz {name} ist Teil eines Felds (etwa Verzeichnis), das geht nicht.")
        self.marken_retten(p)
        eltern.remove(p)
        self.meldungen.append(f'Absatz {name} gelöscht: "{text_von(p)[:60]}"')

    @staticmethod
    def marken_retten(block) -> None:
        """Textmarken, die in block beginnen oder enden, davor stellen: Verweise darauf bleiben gültig."""
        for el in list(block.iter(w + "bookmarkStart", w + "bookmarkEnd", w + "commentRangeStart",
                                  w + "commentRangeEnd")):
            eigen = {r.get(w + "id") for r in block.iter(w + "commentReference")}
            if lokal(el).startswith("bookmark") or el.get(w + "id") not in eigen:
                el.tail = None
                block.addprevious(el)

    def zeile(self, e: dict) -> tuple:
        name, p = self.anker(e)
        tr = _vorfahr(p, "tr")
        if tr is None:
            raise Falsch(f"Absatz {name} steht in keiner Tabelle.")
        if next(tr.iter(w + "vMerge"), None) is not None:
            raise Falsch(f"Absatz {name}: Die Zeile hat senkrecht verbundene Zellen. Das geht nur in Word oder mit "
                         "skript.")
        return name, tr

    def zeile_danach(self, e: dict) -> None:
        name, tr = self.zeile(e)
        neu = copy.deepcopy(tr)
        neu.tail = None
        for a in [a for a in neu.attrib if a.endswith(("}paraId", "}textId"))]:
            del neu.attrib[a]
        zellen = [tc for tc in neu.iter(w + "tc") if _vorfahr(tc, "tr") is neu]
        texte = e["zeile_danach"]
        if not isinstance(texte, list) or len(texte) != len(zellen) or not all(isinstance(t, str) for t in texte):
            raise Falsch(f"Absatz {name}: zeile_danach braucht {len(zellen)} Texte, je Spalte einen.")
        kopf = neu.find(f"{w}trPr/{w}tblHeader")
        if kopf is not None:
            kopf.getparent().remove(kopf)
            self.hinweise.append(f"Absatz {name} steht in der Kopfzeile der Tabelle, die neue Zeile hat ihr Format. "
                                 "Besser eine Datenzeile als Anker nehmen.")
        for tc, text in zip(zellen, texte):
            erster = next(tc.iter(w + "p"))
            for el in [x for x in tc if x is not erster and x.tag != w + "tcPr"]:
                tc.remove(el)
            if erster.getparent() is not tc:
                tc.append(erster)
            text_setzen(erster, text)
        self.einfuegen(tr, neu)
        self.meldungen.append(f"nach der Zeile mit Absatz {name} neue Zeile: {' | '.join(texte)[:100]}")

    def zeile_loeschen(self, e: dict) -> None:
        name, tr = self.zeile(e)
        if len(tr.getparent().findall(w + "tr")) == 1:
            raise Falsch(f"Absatz {name}: Das ist die einzige Zeile der Tabelle.")
        tr.getparent().remove(tr)
        self.meldungen.append(f"Zeile mit Absatz {name} gelöscht")


def setzen(doc: Dokument, liste: list) -> tuple:
    """(Meldungen, Hinweise). Falsch mit allen Gründen, wenn ein Eintrag nicht geht."""
    auftrag, fehler = Auftrag(doc), []
    for nr, e in enumerate(liste, 1):
        try:
            auftrag.eintrag(e)
        except Falsch as x:
            fehler.append(f"Eintrag {nr}: {x}")
    if fehler:
        raise Falsch("\n".join(fehler))
    if liste and verfolgt(doc):
        auftrag.hinweise.append("Das Dokument verfolgt Änderungen. Diese Änderungen stehen ohne Markierung darin, der "
                                "Übergabe die Liste beilegen.")
    return auftrag.meldungen, list(dict.fromkeys(auftrag.hinweise))


def pruefe(pfad: str) -> list:
    """Woran Word scheitert: Zip, XML, fehlende Ziele von Beziehungen, Zellen ohne Absatz, doppelte paraId."""
    etree, funde = _etree(), []
    with zipfile.ZipFile(pfad) as z:
        if z.testzip():
            return ["Zip-Teil defekt"]
        namen = set(z.namelist())
        for n in sorted(namen):
            if not n.endswith((".xml", ".rels")):
                continue
            try:
                wurzel = etree.fromstring(z.read(n))
            except etree.XMLSyntaxError as x:
                funde.append(f"XML nicht wohlgeformt: {n} ({x})")
                continue
            if n.endswith(".rels"):
                basis = os.path.dirname(os.path.dirname(n))
                for r in wurzel:
                    ziel = r.get("Target") or ""
                    pfad_ = ziel.lstrip("/") if ziel.startswith("/") else os.path.normpath(os.path.join(basis, ziel))
                    if r.get("TargetMode") != "External" and pfad_ not in namen and not ziel.startswith("#"):
                        funde.append(f"{n}: Ziel fehlt: {ziel}")
            elif n == HAUPT:
                if wurzel.find(w + "body") is None:
                    funde.append("Haupttext fehlt")
                funde += ["Tabellenzelle ohne Absatz" for tc in wurzel.iter(w + "tc") if not len(tc)
                          or tc[-1].tag not in (w + "p", w + "sdt", w + "customXml", w + "bookmarkEnd")][:1]
    return funde


def aendern(args: list) -> int:
    import excel
    ueberschreiben = "--ueberschreiben" in args
    args = [a for a in args if a != "--ueberschreiben"]
    zustand, original = excel.wert(args, "--zustand"), excel.wert(args, "--original")
    if len(args) != 2 or not zustand or original == "":
        return aufruf_falsch()
    auftrag, datei = os.path.abspath(args[0]), os.path.abspath(os.path.expanduser(args[1]))
    if not datei.lower().endswith(ENDUNGEN) or not os.path.isfile(datei):
        print(f"Erwartet wird eine Word-Arbeitskopie (.docx, .docm): {datei}", file=sys.stderr)
        return 2
    try:
        with open(auftrag, encoding="utf-8") as f:
            daten = json.load(f)
        liste, skript = daten.get("aenderungen") or [], daten.get("skript")
        if not isinstance(liste, list) or not (liste or skript):
            raise ValueError
    except (OSError, ValueError, AttributeError):
        print(f"{auftrag} ist kein Auftrag mit aenderungen oder skript.", file=sys.stderr)
        return 2

    def umbauen(runde) -> bool:
        altlasten = pruefe(runde.arbeit)
        doc = Dokument(runde.arbeit)
        try:
            meldungen, hinweise = setzen(doc, liste)
        except Falsch as x:
            print(f"Nichts geschrieben, Einträge korrigieren:\n{x}", file=sys.stderr)
            return False
        if skript and not skript_lauf(skript, doc):
            return False
        doc.speichern(runde.arbeit)
        funde = [f for f in pruefe(runde.arbeit) if f not in altlasten]
        if funde:
            print("Nichts geschrieben, das Dokument wäre danach beschädigt:\n  " + "\n  ".join(funde), file=sys.stderr)
            return False
        if meldungen:
            print("Änderungen (Nummern vor der Runde):\n  " + "\n  ".join(meldungen))
        for h in hinweise:
            print(f"HINWEIS  {h}")
        return True

    return excel.runde_fahren(datei, zustand, original, ueberschreiben, umbauen)


def skript_lauf(pfad: str, doc: Dokument) -> bool:
    import runpy
    import traceback
    try:
        umbau = runpy.run_path(pfad, run_name="umbau").get("umbau")
        if not callable(umbau):
            print("Nichts geschrieben: skript braucht eine Funktion umbau(doc).", file=sys.stderr)
            return False
        umbau(doc)
        return True
    except (Exception, SystemExit):  # Fehler im Code von Claude: zeigen, nichts schreiben
        zeilen = traceback.format_exc().strip().splitlines()
        print("Fehler im Code, nichts geschrieben:\n" + "\n".join(zeilen[-12:]), file=sys.stderr)
        return False


def aufruf_falsch() -> int:
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


BEFEHLE = {"lesen": lesen, "aendern": aendern}


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in BEFEHLE:
        return aufruf_falsch()
    return BEFEHLE[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
