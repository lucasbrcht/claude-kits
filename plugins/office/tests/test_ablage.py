"""Tests für ablage.py (bis 7.3 in apple): Arbeitskopie holen, Themen wiederverwenden, Herkunft im Datenordner,
Übertragen in dieselbe Originaldatei mit Stand-Schutz, Pfade aus Cowork, die Grenzen von zeigen und ablage_datei für
sprache.py. Alles in einem Temp-Ordner, der Heimordner ist dort ersetzt.

Aufruf im Plugin-Ordner: python3 -B -m unittest discover tests
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN))

import ablage  # noqa: E402


class AblageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.heim = Path(tmp.name).resolve() / "heim"
        self.daten = Path(tmp.name).resolve() / "daten"
        self.downloads = self.heim / "Ablage"
        self.sharepoint = self.heim / "Library" / "CloudStorage" / "OneDrive-Firma" / "Team - Dokumente" / "Vertrieb"
        for o in (self.daten, self.downloads, self.sharepoint, self.heim / "Documents", self.heim / ".geheim"):
            o.mkdir(parents=True)
        self.original = self.sharepoint / "Pitch.pptx"
        self.original.write_bytes(b"PK original")
        self.cfg = {"ablage": {"intern": str(self.downloads / "Intern"),
                               "kunden": str(self.downloads / "Kunden")}}
        (self.daten / "config.json").write_text(json.dumps(self.cfg))
        self.geoeffnet = self.daten / "geoeffnet.txt"
        programm = Path(tmp.name) / "oeffnen.sh"
        programm.write_text(f'#!/bin/sh\nIFS="|"\necho "$*" >> "{self.geoeffnet}"\n')  # Argumente mit | getrennt
        programm.chmod(0o755)
        for p in (mock.patch.object(ablage, "CONFIG_PATH", self.daten / "config.json"),
                  mock.patch.object(ablage, "DATEN_DIR", self.daten),
                  mock.patch.object(ablage, "HEIM", self.heim),
                  mock.patch.dict(os.environ, {"KITS_OEFFNEN": str(programm), "KITS_FEHLERPROTOKOLL": "aus"})):
            p.start()
            self.addCleanup(p.stop)

    def lauf(self, *argv):
        """(Ausgabe, Exit-Meldung oder None)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                ablage.main(list(argv))
            except SystemExit as e:
                return out.getvalue(), (f"{e.code} {err.getvalue()}" if isinstance(e.code, int) else str(e.code))
        return out.getvalue(), None

    def holen(self, thema="Pitch Q4", pfad=None, *schalter):
        return self.lauf("holen", "--bereich=kunden", f"--thema={thema}", *schalter, "--", str(pfad or self.original))

    @property
    def kopie(self):
        return self.downloads / "Kunden" / "Pitch Q4" / "Pitch.pptx"

    def herkunft(self):
        return json.loads((self.daten / "ablage.json").read_text())["kopien"]

    # ---------- Orte der Ablage (8.3) ----------
    def orte_mit(self, **ablage_block):
        self.cfg["ablage"] = ablage_block
        (self.daten / "config.json").write_text(json.dumps(self.cfg))
        return self.lauf("liste")

    def test_ohne_eintrag_gilt_standard(self):
        for cfg in ({"motor": {}}, {"ablage": {}}, {"ablage": {"_hinweis": "x", "aufbewahren_tage": 30}}):
            with self.subTest(cfg=cfg):
                self.assertEqual(ablage.ablage(cfg), {"": self.heim / "Claude"})
        (self.daten / "config.json").unlink()
        self.assertEqual(ablage.config(), {})
        out, fehler = self.lauf("holen", "--thema=Pitch Q4", "--", str(self.original))
        self.assertIsNone(fehler)
        self.assertEqual((self.heim / "Claude" / "Pitch Q4" / "Pitch.pptx").read_bytes(), b"PK original")
        self.assertIn("In Cowork: Claude/Pitch Q4/Pitch.pptx", out)
        self.assertIn(f"Ablage: {self.heim / 'Claude'} (1 Themen)", self.lauf("liste")[0])

    def test_ordner_frei_waehlbar(self):
        ort = self.heim / "Library" / "CloudStorage" / "Irgendwo" / "Ablage"
        out, fehler = self.orte_mit(ordner=str(ort))
        self.assertIsNone(fehler)
        self.assertIn(f"Ablage: {ort} (noch leer)", out)
        self.assertIsNone(self.lauf("holen", "--thema=T", "--", str(self.original))[1])
        self.assertTrue((ort / "T" / "Pitch.pptx").is_file())
        fehler = self.lauf("holen", "--bereich=kunden", "--thema=T", "--", str(self.original))[1]
        self.assertIn("keine Bereiche, bereich weglassen", str(fehler))

    def test_bereiche_frei_benannt(self):
        out, fehler = self.orte_mit(ordner=str(self.heim / "A"), projekt_1=str(self.heim / "P1"), aufbewahren_tage=7)
        self.assertIsNone(fehler)
        self.assertIn("Bereich projekt_1:", out)
        self.assertIn("Ablage:", out)
        self.orte_mit(kunden=str(self.heim / "K"), intern=str(self.heim / "I"))
        self.assertIn("bereich angeben: kunden, intern",
                      str(self.lauf("holen", "--thema=T", "--", str(self.original))[1]))
        self.assertIn("Bereich x gibt es nicht. Vorhanden: kunden, intern",
                      str(self.lauf("holen", "--bereich=x", "--thema=T", "--", str(self.original))[1]))
        for block, text in (({"Gross": "/a"}, "kein Name"), ({"kunden": "relativ"}, "absolut oder mit ~"),
                            ({"kunden": 3}, "absolut oder mit ~"), ({"aufbewahren_tage": -1}, "Zahl von Tagen")):
            with self.subTest(block=block):
                self.assertIn(text, str(self.orte_mit(**block)[1]))
        self.cfg["ablage"] = ["/a"]
        (self.daten / "config.json").write_text(json.dumps(self.cfg))
        self.assertIn("muss ein Objekt", str(self.lauf("liste")[1]))

    def test_alte_themen_und_sicherungen(self):
        self.holen()
        alt = 1_000_000_000  # 2001
        os.utime(self.kopie, (alt, alt))
        out = self.lauf("liste")[0]
        self.assertIn("älter als 90 Tage", out)
        self.assertIn("Aufräumen vorschlagen", out)
        self.cfg["ablage"]["aufbewahren_tage"] = 0
        (self.daten / "config.json").write_text(json.dumps(self.cfg))
        self.assertNotIn("älter als", self.lauf("liste")[0])
        wurzel = self.daten / "ablage-sicherung"
        for name, zeit in (("alt", alt), ("frisch", None), ("eigen", alt)):
            (wurzel / name).mkdir(parents=True)
            (wurzel / name / "a.pptx").write_bytes(b"PK")
            if zeit:
                os.utime(wurzel / name / "a.pptx", (zeit, zeit))
        ablage.sicherungen_aufraeumen(wurzel, 0, behalten=wurzel / "eigen")
        self.assertEqual(len(list(wurzel.iterdir())), 3)  # 0 behält alle
        ablage.sicherungen_aufraeumen(wurzel, 90, behalten=wurzel / "eigen")
        self.assertEqual(sorted(p.name for p in wurzel.iterdir()), ["eigen", "frisch"])

    # ---------- holen ----------
    def test_holen_legt_ordner_und_kopie_an(self):
        out, fehler = self.holen()
        self.assertIsNone(fehler)
        self.assertEqual(self.kopie.read_bytes(), b"PK original")
        self.assertIn("In Cowork: Kunden/Pitch Q4/Pitch.pptx", out)
        self.assertEqual(sorted(p.name for p in self.sharepoint.iterdir()), ["Pitch.pptx"])  # nichts neben dem Original
        self.assertEqual(sorted(p.name for p in self.kopie.parent.iterdir()), ["Pitch.pptx"])  # keine Hilfsdateien
        eintrag = self.herkunft()[str(self.kopie)]
        self.assertEqual(eintrag["original"], str(self.original))
        self.assertEqual(eintrag["stand"]["groesse"], len(b"PK original"))

    # ---------- Pfad für den Chat ----------
    def test_pfad_im_chat_bei_holen_zeigen_und_uebertragen(self):
        out, _ = self.holen()
        datei = f"Pfad im Chat: {self.kopie}"
        self.assertIn(datei, out.splitlines())
        self.assertNotIn("computer://", out)
        self.assertIn(datei, self.holen()[0].splitlines())  # auch, wenn es sie schon gibt
        out, _ = self.lauf("zeigen", "--bereich=kunden", "--thema=Pitch Q4", "--", "Pitch.pptx")
        self.assertIn(datei, out.splitlines())
        out, _ = self.lauf("zeigen", "--bereich=kunden", "--thema=Pitch Q4")
        self.assertEqual([z for z in out.splitlines() if z.startswith("Pfad im Chat")],
                         [f"Pfad im Chat: {self.kopie.parent}"])  # Ordner: der Ordner selbst
        self.kopie.write_bytes(b"PK neu")
        out, _ = self.lauf("--ausfuehren", "uebertragen", "--bereich=kunden", "--thema=Pitch Q4", "--", "Pitch.pptx")
        self.assertIn(f"Pfad im Chat: {self.original}", out.splitlines())

    def test_chat_pfad_ab_icloud_drive_sonst_am_mac(self):
        icloud = "/Users/ich/Library/Mobile Documents/com~apple~CloudDocs"
        with mock.patch.object(ablage, "VM", False):
            for mac, erwartet in (
                    (f"{icloud}/Downloads/Claude Work/T/a b.pdf", "Downloads/Claude Work/T/a b.pdf"),
                    (f"{icloud}/Downloads/Claude Work/T/", "Downloads/Claude Work/T"),
                    ("/Users/ich/Library/CloudStorage/OneDrive-Firma&Co.KG/Team – Ä/a.pptx",
                     "/Users/ich/Library/CloudStorage/OneDrive-Firma&Co.KG/Team – Ä/a.pptx"),
                    ("/Users/ich/Claude/T/a.pptx", "/Users/ich/Claude/T/a.pptx")):
                with self.subTest(mac=mac):
                    self.assertEqual(ablage.chat_pfad(Path(mac), {}), erwartet)
                    self.assertEqual(ablage.pfad_zeilen(Path(mac), {}), [f"Pfad im Chat: {erwartet}"])

    def test_pfad_im_chat_in_der_vm(self):
        cfg = {"vm": {"mac": {"Downloads": "/Users/ich/Downloads/", "Kaputt": "/sessions/x/mnt/K", "Leer": 3,
                              "Ablage": "/Users/ich/Library/Mobile Documents/com~apple~CloudDocs/Downloads/Ablage"}}}
        datei = Path("/sessions/s-1/mnt/Downloads/Claude Work/T/a.pptx")
        with mock.patch.object(ablage, "VM", True):
            self.assertEqual(ablage.mac_ort(datei, cfg), "/Users/ich/Downloads/Claude Work/T/a.pptx")
            self.assertEqual(ablage.pfad_zeilen(datei, cfg), ["Pfad im Chat: /Users/ich/Downloads/Claude Work/T/a.pptx"])
            self.assertEqual(ablage.chat_pfad(Path("/sessions/s-1/mnt/Ablage/T/a.pdf"), cfg), "Downloads/Ablage/T/a.pdf")
            # iCloud Drive selbst eingebunden: ohne vm.mac schon die Wurzel
            self.assertEqual(ablage.chat_pfad(Path("/sessions/s-1/mnt/com~apple~CloudDocs/Downloads/C/T/a.pdf"), {}),
                             "Downloads/C/T/a.pdf")
            for fremd in ("/sessions/s-1/mnt/OneDrive/a.pptx", "/sessions/s-1/mnt/Kaputt/a.pptx",
                          "/sessions/s-1/mnt/uploads/a.pptx", "/tmp/a.pptx"):
                with self.subTest(fremd=fremd):
                    self.assertEqual(ablage.mac_ort(Path(fremd), cfg), "")
                    self.assertTrue(ablage.pfad_zeilen(Path(fremd), cfg)[0].startswith("Pfad im Chat: fehlt"))
            self.assertEqual(ablage.mac_ort(datei, {"vm": []}), "")

    # ---------- Teilvergleich: nur Metadaten am Original neu (8.8) ----------
    TYPEN = ('<Types xmlns="t"><Default Extension="xml" ContentType="x"/>'
             '<Override PartName="/ppt/slides/slide1.xml" ContentType="s"/>{extra}</Types>')
    RELS = '<Relationships xmlns="r"><Relationship Id="rId1" Type="o" Target="ppt/presentation.xml"/>{extra}' \
           '</Relationships>'

    def deck(self, pfad, folie="Folie A", core="alt", sharepoint=False):
        typen_extra = '<Override PartName="/customXml/item1.xml" ContentType="c"/>' if sharepoint else ""
        rels_extra = '<Relationship Id="rId9" Type="c" Target="customXml/item1.xml"/>' if sharepoint else ""
        with zipfile.ZipFile(pfad, "w") as z:
            z.writestr("[Content_Types].xml", self.TYPEN.format(extra=typen_extra))
            z.writestr("_rels/.rels", self.RELS.format(extra=rels_extra))
            z.writestr("ppt/presentation.xml", "<p/>")
            z.writestr("ppt/slides/slide1.xml", f"<s>{folie}</s>")
            z.writestr("docProps/core.xml", f"<c>{core}</c>")
            if sharepoint:
                z.writestr("customXml/item1.xml", "<i/>")

    def uebertragen(self, *schalter):
        return self.lauf("--ausfuehren", "uebertragen", "--bereich=kunden", "--thema=Pitch Q4", *schalter, "--",
                         "Pitch.pptx")

    def test_nur_metadaten_neu_erst_mit_schalter(self):
        self.deck(self.original)
        self.holen()
        self.assertIn("ppt/slides/slide1.xml", self.herkunft()[str(self.kopie)]["stand"]["teile"])
        self.assertNotIn("docProps/core.xml", self.herkunft()[str(self.kopie)]["stand"]["teile"])
        self.deck(self.kopie, folie="Folie B")  # Runde von Claude
        self.deck(self.original, core="SharePoint", sharepoint=True)  # SharePoint speichert neu, Inhalt gleich
        _out, fehler = self.uebertragen()
        self.assertIn("nur Metadaten", str(fehler))
        self.assertIn("metadaten", str(fehler))
        with zipfile.ZipFile(self.original) as z:
            self.assertEqual(z.read("ppt/slides/slide1.xml"), b"<s>Folie A</s>")  # nichts geschrieben
        out, fehler = self.uebertragen("--metadaten")
        self.assertIsNone(fehler)
        self.assertIn("Metadaten des Originals", out)
        self.assertEqual(self.original.read_bytes(), self.kopie.read_bytes())
        sicherung = next((self.daten / "ablage-sicherung").glob("*/Pitch.pptx"))
        with zipfile.ZipFile(sicherung) as z:
            self.assertIn("customXml/item1.xml", z.namelist())  # der Stand von SharePoint ist gesichert
        self.assertIn("ppt/slides/slide1.xml", self.herkunft()[str(self.kopie)]["stand"]["teile"])

    def test_inhalt_geaendert_nennt_teile_und_schalter_hilft_nicht(self):
        self.deck(self.original)
        self.holen()
        self.deck(self.kopie, folie="Folie B")
        self.deck(self.original, folie="Folie C", core="neu")  # jemand hat an Folie 1 gearbeitet
        for schalter in ((), ("--metadaten",)):
            with self.subTest(schalter=schalter):
                _out, fehler = self.uebertragen(*schalter)
                self.assertIn("Geändert: ppt/slides/slide1.xml.", str(fehler))
                self.assertNotIn("docProps", str(fehler))
        with zipfile.ZipFile(self.original) as z:
            self.assertEqual(z.read("ppt/slides/slide1.xml"), b"<s>Folie C</s>")

    def test_nur_metadaten_und_kopie_unveraendert(self):
        self.deck(self.original)
        self.holen()
        self.deck(self.original, core="SharePoint", sharepoint=True)
        out, fehler = self.uebertragen()
        self.assertIsNone(fehler)
        self.assertIn("nichts zu übertragen", out)

    def test_ohne_teile_wie_bisher(self):
        self.holen()  # kein ZIP: keine Teile, der alte Schutz gilt
        self.assertIsNone(self.herkunft()[str(self.kopie)]["stand"]["teile"])
        self.kopie.write_bytes(b"PK neu")
        self.original.write_bytes(b"PK anders")
        _out, fehler = self.uebertragen("--metadaten")
        self.assertIn("seit dem Holen geändert", str(fehler))
        self.assertNotIn("Geändert:", str(fehler))
        self.assertEqual(self.original.read_bytes(), b"PK anders")

    def test_verzeichnisse_ohne_metadaten_gleich(self):
        alt = self.RELS.format(extra="").encode()
        neu = self.RELS.format(extra='<Relationship Id="rId9" Type="c" Target="../customXml/item1.xml"/>').encode()
        self.assertEqual(ablage.verzeichnis_normal(alt), ablage.verzeichnis_normal(neu))
        anders = self.RELS.format(extra='<Relationship Id="rId9" Type="c" Target="ppt/x.xml"/>').encode()
        self.assertNotEqual(ablage.verzeichnis_normal(alt), ablage.verzeichnis_normal(anders))
        bombe = b'<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
        self.assertEqual(ablage.verzeichnis_normal(bombe), bombe)  # nie entpacken, roh vergleichen
        self.assertFalse(ablage.meta_ziel("ppt/docProps.xml"))
        self.assertTrue(ablage.meta_ziel("/docProps/app.xml"))

    def test_metadaten_nur_fuer_uebertragen(self):
        self.assertIn("nur für uebertragen", str(self.lauf("holen", "--thema=T", "--metadaten", "--", "x")[1]))

    def test_gleiches_thema_wiederverwenden(self):
        self.holen()
        self.kopie.write_bytes(b"PK iteration 2")
        out, fehler = self.holen(thema="pitch q4")
        self.assertIsNone(fehler)
        self.assertIn("gibt es schon", out)
        self.assertEqual(self.kopie.read_bytes(), b"PK iteration 2")  # Iterationen bleiben
        self.assertEqual([p.name for p in (self.downloads / "Kunden").iterdir()], ["Pitch Q4"])

    def test_neu_nur_ohne_offene_aenderungen(self):
        self.holen()
        self.kopie.write_bytes(b"PK iteration 2")
        _out, fehler = self.holen("Pitch Q4", None, "--neu")
        self.assertIn("nicht übertragen", fehler)
        self.assertEqual(self.kopie.read_bytes(), b"PK iteration 2")
        self.kopie.write_bytes(b"PK original")
        self.original.write_bytes(b"PK von anderen")
        out, fehler = self.holen("Pitch Q4", None, "--neu")
        self.assertIsNone(fehler)
        self.assertEqual(self.kopie.read_bytes(), b"PK von anderen")

    def test_gleicher_name_aus_anderer_quelle(self):
        self.holen()
        anderes = self.heim / "Documents" / "Pitch.pptx"
        anderes.write_bytes(b"PK anders")
        _out, fehler = self.holen("Pitch Q4", anderes)
        self.assertIn("anderes Thema", fehler)
        self.assertEqual(self.kopie.read_bytes(), b"PK original")

    def test_quellen_grenzen(self):
        faelle = {self.heim / ".geheim" / "a.docx": "versteckt",
                  self.heim / "Library" / "Preferences" / "a.docx": "Heimordner",
                  self.heim / "Documents" / "skript.sh": "Nur Dokumente",
                  self.heim.parent / "fremd.docx": "Heimordner"}
        for pfad, meldung in faelle.items():
            pfad.parent.mkdir(parents=True, exist_ok=True)
            pfad.write_bytes(b"x")
            self.assertIn(meldung, str(self.holen("T", pfad)[1]), pfad)
        verweis = self.heim / "Documents" / "verweis.pptx"
        verweis.symlink_to(self.original)
        self.assertIn("Verweis", str(self.holen("T", verweis)[1]))
        self.assertIn("absolut", str(self.holen("T", "Pitch.pptx")[1]))
        self.holen()
        self.assertIn("schon in der Ablage", str(self.holen("T", self.kopie)[1]))
        for thema in ("../x", "a/b", ".versteckt"):
            self.assertTrue(str(self.holen(thema)[1]).startswith("2 "), thema)

    # ---------- Pfade aus Cowork ----------
    def test_pfad_aus_cowork(self):
        vm = "/sessions/froh-test/mnt/Vertrieb/Pitch.pptx"
        out, fehler = self.holen("Pitch Q4", vm)
        self.assertIsNone(fehler)
        self.assertIn(f"Original: {self.original}", out)
        doppelt = self.heim / "Documents" / "Vertrieb"
        doppelt.mkdir()
        (doppelt / "Pitch.pptx").write_bytes(b"x")
        self.assertIn("mehrfach", str(self.holen("Anderes", vm)[1]))
        self.assertIn("finde ich am Mac nicht", str(self.holen("T", "/sessions/x/mnt/Fehlt/a.pptx")[1]))
        self.assertIn("nur in Cowork", str(self.holen("T", "/sessions/x/mnt/uploads/a.pptx")[1]))

    # ---------- übertragen ----------
    def test_uebertragen_nur_mit_ausfuehren_und_in_dieselbe_datei(self):
        self.holen()
        self.kopie.write_bytes(b"PK neue Fassung")
        inode = self.original.stat().st_ino
        out, fehler = self.lauf("uebertragen", "--bereich=kunden", "--thema=Pitch Q4", "--", "Pitch.pptx")
        self.assertIsNone(fehler)
        self.assertIn("Vorschau", out)
        self.assertEqual(self.original.read_bytes(), b"PK original")
        out, fehler = self.lauf("--ausfuehren", "uebertragen", "--bereich=kunden", "--thema=Pitch Q4", "--",
                                "Pitch.pptx")
        self.assertIsNone(fehler)
        self.assertEqual(self.original.read_bytes(), b"PK neue Fassung")
        self.assertEqual(self.original.stat().st_ino, inode)  # dieselbe Datei, nicht gelöscht und neu angelegt
        self.assertEqual(sorted(p.name for p in self.sharepoint.iterdir()), ["Pitch.pptx"])
        sicherung = next((self.daten / "ablage-sicherung").glob("*/Pitch.pptx"))
        self.assertEqual(sicherung.read_bytes(), b"PK original")
        # weitere Iteration nach dem Übertragen, das Original trägt jetzt den neuen Stand
        self.kopie.write_bytes(b"PK dritte Fassung")
        _out, fehler = self.lauf("--ausfuehren", "uebertragen", "--bereich=kunden", "--thema=Pitch Q4", "--",
                                 "Pitch.pptx")
        self.assertIsNone(fehler)
        self.assertEqual(self.original.read_bytes(), b"PK dritte Fassung")
        self.assertEqual(sicherung.read_bytes(), b"PK neue Fassung")

    def test_ausfuehren_nur_vorn(self):
        self.holen()
        _out, fehler = self.lauf("uebertragen", "--ausfuehren", "--bereich=kunden", "--thema=Pitch Q4", "--",
                                 "Pitch.pptx")
        self.assertIn("direkt hinter dem Skript", str(fehler))
        self.assertTrue(str(self.lauf("--ausfuehren", "liste")[1]).startswith("2 "))

    def test_stand_schutz(self):
        self.holen()
        self.kopie.write_bytes(b"PK neue Fassung")
        self.original.write_bytes(b"PK von anderen")
        _out, fehler = self.lauf("--ausfuehren", "uebertragen", "--bereich=kunden", "--thema=Pitch Q4", "--",
                                 "Pitch.pptx")
        self.assertIn("seit dem Holen geändert", fehler)
        self.assertEqual(self.original.read_bytes(), b"PK von anderen")

    def test_office_offen_und_original_weg(self):
        self.holen()
        self.kopie.write_bytes(b"PK neue Fassung")
        sperre = self.sharepoint / "~$Pitch.pptx"
        sperre.write_bytes(b"")
        args = ("--ausfuehren", "uebertragen", "--bereich=kunden", "--thema=Pitch Q4", "--", "Pitch.pptx")
        self.assertIn("in Office geöffnet", str(self.lauf(*args)[1]))
        sperre.unlink()
        self.original.rename(self.sharepoint / "Umbenannt.pptx")
        self.assertIn("fehlt am alten Ort", str(self.lauf(*args)[1]))

    def test_ohne_herkunft_nicht_uebertragbar(self):
        ordner = self.downloads / "Kunden" / "Frei"
        ordner.mkdir(parents=True)
        (ordner / "x.docx").write_bytes(b"x")
        _out, fehler = self.lauf("--ausfuehren", "uebertragen", "--bereich=kunden", "--thema=Frei", "--", "x.docx")
        self.assertIn("keine bekannte Herkunft", fehler)

    def test_unveraendert_nichts_zu_tun(self):
        self.holen()
        out, fehler = self.lauf("--ausfuehren", "uebertragen", "--bereich=kunden", "--thema=Pitch Q4", "--",
                                "Pitch.pptx")
        self.assertIsNone(fehler)
        self.assertIn("nichts zu übertragen", out)

    # ---------- liste, herkunft, zeigen ----------
    def test_liste_und_herkunft(self):
        self.holen()
        self.kopie.write_bytes(b"PK neue Fassung")
        out, fehler = self.lauf("liste")
        self.assertIsNone(fehler)
        self.assertIn("- Pitch Q4", out)
        self.assertIn("Pitch.pptx: aus Vertrieb, geändert, nicht übertragen", out)
        self.assertIn("Bereich intern:", out)
        out, _ = self.lauf("herkunft", "--bereich=kunden", "--thema=Pitch Q4", "--", "Pitch.pptx")
        self.assertIn(f"Original: {self.original}", out)

    def test_zeigen_nur_in_ablage(self):
        self.holen()
        out, fehler = self.lauf("zeigen", "--bereich=kunden", "--thema=Pitch Q4", "--", "Pitch.pptx")
        self.assertIsNone(fehler)
        self.assertEqual(self.geoeffnet.read_text().strip().split("|"), [str(self.kopie)])
        pdf = self.kopie.parent / "Bericht.pdf"
        pdf.write_bytes(b"%PDF-")
        self.assertIsNone(self.lauf("zeigen", "--finder", "--", str(pdf))[1])
        self.assertEqual(self.geoeffnet.read_text().splitlines()[-1].split("|"), ["-R", str(pdf)])
        html = self.kopie.parent / "seite.html"
        html.write_text("<script></script>")
        self.lauf("zeigen", "--", str(html))
        self.assertEqual(self.geoeffnet.read_text().splitlines()[-1].split("|"), ["-R", str(html)])  # nur im Finder
        self.assertIn("Zeigen nur", str(self.lauf("zeigen", "--", str(self.original))[1]))
        neben = self.downloads / "Bericht.pdf"  # 8.0: pdf.ordner von apple zählt nicht mehr, nur die Ablage
        neben.write_bytes(b"%PDF-")
        self.assertIn("Zeigen nur in der Ablage", str(self.lauf("zeigen", "--", str(neben))[1]))
        verweis = self.kopie.parent / "v.pdf"
        verweis.symlink_to(self.original)
        self.assertIn("Verweis", str(self.lauf("zeigen", "--", str(verweis))[1]))

    def test_ablage_datei_fuer_andere_skripte(self):
        self.holen()
        cfg = ablage.config()
        self.assertEqual(ablage.ablage_datei(cfg, "kunden", "Pitch Q4", "Pitch.pptx"), self.kopie)
        self.assertEqual(ablage.ablage_datei(cfg, "", "", str(self.kopie)), self.kopie.resolve())
        with self.assertRaisesRegex(SystemExit, "Nur Arbeitskopien in der Ablage"):
            ablage.ablage_datei(cfg, "", "", str(self.original))
        with self.assertRaisesRegex(SystemExit, "keine Datei"):
            ablage.ablage_datei(cfg, "", "", str(self.kopie.parent))

    # ---------- anlegen (8.2) ----------
    def test_anlegen_nimmt_neue_datei_auf(self):
        """Eine Datei, die der Skill pptx im Thema gebaut hat, wird Arbeitskopie ohne Original: Ausgang im
        Datenordner, liste und herkunft nennen das, übertragen bricht ab."""
        ordner = self.downloads / "Kunden" / "All Hands"
        ordner.mkdir(parents=True)
        neu = ordner / "OnePager.pptx"
        neu.write_bytes(b"PK neu")
        self.assertIn("keine bekannte Herkunft", str(self.lauf("herkunft", "--bereich=kunden", "--thema=All Hands",
                                                                  "--", "OnePager.pptx")[1]))
        out, fehler = self.lauf("anlegen", "--bereich=kunden", "--thema=all hands", "--", "OnePager.pptx")
        self.assertIsNone(fehler)
        self.assertIn(f"Neue Datei: {neu}", out)
        self.assertIn("nicht übertragbar", out)
        eintrag = self.herkunft()[str(neu)]
        self.assertTrue(eintrag["neu"])
        self.assertIsNone(eintrag["original"])
        ausgang = Path(eintrag["ausgang"])
        self.assertEqual(ausgang.read_bytes(), b"PK neu")
        self.assertTrue(str(ausgang).startswith(str(self.daten / "ablage-ausgang")))
        self.assertEqual(sorted(p.name for p in ordner.iterdir()), ["OnePager.pptx"])  # nichts neben der Datei
        out, _ = self.lauf("herkunft", "--bereich=kunden", "--thema=All Hands", "--", "OnePager.pptx")
        self.assertIn(f"Ausgang: {ausgang}", out)
        self.assertNotIn("Original:", out)
        self.assertIn("OnePager.pptx: neu angelegt, nicht übertragbar", self.lauf("liste")[0])
        neu.write_bytes(b"PK geaendert")
        _out, fehler = self.lauf("--ausfuehren", "uebertragen", "--bereich=kunden", "--thema=All Hands", "--",
                                 "OnePager.pptx")
        self.assertIn("kein Original", fehler)
        self.assertIn("schon Arbeitskopie", str(self.lauf("anlegen", "--bereich=kunden", "--thema=All Hands", "--",
                                                         "OnePager.pptx")[1]))
        self.assertIn("arbeitskopie anlegen", str(self.holen("Anderes", neu)[1]))  # holen aus der Ablage: Hinweis

    def test_anlegen_aus_vorlage(self):
        import zipfile
        vorlage = self.sharepoint / "Master.potx"
        typ = b'<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.'
        with zipfile.ZipFile(vorlage, "w") as z:
            z.writestr("[Content_Types].xml", typ + b'presentationml.template.main+xml"/>')
            z.writestr("ppt/presentation.xml", "<p:presentation/>")
        out, fehler = self.lauf("anlegen", "--bereich=kunden", "--thema=All Hands", f"--vorlage={vorlage}", "--",
                                "OnePager.pptx")
        self.assertIsNone(fehler, out)
        neu = self.downloads / "Kunden" / "All Hands" / "OnePager.pptx"
        with zipfile.ZipFile(neu) as z:
            self.assertIn(b"presentationml.presentation.main+xml", z.read("[Content_Types].xml"))
        self.assertEqual(sorted(p.name for p in self.sharepoint.iterdir()), ["Master.potx", "Pitch.pptx"])
        self.assertIn(f"Vorlage: {vorlage}", out)
        self.assertIn("aus Vorlage Master.potx", self.lauf("liste")[0])
        # gleiche Datei noch einmal, falsche Endung, Vorlage aus der Ablage, --vorlage nur für anlegen
        self.assertIn("schon Arbeitskopie", str(self.lauf("anlegen", "--bereich=kunden", "--thema=All Hands",
                                                         f"--vorlage={vorlage}", "--", "OnePager.pptx")[1]))
        self.assertIn("wird eine .pptx", str(self.lauf("anlegen", "--bereich=kunden", "--thema=All Hands",
                                                        f"--vorlage={vorlage}", "--", "Brief.docx")[1]))
        self.assertIn("Endung", str(self.lauf("anlegen", "--bereich=kunden", "--thema=All Hands", "--", "x.potx")[1]))
        out, fehler = self.lauf("anlegen", "--bereich=kunden", "--thema=Zweites", f"--vorlage={neu}", "--",
                                "Kopie.pptx")
        self.assertIsNone(fehler, out)
        self.assertEqual(self.lauf("holen", "--bereich=kunden", "--thema=X", f"--vorlage={vorlage}", "--",
                                   str(self.original))[1][:1], "2")

    def test_anlegen_raeumt_alte_ausgaenge_auf(self):
        ordner = self.downloads / "Kunden" / "Neu"
        ordner.mkdir(parents=True)
        for name in ("a.pptx", "b.pptx"):
            (ordner / name).write_bytes(b"PK " + name.encode())
            self.lauf("anlegen", "--bereich=kunden", "--thema=Neu", "--", name)
        self.assertEqual(len(list((self.daten / "ablage-ausgang").iterdir())), 2)
        (ordner / "a.pptx").rename(ordner.parent / "weg.pptx")  # der Nutzer verschiebt sie
        (ordner / "c.pptx").write_bytes(b"PK c")
        self.lauf("anlegen", "--bereich=kunden", "--thema=Neu", "--", "c.pptx")
        self.assertEqual(len(list((self.daten / "ablage-ausgang").iterdir())), 2)

    def test_ohne_abschnitt_ablage(self):
        (self.daten / "config.json").write_text(json.dumps({"motor": {}}))
        self.assertIn("keine Bereiche", str(self.holen()[1]))
        self.assertIsNone(self.lauf("holen", "--thema=Pitch Q4", "--", str(self.original))[1])
        self.assertTrue((self.heim / "Claude" / "Pitch Q4" / "Pitch.pptx").is_file())


if __name__ == "__main__":
    unittest.main()
