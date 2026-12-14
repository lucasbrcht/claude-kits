"""Tests für motor/zellen.py und excel.py zellen (excel_zellen) mit erfundenen Mappen: Werte landen in den genannten
Zellen, Dropdowns als x14:dataValidation, bedingte Formatierung, Tabelle, Formeln und Stile bleiben Byte für Byte.

zellen.py braucht nur die Standardbibliothek, diese Tests laufen darum unter jedem Python. Die Runden über excel.py
(Änderungen von Hand, HALT, zurücknehmen) brauchen openpyxl: Ohne das Paket startet ein einziger Test die Datei mit
python3.12 neu.

Aufruf im Plugin-Ordner: python3 -B -m unittest discover tests
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
TESTS = Path(__file__).resolve().parent
MOTOR = TESTS.parent / "motor"
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(MOTOR))
import excel  # noqa: E402
import hilfe  # noqa: E402
import zellen  # noqa: E402

try:
    import openpyxl
except ImportError:
    openpyxl = None

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "application/vnd.openxmlformats-officedocument.spreadsheetml"
KOPF = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'

EXT = ('<extLst><ext uri="{78C0D931-6437-407d-A8EE-F0AAD7539E65}" xmlns:x14="http://schemas.microsoft.com/office/'
       'spreadsheetml/2009/9/main"><x14:conditionalFormattings><x14:conditionalFormatting xmlns:xm="http://schemas.'
       'microsoft.com/office/excel/2006/main"><x14:cfRule type="dataBar" id="{00000000-0000-0000-0000-000000000001}">'
       '<x14:dataBar minLength="0" maxLength="100"/></x14:cfRule><xm:sqref>D5:D7</xm:sqref></x14:conditionalFormatting>'
       '</x14:conditionalFormattings></ext><ext uri="{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}" xmlns:x14="http://schemas.'
       'microsoft.com/office/spreadsheetml/2009/9/main"><x14:dataValidations count="2" xmlns:xm="http://schemas.'
       'microsoft.com/office/excel/2006/main"><x14:dataValidation type="list" allowBlank="1" showErrorMessage="1">'
       '<x14:formula1><xm:f>Listen!$A$1:$A$3</xm:f></x14:formula1><xm:sqref>B5:B7</xm:sqref></x14:dataValidation>'
       '<x14:dataValidation type="list" allowBlank="1"><x14:formula1><xm:f>INDIRECT("Orte")</xm:f></x14:formula1>'
       '<xm:sqref>F5:F7</xm:sqref></x14:dataValidation></x14:dataValidations></ext></extLst>')
# Zeile 4 Überschriften, 5 bis 7 Daten, 8 Ergebniszeile. Stil 1 ist ein Datum, 2 fett
PLAN = (KOPF + f'<worksheet xmlns="{NS}" xmlns:r="{R}" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/'
        '2006" mc:Ignorable="x14ac" xmlns:x14ac="http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac">'
        '<dimension ref="A1:F9"/><sheetViews><sheetView workbookViewId="0"/></sheetViews><sheetFormatPr '
        'defaultRowHeight="15" x14ac:dyDescent="0.25"/><cols><col min="3" max="3" width="12.5" style="1" '
        'customWidth="1"/></cols><sheetData>'
        '<row r="1" spans="1:6" ht="30" customHeight="1" x14ac:dyDescent="0.25"><c r="A1" s="2" t="s"><v>0</v></c>'
        '<c r="B1" s="2"/></row>'
        '<row r="4" spans="1:6"><c r="A4" t="s"><v>1</v></c><c r="B4" t="s"><v>2</v></c><c r="C4" t="s"><v>3</v></c>'
        '<c r="D4" t="s"><v>4</v></c><c r="E4" t="s"><v>5</v></c></row>'
        '<row r="5" spans="1:6"><c r="A5" t="s"><v>6</v></c><c r="B5" t="s"><v>7</v></c><c r="C5" s="1"><v>46000</v></c>'
        '<c r="D5"><v>10</v></c><c r="E5"><f t="shared" ref="E5:E7" si="0">D5*2</f><v>20</v></c><c r="F5" s="2"/></row>'
        '<row r="6" spans="1:6"><c r="A6" t="s"><v>8</v></c><c r="B6" s="2"/><c r="C6" s="1"/>'
        '<c r="D6"><v>5</v></c><c r="E6"><f t="shared" si="0"/><v>10</v></c></row>'
        '<row r="7"><c r="A7" t="inlineStr"><is><t>Drei</t></is></c><c r="D7"><v>1</v></c>'
        '<c r="E7"><f t="shared" si="0"/><v>2</v></c></row>'
        '<row r="8"><c r="D8"><f>SUBTOTAL(109,Aufgaben[Menge])</f><v>16</v></c></row>'
        '<row r="9"><c r="A9"><f t="array" ref="A9:B9">TRANSPOSE(D5:D6)</f><v>10</v></c><c r="B9"><v>5</v></c></row>'
        '</sheetData><mergeCells count="1"><mergeCell ref="A1:B1"/></mergeCells><conditionalFormatting sqref="D5:D7">'
        '<cfRule type="cellIs" priority="1" operator="greaterThan"><formula>8</formula></cfRule></conditionalFormatting>'
        '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/><tableParts count="1">'
        '<tablePart r:id="rId1"/></tableParts>' + EXT + '</worksheet>')
TEXTE = ["Titel", "Thema", "Status", "Termin", "Menge", "Doppelt", "Eins", "offen", "Zwei", "in Arbeit", "fertig"]


def mappe(pfad: Path) -> Path:
    spalten = "".join(f'<tableColumn id="{i}" name="{n}"/>' for i, n in
                      enumerate(("Thema", "Status", "Termin", "Menge", "Doppelt_x000a_x"), 1))
    teile = {
        "[Content_Types].xml": KOPF + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{CT}.sheet.main+xml"/>'
        + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{CT}.worksheet+xml"/>' for i in (1, 2))
        + f'<Override PartName="/xl/styles.xml" ContentType="{CT}.styles+xml"/>'
        f'<Override PartName="/xl/sharedStrings.xml" ContentType="{CT}.sharedStrings+xml"/>'
        f'<Override PartName="/xl/calcChain.xml" ContentType="{CT}.calcChain+xml"/>'
        f'<Override PartName="/xl/tables/table1.xml" ContentType="{CT}.table+xml"/></Types>',
        "_rels/.rels": KOPF + f'<Relationships xmlns="{PR}"><Relationship Id="rId1" Type="{R}/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": KOPF + f'<workbook xmlns="{NS}" xmlns:r="{R}"><sheets><sheet name="Plan" sheetId="1" '
        'r:id="rId1"/><sheet name="Listen" sheetId="2" r:id="rId2"/></sheets><calcPr calcId="191029"/></workbook>',
        "xl/_rels/workbook.xml.rels": KOPF + f'<Relationships xmlns="{PR}">'
        + "".join(f'<Relationship Id="rId{i}" Type="{R}/{t}" Target="{z}"/>' for i, (t, z) in enumerate((
            ("worksheet", "worksheets/sheet1.xml"), ("worksheet", "worksheets/sheet2.xml"), ("styles", "styles.xml"),
            ("sharedStrings", "sharedStrings.xml"), ("calcChain", "calcChain.xml")), 1)) + '</Relationships>',
        "xl/worksheets/sheet1.xml": PLAN,
        "xl/worksheets/sheet2.xml": KOPF + f'<worksheet xmlns="{NS}"><sheetData>' + "".join(
            f'<row r="{z}"><c r="A{z}" t="s"><v>{i}</v></c></row>' for z, i in ((1, 7), (2, 9), (3, 10)))
        + '</sheetData></worksheet>',
        "xl/worksheets/_rels/sheet1.xml.rels": KOPF + f'<Relationships xmlns="{PR}"><Relationship Id="rId1" '
        f'Type="{R}/table" Target="../tables/table1.xml"/></Relationships>',
        "xl/tables/table1.xml": KOPF + f'<table xmlns="{NS}" id="1" name="Aufgaben" displayName="Aufgaben" ref="A4:E8" '
        f'totalsRowCount="1"><autoFilter ref="A4:E7"/><tableColumns count="5">{spalten}</tableColumns></table>',
        "xl/sharedStrings.xml": KOPF + f'<sst xmlns="{NS}" count="11" uniqueCount="11">' + "".join(
            f"<si><t>{t}</t></si>" if t != "Zwei" else "<si><r><t>Zw</t></r><r><rPr><b/></rPr><t>ei</t></r></si>"
            for t in TEXTE) + "</sst>",
        "xl/calcChain.xml": KOPF + f'<calcChain xmlns="{NS}"><c r="D8" i="1"/><c r="E5"/><c r="E6"/><c r="E7"/>'
        '</calcChain>',
        "xl/styles.xml": KOPF + f'<styleSheet xmlns="{NS}"><numFmts count="1"><numFmt numFmtId="164" formatCode="'
        'dd/mm/yyyy;@"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz '
        'val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs '
        'count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3"><xf '
        'numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" '
        'xfId="0" applyNumberFormat="1"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        '</cellXfs></styleSheet>'}
    with zipfile.ZipFile(pfad, "w", zipfile.ZIP_DEFLATED) as z:
        for n, t in teile.items():
            z.writestr(n, t)
    return pfad


def teile(pfad: Path) -> dict:
    with zipfile.ZipFile(pfad) as z:
        return {n: z.read(n) for n in z.namelist()}


def ohne_zellen(xml: bytes) -> str:
    """Blatt ohne den Bereich der Zellen: alles andere muss gleich bleiben."""
    return re.sub(r"<sheetData>.*</sheetData>", "", xml.decode("utf-8"), flags=re.S)


class Basis(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="zellen-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.datei = mappe(self.tmp / "Plan.xlsx")
        self.vorher = teile(self.datei)

    def setze(self, *werte, ersetzen=False):
        return "\n".join(zellen.setzen(str(self.datei), list(werte), ersetzen))

    def xml(self, teil="xl/worksheets/sheet1.xml") -> str:
        return teile(self.datei)[teil].decode("utf-8")

    def zelle(self, ref: str) -> str:
        return re.search(rf'<c r="{ref}"(?:[^>]*/>|.*?</c>)', self.xml()).group(0)

    def nichts(self, text: str, *werte, fehler=zellen.Falsch, **mehr):
        with self.assertRaises(fehler) as x:
            self.setze(*werte, **mehr)
        self.assertIn(text, str(x.exception))
        self.assertEqual(teile(self.datei), self.vorher, "nichts geschrieben")


class Werte(Basis):
    def test_dropdown_tabelle_und_formeln_bleiben(self):
        aus = self.setze({"blatt": "Plan", "zelle": "B5", "wert": "fertig"})
        self.assertEqual(aus, 'Plan!B5: "offen" -> "fertig"')
        nachher = teile(self.datei)
        self.assertEqual(list(nachher), list(self.vorher), "gleiche Teile in gleicher Folge")
        geaendert = {n for n in nachher if nachher[n] != self.vorher[n]}
        self.assertEqual(geaendert, {"xl/worksheets/sheet1.xml", "xl/workbook.xml"})
        blatt = "xl/worksheets/sheet1.xml"
        self.assertIn(EXT, self.xml())
        self.assertEqual(self.xml().count("<x14:dataValidation "), 2)
        neu = b'<c r="B5" t="inlineStr"><is><t xml:space="preserve">fertig</t></is></c>'
        self.assertEqual(nachher[blatt], self.vorher[blatt].replace(b'<c r="B5" t="s"><v>7</v></c>', neu),
                         "nur diese eine Zelle")
        self.assertIn('<calcPr fullCalcOnLoad="1" calcId="191029"/>', self.xml("xl/workbook.xml"))
        self.assertEqual(excel.pruefe(str(self.datei)), ([], ["Plan", "Listen"]))

    def test_arten_und_format(self):
        aus = self.setze({"blatt": "Plan", "zelle": "C5", "wert": "11.02.2027"},
                         {"blatt": "Plan", "zelle": "C6", "wert": "2027-02-11 14:30"},
                         {"blatt": "Plan", "zelle": "D5", "wert": 12.5},
                         {"blatt": "Plan", "zelle": "F5", "wert": "=D5&\"<x>\""},
                         {"blatt": "Plan", "zelle": "A5", "wert": "A & B <c>\nzwei _x0041_"},
                         {"blatt": "Plan", "zelle": "D7", "wert": None},
                         {"blatt": "Plan", "zelle": "B6", "wert": True})
        self.assertIn("Plan!C5: 09.12.2025 -> 11.02.2027", aus)
        self.assertEqual(self.zelle("C5"), '<c r="C5" s="1"><v>46429</v></c>')
        self.assertTrue(self.zelle("C6").startswith('<c r="C6" s="1"><v>46429.604166'))
        self.assertEqual(self.zelle("D5"), '<c r="D5"><v>12.5</v></c>')
        self.assertEqual(self.zelle("F5"), '<c r="F5" s="2"><f>D5&amp;"&lt;x&gt;"</f></c>')
        self.assertIn(">A &amp; B &lt;c&gt;\nzwei _x005F_x0041_</t>", self.xml())
        self.assertEqual(self.zelle("D7"), '<c r="D7"/>')
        self.assertEqual(self.zelle("B6"), '<c r="B6" s="2" t="b"><v>1</v></c>')
        self.assertEqual(ohne_zellen(teile(self.datei)["xl/worksheets/sheet1.xml"]),
                         ohne_zellen(self.vorher["xl/worksheets/sheet1.xml"]))

    def test_datum_nur_mit_datumsformat(self):
        self.setze({"blatt": "Plan", "zelle": "A5", "wert": "11.02.2027"})  # ohne Datumsformat bleibt es Text
        self.assertIn("inlineStr", self.zelle("A5"))
        self.vorher = teile(self.datei)
        self.nichts("kein Datumsformat", {"blatt": "Plan", "zelle": "A5", "wert": "11.02.2027", "typ": "datum"})
        self.nichts("ist kein Datum", {"blatt": "Plan", "zelle": "C5", "wert": "31.02.2027", "typ": "datum"})
        self.setze({"blatt": "Plan", "zelle": "C5", "wert": "offen"})  # Text in einer Datumsspalte, etwa tbd
        self.assertIn('s="1" t="inlineStr"', self.zelle("C5"))

    def test_tabelle_zeile_und_spalte(self):
        aus = self.setze({"tabelle": "aufgaben", "zeile": 6, "spalte": "Status", "wert": "in Arbeit"},
                         {"blatt": "Plan", "tabelle": "Aufgaben", "zeile": 7, "spalte": "Termin", "wert": "01.03.2027"})
        self.assertIn('Plan!B6: leer -> "in Arbeit"', aus)
        self.assertEqual(self.zelle("C7"), '<c r="C7" s="1"><v>46447</v></c>', "fehlende Zelle: Format der Spalte")
        self.assertLess(self.xml().index('r="A7"'), self.xml().index('r="C7"'))
        self.assertLess(self.xml().index('r="C7"'), self.xml().index('r="D7"'))
        self.vorher = teile(self.datei)
        eintrag = {"tabelle": "Aufgaben", "zeile": 6, "spalte": "Status", "wert": "x"}
        self.nichts("Vorhanden: Thema, Status, Termin, Menge, Doppelt x", {**eintrag, "spalte": "Stand"})
        self.nichts("Zeilen 5 bis 7", {**eintrag, "zeile": 8})
        self.nichts("Vorhanden: Aufgaben", {**eintrag, "tabelle": "Plan"})

    def test_neue_zellen_und_zeilen(self):
        self.setze(*({"blatt": "Plan", "zelle": z, "wert": z} for z in ("H6", "G6", "A2", "B12", "A12", "C3")))
        refs = re.findall(r'<c r="([A-Z]+\d+)"', self.xml())
        self.assertEqual(refs, sorted(refs, key=lambda r: zellen.adresse(r)))
        zeilen = [int(z) for z in re.findall(r'<row r="(\d+)"', self.xml())]
        self.assertEqual(zeilen, [1, 2, 3, 4, 5, 6, 7, 8, 9, 12])
        self.assertIn('<dimension ref="A1:H12"/>', self.xml())
        self.assertNotIn("spans", re.search(r'<row r="6"[^>]*>', self.xml()).group(0))
        self.assertEqual(excel.pruefe(str(self.datei))[0], [])

    def test_leeres_blatt_und_vorsatz(self):
        alles = {**self.vorher, "xl/worksheets/sheet2.xml":
                 f'<x:worksheet xmlns:x="{NS}"><x:sheetData/></x:worksheet>'.encode()}
        with zipfile.ZipFile(self.datei, "w") as z:
            for n, t in alles.items():
                z.writestr(n, t)
        self.setze({"blatt": "Listen", "zelle": "B2", "wert": 1})
        self.assertEqual(self.xml("xl/worksheets/sheet2.xml"), f'<x:worksheet xmlns:x="{NS}"><x:sheetData><x:row r="2">'
                         '<x:c r="B2"><x:v>1</x:v></x:c></x:row></x:sheetData></x:worksheet>')


class Schutz(Basis):
    def test_formel_nur_mit_ersetzen(self):
        eintrag = {"blatt": "Plan", "zelle": "E6", "wert": 3}
        self.nichts("Plan!E6: Formel (geteilt)", eintrag, fehler=zellen.Formel)
        self.setze(eintrag, ersetzen=True)
        nachher = teile(self.datei)
        self.assertNotIn("xl/calcChain.xml", nachher, "sonst repariert Excel die Datei")
        self.assertNotIn(b"calcChain", nachher["[Content_Types].xml"] + nachher["xl/_rels/workbook.xml.rels"])
        self.assertEqual(excel.pruefe(str(self.datei))[0], [])
        self.assertIn('<f t="shared" ref="E5:E7" si="0">D5*2</f>', self.xml(), "Ausgang der geteilten Formel bleibt")

    def test_stellen_die_nur_excel_kann(self):
        for zelle, text in (("A4", "Überschrift der Tabelle Aufgaben"), ("A8", "Ergebniszeile der Tabelle Aufgaben"),
                            ("B1", "der Wert steht in A1"), ("B9", "Matrixformel"), ("E5", "gilt auch für E5:E7")):
            with self.subTest(zelle=zelle):
                self.nichts(text, {"blatt": "Plan", "zelle": zelle, "wert": "x"}, ersetzen=True)

    def test_falsche_eintraege_schreiben_nichts(self):
        gut = {"blatt": "Plan", "zelle": "A5", "wert": "x"}
        self.nichts("Eintrag 2", gut, {**gut, "zelle": "A0"})
        self.nichts("steht zweimal", gut, {**gut, "wert": "y"})
        for text, mehr in (("Vorhanden: Plan, Listen", {"blatt": "Gibt es nicht"}), ("typ 'zahlen'", {"typ": "zahlen"}),
                           ("ist keine Zahl", {"wert": "1.234,5", "typ": "zahl"}), ("Semikolon", {"wert": "=IF(A1;1;2)"}),
                           ("Steuerzeichen", {"wert": "a\x07"}), ("unbekannt: format", {"format": "fett"}),
                           ("endliche Zahl", {"wert": float("nan")}), ("entweder zelle", {"zeile": 3})):
            with self.subTest(text=text):
                self.nichts(text, {**gut, **mehr})

    def test_hinweise(self):
        aus = self.setze({"blatt": "Plan", "zelle": "B5", "wert": "erledigt"},
                         {"blatt": "Plan", "zelle": "F5", "wert": "Nord"}, {"blatt": "Plan", "zelle": "A6", "wert": "2"},
                         {"blatt": "Plan", "zelle": "D5", "wert": "7"})
        self.assertIn("Wert steht nicht im Dropdown der Zelle, erlaubt: offen, in Arbeit, fertig", aus)
        self.assertIn('Zelle hat ein Dropdown (Quelle INDIRECT("Orte"))', aus)
        self.assertIn("Formate einzelner Wörter im alten Text entfallen", aus)
        self.assertIn("vorher eine Zahl, jetzt als Text", aus)
        self.assertNotIn("HINWEIS", self.setze({"blatt": "Plan", "zelle": "B5", "wert": "in Arbeit"}))

    def test_datumsformate(self):
        for code, ist in (("dd/mm/yyyy;@", True), ("[$-407]d. mmm yy", True), ("[h]:mm", True), ("0.00", False),
                          ('0 "Tage"', False), ("General", False), ("#,##0 [Red]", False), ("@", False)):
            self.assertEqual(zellen.ist_datumsformat("200", {"200": code}), ist, code)
        self.assertTrue(zellen.ist_datumsformat("14", {}))
        self.assertFalse(zellen.ist_datumsformat("2", {}))


if openpyxl is None:
    class UnterPython312(unittest.TestCase):
        @unittest.skipUnless(hilfe.motor_python(), "python3.12 mit openpyxl fehlt")
        def test_mit_python312(self):
            r = subprocess.run([hilfe.motor_python(), "-B", "-m", "unittest", "-q", "test_zellen"], cwd=str(TESTS),
                               capture_output=True, text=True, timeout=600,
                               env={**os.environ, "KITS_FEHLERPROTOKOLL": "aus"})
            self.assertEqual(r.returncode, 0, r.stderr[-4000:])

else:
    import stand

    class Runden(Basis):
        """Über excel.py zellen: gleicher Schutz wie excel_skript."""

        def setUp(self):
            super().setUp()
            self.zustand = self.tmp / "zustand"
            self.original = self.tmp / "Quelle" / "Plan.xlsx"
            self.original.parent.mkdir()
            shutil.copy(self.datei, self.original)

        def lauf(self, befehl, auftrag, *mehr):
            pfad = self.tmp / f"auftrag{len(list(self.tmp.glob('auftrag*')))}"
            pfad.write_text(auftrag, encoding="utf-8")
            aus = io.StringIO()
            alt, sys.argv = sys.argv, ["excel.py", befehl, str(pfad), str(self.datei), "--zustand", str(self.zustand),
                                       "--original", str(self.original), *mehr]
            try:
                with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus), \
                        __import__("warnings").catch_warnings():
                    __import__("warnings").simplefilter("ignore")
                    code = excel.main()
            finally:
                sys.argv = alt
            return code, aus.getvalue()

        def zellen(self, *werte, mehr=()):
            return self.lauf("zellen", json.dumps({"werte": list(werte)}), *mehr)

        def von_hand(self, alt: str, neu: str):
            """Der Nutzer ändert eine Zelle in Excel, die Dropdowns bleiben dabei erhalten."""
            t = teile(self.datei)
            blatt = "xl/worksheets/sheet1.xml"
            self.assertIn(alt, t[blatt].decode())
            t[blatt] = t[blatt].decode().replace(alt, neu).encode()
            with zipfile.ZipFile(self.datei, "w", zipfile.ZIP_DEFLATED) as z:
                for n, d in t.items():
                    z.writestr(n, d)

        def test_runde_meldet_und_openpyxl_liest(self):
            code, aus = self.zellen({"blatt": "Plan", "zelle": "B5", "wert": "fertig"},
                                    {"blatt": "Plan", "zelle": "C5", "wert": "11.02.2027"})
            self.assertEqual(code, 0, aus)
            self.assertIn("GEÄNDERT in dieser Runde (für die Übergabe):\n  Blatt Plan: Werte B5:C5", aus)
            ws = openpyxl.load_workbook(self.datei)["Plan"]
            self.assertEqual((ws["B5"].value, f"{ws['C5'].value:%d.%m.%Y}"), ("fertig", "11.02.2027"))
            self.assertEqual(ws.tables["Aufgaben"].ref, "A4:E8")
            alt, neu = (stand.merkmale(str(p)) for p in (self.original, self.datei))
            self.assertEqual(stand.unterschied(alt, neu), {"Plan!B5#wert", "Plan!C5#wert"})
            self.assertEqual(stand.verluste(str(self.original), str(self.datei)), [])

        def test_aenderungen_von_hand_bleiben(self):
            self.assertEqual(self.zellen({"blatt": "Plan", "zelle": "B5", "wert": "fertig"})[0], 0)
            self.von_hand('<c r="D6"><v>5</v></c>', '<c r="D6"><v>6</v></c>')
            stand_jetzt = self.datei.read_bytes()
            code, aus = self.zellen({"blatt": "Plan", "zelle": "D6", "wert": 9})
            self.assertEqual(code, 1, aus)
            self.assertIn("VON HAND", aus)
            self.assertIn("HALT  Nichts geschrieben.\nDer Auftrag würde Änderungen von Hand überschreiben:\n"
                          "  Blatt Plan: Werte D6", aus)
            self.assertEqual(self.datei.read_bytes(), stand_jetzt)
            code, aus = self.zellen({"blatt": "Plan", "zelle": "D5", "wert": 9})
            self.assertEqual(code, 0, aus)
            self.assertIn('<c r="D6"><v>6</v></c>', self.xml())
            code, aus = self.zellen({"blatt": "Plan", "zelle": "D6", "wert": 9}, mehr=["--ueberschreiben"])
            self.assertEqual(code, 0, aus)
            self.assertIn("ÜBERSCHRIEBEN auf Wunsch", aus)

        def test_halt_offen_und_zuruecknehmen(self):
            vorher = self.datei.read_bytes()
            code, aus = self.zellen({"blatt": "Plan", "zelle": "E6", "wert": 9})
            self.assertEqual((code, self.datei.read_bytes()), (1, vorher))
            self.assertIn("HALT  Nichts geschrieben.\nEin Wert würde eine Formel ersetzen:\n  Plan!E6", aus)
            code, aus = self.zellen({"blatt": "Plan", "zelle": "Z", "wert": 9})
            self.assertEqual((code, self.datei.read_bytes()), (1, vorher))
            (self.tmp / "~$Plan.xlsx").write_text("")
            self.assertIn("in Excel offen", self.zellen({"blatt": "Plan", "zelle": "D5", "wert": 9})[1])
            (self.tmp / "~$Plan.xlsx").unlink()
            self.assertEqual(self.zellen({"blatt": "Plan", "zelle": "D5", "wert": 9})[0], 0)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(stand.zuruecknehmen(str(self.datei), str(self.zustand)), 0)
            self.assertEqual(self.datei.read_bytes(), vorher)
            self.assertEqual(self.lauf("zellen", "[]")[0], 2)

        def test_excel_skript_verweist_auf_zellen(self):
            """Der Fall aus dem Befund: openpyxl verlöre die Dropdowns, excel_zellen nicht."""
            code, aus = self.lauf("skript", "import sys, openpyxl\nwb = openpyxl.load_workbook(sys.argv[1])\n"
                                            "wb['Plan']['B5'] = 'fertig'\nwb.save(sys.argv[1])\n")
            self.assertEqual(code, 1, aus)
            self.assertIn("Datenüberprüfung (neuere Art)", aus)
            self.assertIn("ohne Rückfrage excel_zellen nehmen", aus)
            self.assertEqual(self.zellen({"blatt": "Plan", "zelle": "B5", "wert": "fertig"})[0], 0)


if __name__ == "__main__":
    unittest.main()
