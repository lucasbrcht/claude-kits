"""Tests für motor/word.py (word_lesen, word_aendern) mit erfundenen Dokumenten: Nur die genannten Stellen ändern sich,
und was der Nutzer zwischen zwei Runden in Word geändert hat, bleibt."""
import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
MOTOR = Path(__file__).resolve().parent.parent / "motor"
sys.path.insert(0, str(MOTOR))
try:
    import lxml  # noqa: F401
except ImportError:
    lxml = None
import word  # noqa: E402

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:w14="http://schemas.microsoft.com/' \
     'office/word/2010/wordml" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
KOPF = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CT = "application/vnd.openxmlformats-officedocument.wordprocessingml"


def lauf(text, rpr=""):
    return f'<w:r>{f"<w:rPr>{rpr}</w:rPr>" if rpr else ""}<w:t xml:space="preserve">{text}</w:t></w:r>'


def absatz(*laeufe, stil="", mehr=""):
    ppr = (f'<w:pStyle w:val="{stil}"/>' if stil else "") + mehr
    return f"<w:p>{f'<w:pPr>{ppr}</w:pPr>' if ppr else ''}{''.join(laeufe)}</w:p>"


def zeile(*texte, kopf=False):
    return ("<w:tr>" + ("<w:trPr><w:tblHeader/></w:trPr>" if kopf else "")
            + "".join(f'<w:tc><w:tcPr><w:tcW w:w="2000" w:type="dxa"/></w:tcPr>{absatz(lauf(t))}</w:tc>' for t in texte)
            + "</w:tr>")


# 1 Überschrift, 2 gemischte Formate, 3 leer, 4 bis 9 Tabelle, 10 Feld, 11 Liste, 12 Schluss mit Textmarke
TEXT = [absatz(lauf("Bericht zum Vorhaben"), stil="berschrift1"),
        absatz(lauf("Der Umbau läuft "), lauf("bis Ende Mai", "<w:b/>"), lauf(" und kostet 10 Euro.")),
        absatz(),
        "<w:tbl><w:tblPr/><w:tblGrid/>" + zeile("Thema", "Status", kopf=True) + zeile("Dach", "offen")
        + zeile("Keller", "offen") + "</w:tbl>",
        absatz('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> DATE </w:instrText></w:r><w:r>'
               '<w:fldChar w:fldCharType="separate"/></w:r>', lauf("14.12.2026"),
               '<w:r><w:fldChar w:fldCharType="end"/></w:r>'),
        absatz(lauf("Erster Punkt der Liste"), mehr='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'),
        absatz('<w:bookmarkStart w:id="1" w:name="ende"/>', lauf("Das ist der letzte Absatz im Text."),
               '<w:bookmarkEnd w:id="1"/>')]


def dokument(pfad: Path, text=None, stile="<w:b/>") -> Path:
    teile = {
        "[Content_Types].xml": KOPF + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" '
        f'ContentType="{CT}.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="{CT}.styles+xml"/>'
        f'<Override PartName="/word/header1.xml" ContentType="{CT}.header+xml"/></Types>',
        "_rels/.rels": KOPF + f'<Relationships xmlns="{PR}"><Relationship Id="rId1" Type="{R}/officeDocument" '
        'Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": KOPF + f'<Relationships xmlns="{PR}"><Relationship Id="rId1" '
        f'Type="{R}/styles" Target="styles.xml"/><Relationship Id="rId2" Type="{R}/header" Target="header1.xml"/>'
        '</Relationships>',
        "word/document.xml": KOPF + f"<w:document {NS}><w:body>{''.join(TEXT if text is None else text)}<w:sectPr>"
        '<w:headerReference w:type="default" r:id="rId2"/><w:pgSz w:w="11906" w:h="16838"/></w:sectPr></w:body>'
        "</w:document>",
        "word/header1.xml": KOPF + f"<w:hdr {NS}>{absatz(lauf('Firma A'))}</w:hdr>",
        "word/styles.xml": KOPF + f'<w:styles {NS}><w:style w:type="paragraph" w:styleId="berschrift1"><w:name w:val='
        f'"heading 1"/><w:rPr>{stile}</w:rPr></w:style></w:styles>'}
    with zipfile.ZipFile(pfad, "w", zipfile.ZIP_DEFLATED) as z:
        for n, t in teile.items():
            z.writestr(n, t)
    return pfad


def teile(pfad: Path) -> dict:
    with zipfile.ZipFile(pfad) as z:
        return {n: z.read(n) for n in z.namelist()}


class Kennungen(unittest.TestCase):
    """Reine Logik, ohne lxml."""

    def rufe(self, alt: str, neu: str) -> str:
        """Buchstaben sind Texte, die Kennung ist die Stelle im alten Stand, Striche sind neue Absätze."""
        return "".join(k if k is not None else "-" for k in
                       word.kennungen([(str(i), t) for i, t in enumerate(alt)], list(neu)))

    def test_abgleich(self):
        for alt, neu, erwartet in (("ABC", "ABC", "012"), ("ABC", "AxC", "012"), ("ABC", "ABxC", "01-2"),
                                   ("ABC", "xABC", "-012"), ("ABC", "AC", "02"), ("", "AB", "--"), ("AB", "", ""),
                                   ("oooo", "oofo", "0123"), ("ofo", "ffo", "012")):
            self.assertEqual(self.rufe(alt, neu), erwartet, (alt, neu))

    def test_nummern(self):
        self.assertEqual(word.nummern("3, 7-9"), {3, 7, 8, 9})
        with self.assertRaises(word.Falsch):
            word.nummern("a")


@unittest.skipUnless(lxml, "lxml fehlt")
class Basis(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="word-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.datei = dokument(self.tmp / "Brief.docx")
        self.original = self.tmp / "Original.docx"
        shutil.copyfile(self.datei, self.original)

    def rufe(self, *args) -> tuple:
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            code = word.BEFEHLE[args[0]](list(map(str, args[1:])))
        return code, aus.getvalue()

    def aendern(self, *eintraege, skript=None, mehr=()) -> tuple:
        auftrag = {"aenderungen": list(eintraege)}
        if skript:
            (self.tmp / "s.py").write_text(skript, encoding="utf-8")
            auftrag["skript"] = str(self.tmp / "s.py")
        (self.tmp / "auftrag.json").write_text(json.dumps(auftrag), encoding="utf-8")
        return self.rufe("aendern", self.tmp / "auftrag.json", self.datei, "--zustand", self.tmp / "zustand",
                         "--original", self.original, *mehr)

    def texte(self) -> list:
        return [word.text_von(p) for p in word.absaetze(word.Dokument(str(self.datei)).xml(word.HAUPT))]

    def xml(self) -> str:
        return teile(self.datei)[word.HAUPT].decode("utf-8")

    def von_hand(self, alt: str, neu: str):
        """Wie der Nutzer in Word: Text ändern, dazu was Word beim Speichern selbst tut (rsid, Sprache, Prüfmarken,
        geteilte Läufe)."""
        t = teile(self.datei)
        x = t[word.HAUPT].decode("utf-8")
        self.assertIn(alt, x)
        x = x.replace(alt, neu, 1).replace("<w:p>", '<w:p w:rsidR="00AB12CD" w14:paraId="1A2B3C4D">')
        x = x.replace("<w:r><w:t ", '<w:proofErr w:type="spellStart"/><w:r w:rsidRPr="0011"><w:rPr><w:lang w:val="de-DE"/>'
                                    "</w:rPr><w:t ")
        t[word.HAUPT] = x.encode("utf-8")
        with zipfile.ZipFile(self.datei, "w", zipfile.ZIP_DEFLATED) as z:
            for n, b in t.items():
                z.writestr(n, b)


class Lesen(Basis):
    def test_uebersicht(self):
        code, aus = self.rufe("lesen", self.datei)
        self.assertEqual(code, 0, aus)
        for z in ("Brief.docx: 12 Absätze im Haupttext, 1 Tabellen", "1 [heading 1] Bericht zum Vorhaben",
                  "2 Der Umbau läuft bis Ende Mai und kostet 10 Euro.", "7 [T1 Z2 S2] offen", "header1:1 Firma A"):
            self.assertIn(z, aus.splitlines())
        self.assertNotIn("\n3 ", aus, "leerer Absatz zählt, steht aber nicht da")

    def test_auswahl_und_suche(self):
        self.assertEqual(self.rufe("lesen", self.datei, "--absaetze", "6-7")[1].splitlines()[1:],
                         ["6 [T1 Z2 S1] Dach", "7 [T1 Z2 S2] offen"])
        self.assertEqual(self.rufe("lesen", self.datei, "--suche", "keller")[1].splitlines()[1:], ["8 [T1 Z3 S1] Keller"])
        self.assertEqual(self.rufe("lesen", self.datei, "--absaetze", "x")[0], 1)


class Aendern(Basis):
    def test_stelle_behaelt_format_und_rest(self):
        vorher = teile(self.datei)
        code, aus = self.aendern({"absatz": 2, "alt": "Ende Mai", "neu": "Mitte Juni"})
        self.assertEqual(code, 0, aus)
        self.assertEqual(self.texte()[1], "Der Umbau läuft bis Mitte Juni und kostet 10 Euro.")
        self.assertIn("<w:b/></w:rPr><w:t xml:space=\"preserve\">bis Mitte Juni</w:t>", self.xml())
        nachher = teile(self.datei)
        self.assertEqual({n for n in nachher if nachher[n] != vorher[n]}, {word.HAUPT})
        self.assertIn('Haupttext: Absatz 2 "Der Umbau läuft bis Mitte Juni und kostet 10 Euro" (Text)',
                      aus.replace('Euro."', 'Euro"'))

    def test_ueber_formate_hinweg(self):
        code, aus = self.aendern({"absatz": 2, "alt": "läuft bis Ende Mai und", "neu": "endet und"})
        self.assertEqual(code, 0, aus)
        self.assertEqual(self.texte()[1], "Der Umbau endet und kostet 10 Euro.")
        self.assertIn("mehrere Formate", aus)

    def test_eindeutig_oder_alle(self):
        code, aus = self.aendern({"alt": "offen", "neu": "fertig"})
        self.assertEqual(code, 1)
        self.assertIn("kommt 2 mal vor (Absatz 7, 9)", aus)
        self.assertEqual(self.aendern({"alt": "offen", "neu": "fertig", "alle": True})[0], 0)
        self.assertEqual([self.texte()[i] for i in (6, 8)], ["fertig", "fertig"])
        self.assertEqual(self.aendern({"alt": "Firma A", "neu": "Firma B", "alle": True})[0], 0)
        self.assertIn("Firma B", teile(self.datei)["word/header1.xml"].decode())

    def test_neue_absaetze(self):
        code, aus = self.aendern({"absatz": 1, "alt": "Bericht", "danach": ["Eins", "Zwei\nmit Umbruch"], "wie": 2},
                                 {"absatz": 11, "alt": "Erster", "danach": "Zweiter Punkt"})
        self.assertEqual(code, 0, aus)
        self.assertEqual(self.texte()[:4], ["Bericht zum Vorhaben", "Eins", "Zwei\nmit Umbruch",
                                            "Der Umbau läuft bis Ende Mai und kostet 10 Euro."])
        self.assertEqual(self.xml().count("<w:numPr>"), 2, "neuer Listenpunkt ist einer")
        self.assertIn('Absatz 2 neu "Eins"', aus)
        self.assertNotIn("Überschrift", aus)

    def test_loeschen_rettet_textmarke(self):
        code, aus = self.aendern({"absatz": 12, "alt": "Das ist", "loeschen": True})
        self.assertEqual(code, 0, aus)
        self.assertNotIn("letzte Absatz", self.xml())
        self.assertIn('w:name="ende"', self.xml())
        self.assertIn("Absatz gelöscht", aus)

    def test_tabellenzeile(self):
        code, aus = self.aendern({"absatz": 8, "alt": "Keller", "zeile_danach": ["Garten", "neu"]},
                                 {"absatz": 6, "alt": "Dach", "zeile_loeschen": True})
        self.assertEqual(code, 0, aus)
        self.assertEqual(self.texte()[3:9], ["Thema", "Status", "Keller", "offen", "Garten", "neu"])
        self.assertIn("braucht 2 Texte", self.aendern({"absatz": 6, "alt": "Keller", "zeile_danach": ["x"]})[1])

    def test_falsche_eintraege_schreiben_nichts(self):
        vorher = self.datei.read_bytes()
        gut = {"absatz": 2, "alt": "10 Euro", "neu": "12 Euro"}
        for falsch, grund in (({"absatz": 99, "alt": "a", "neu": "b"}, "gibt es nicht"),
                              ({"absatz": 2, "alt": "bis April", "neu": "x"}, "Er lautet jetzt"),
                              ({"absatz": 2, "alt": "Bericht", "loeschen": True}, "Anfang des Absatzes"),
                              ({"absatz": 7, "alt": "offen", "loeschen": True}, "der einzige"),
                              ({"absatz": 2, "alt": "Der", "zeile_loeschen": True}, "in keiner Tabelle"),
                              ({"absatz": 2, "alt": "a", "neu": "b", "danach": "c"}, "Genau eines"),
                              ({"absatz": 2, "alt": "", "neu": "b"}, "alt fehlt")):
            code, aus = self.aendern(gut, falsch)
            self.assertEqual(code, 1, falsch)
            self.assertIn(grund, aus)
            self.assertEqual(self.datei.read_bytes(), vorher, falsch)

    def test_feld_und_leerer_absatz(self):
        self.assertIn("in einem Feld", self.aendern({"absatz": 10, "alt": "14.12.2026", "neu": "15.12.2026"})[1])
        self.assertEqual(self.aendern({"absatz": 3, "alt": "", "neu": "Neu hier"})[0], 0)
        self.assertEqual(self.texte()[2], "Neu hier")

    def test_skript(self):
        code, aus = self.aendern(skript="W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'\n"
                                        "def umbau(doc):\n"
                                        "    doc.xml('word/document.xml').find(f'.//{W}pgSz').set(W + 'w', '16838')\n")
        self.assertEqual(code, 0, aus)
        self.assertIn("Seiteneinrichtung", aus)
        vorher = self.datei.read_bytes()
        self.assertEqual(self.aendern(skript="def umbau(doc):\n    1 / 0\n")[0], 1)
        code, aus = self.aendern(skript="def umbau(doc):\n    doc.daten['word/header1.xml'] = b'<kaputt'\n")
        self.assertEqual(code, 1)
        self.assertIn("beschädigt", aus)
        self.assertEqual(self.datei.read_bytes(), vorher)


class Schutz(Basis):
    """Der Nutzer ändert die Arbeitskopie zwischen zwei Runden in Word."""

    def setUp(self):
        super().setUp()
        self.assertEqual(self.aendern({"absatz": 2, "alt": "10 Euro", "neu": "12 Euro"})[0], 0)

    def test_aenderung_von_hand_bleibt(self):
        self.von_hand("bis Ende Mai", "bis Anfang August")
        code, aus = self.aendern({"absatz": 6, "alt": "Dach", "neu": "Dachstuhl"})
        self.assertEqual(code, 0, aus)
        self.assertIn('VON HAND  Arbeitskopie seit der letzten Runde', aus)
        hand = aus.split("VON HAND", 1)[1].split("Änderungen (Nummern", 1)[0]
        self.assertIn("Absatz 2", hand)
        self.assertEqual(hand.count("Absatz "), 1, "was Word beim Speichern selbst setzt, zählt nicht: " + hand)
        self.assertEqual((self.texte()[1], self.texte()[5]),
                         ("Der Umbau läuft bis Anfang August und kostet 12 Euro.", "Dachstuhl"))

    def test_halt_bei_ueberschneidung(self):
        self.von_hand("bis Ende Mai", "bis Anfang August")
        vorher = self.datei.read_bytes()
        eintrag = {"absatz": 2, "alt": "Anfang August", "neu": "Ende Mai"}
        for _ in range(2):  # auch beim zweiten Versuch, die Änderung bleibt gemerkt
            code, aus = self.aendern(eintrag)
            self.assertEqual(code, 1, aus)
            self.assertIn("HALT  Nichts geschrieben.", aus)
            self.assertEqual(self.datei.read_bytes(), vorher)
        code, aus = self.aendern(eintrag, mehr=["--ueberschreiben"])
        self.assertEqual(code, 0, aus)
        self.assertIn("ÜBERSCHRIEBEN auf Wunsch", aus)
        self.assertEqual(self.aendern({"absatz": 2, "alt": "12 Euro", "neu": "13 Euro"})[0], 0)

    def test_schutz_gilt_auch_nach_verschobenen_nummern(self):
        """Neue Absätze davor ändern die Nummer, der geschützte Absatz bleibt geschützt."""
        self.von_hand("bis Ende Mai", "bis Anfang August")
        self.assertEqual(self.aendern({"absatz": 1, "alt": "Bericht", "danach": ["Eins", "Zwei"], "wie": 2})[0], 0)
        code, aus = self.aendern({"absatz": 4, "alt": "Der Umbau", "neu": "Das Vorhaben"})
        self.assertEqual(code, 1, aus)
        self.assertIn("Absatz 4", aus)

    def test_geloeschtes_kommt_nicht_zurueck(self):
        self.von_hand(TEXT[5], "")
        code, aus = self.aendern({"absatz": 11, "alt": "Das ist", "danach": "Erster Punkt der Liste"})
        self.assertEqual(code, 1, aus)
        self.assertIn("kämen im alten Wortlaut zurück", aus)
        self.assertEqual(self.aendern({"absatz": 11, "alt": "Das ist", "danach": "Ein anderer Punkt"})[0], 0)

    def test_gleiche_texte_in_tabellen(self):
        """Der Nutzer ändert einen von zwei gleichen Einträgen, Claude den anderen."""
        self.von_hand("offen", "fertig")
        code, aus = self.aendern({"absatz": 9, "alt": "offen", "neu": "fertig"})
        self.assertEqual(code, 0, aus)
        self.assertEqual(self.aendern({"absatz": 7, "alt": "fertig", "neu": "offen"})[0], 1)
        self.assertEqual(self.aendern({"absatz": 9, "alt": "fertig", "neu": "offen"})[0], 0)

    def test_format_von_hand(self):
        self.von_hand(lauf("Keller"), lauf("Keller", "<w:i/>"))
        code, aus = self.aendern({"absatz": 2, "alt": "12 Euro", "neu": "14 Euro"})
        self.assertEqual(code, 0, aus)
        self.assertIn('Absatz 8 "Keller" (Format)', aus)
        self.assertRegex(self.xml(), r"<w:i/></w:rPr><w:t[^>]*>Keller")

    def test_neu_gespeichert_ist_keine_aenderung_von_hand(self):
        """Ein Programm schreibt alle Formate um, dazu eine echte Änderung: Nur die zählt, Löschen hält nicht an."""
        t = teile(self.datei)
        x = t[word.HAUPT].decode("utf-8").replace("<w:p>", '<w:p><w:pPr><w:widowControl/></w:pPr>')
        t[word.HAUPT] = x.replace("Keller", "Untergeschoss").encode("utf-8")
        with zipfile.ZipFile(self.datei, "w") as z:
            for n, b in t.items():
                z.writestr(n, b)
        code, aus = self.aendern({"absatz": 11, "alt": "Erster", "loeschen": True})
        self.assertEqual(code, 0, aus)
        hand = aus.split("VON HAND", 1)[1].split("Änderungen (Nummern", 1)[0]
        self.assertEqual(re.findall(r"Absatz \d+", hand), ["Absatz 8"])
        self.assertEqual(self.aendern({"absatz": 8, "alt": "Untergeschoss", "neu": "Keller"})[0], 1)

    def test_zuruecknehmen_und_offen(self):
        import stand
        vorher = self.datei.read_bytes()
        self.assertEqual(self.aendern({"absatz": 1, "alt": "Bericht", "neu": "Stand"})[0], 0)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(stand.zuruecknehmen(str(self.datei), str(self.tmp / "zustand")), 0)
        self.assertEqual(self.datei.read_bytes(), vorher)
        (self.tmp / "~$Brief.docx").write_text("")
        self.assertIn("in Word offen", self.aendern({"absatz": 1, "alt": "Bericht", "neu": "Stand"})[1])

    def test_erste_runde_gegen_original(self):
        """Schon vor der ersten Runde von Hand geändert: Der Vergleich mit dem Original erkennt es."""
        shutil.rmtree(self.tmp / "zustand")
        code, aus = self.aendern({"absatz": 2, "alt": "12 Euro", "neu": "10 Euro"})
        self.assertEqual(code, 1, aus)
        self.assertIn("weicht schon vom Original ab", aus)

    def test_zustand_ohne_inhalt(self):
        stand_json = next((self.tmp / "zustand").glob("*.stand.json")).read_text(encoding="utf-8")
        self.assertFalse(re.search("Umbau|Keller|Bericht", stand_json))


if __name__ == "__main__":
    unittest.main()
