"""Tests für ohne_server.py und die Wege für die Linux-VM von Cowork (ablage.py, office.py, server.py, kit_basis.py).

Die VM selbst lässt sich am Mac nicht nachbauen (Pfade unter /sessions/), geprüft werden die Bausteine: Umschreiben der
Session-Pfade, die Freigabe für Stufe nachfrage, sandbox-exec nur am Mac, Datenordner in eingebundenen Ordnern.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
os.environ.setdefault("KITS_FEHLERPROTOKOLL", "aus")

import kit_basis  # noqa: E402
import ohne_server  # noqa: E402


def lauf(argv):
    aus, fehler = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler):
        try:
            code = ohne_server.main(argv)
        except SystemExit as e:
            code = e.code
    return code, aus.getvalue(), fehler.getvalue()


class SessionPfade(unittest.TestCase):
    def test_umschreiben(self):
        alt = {"/sessions/alt-a/mnt/Ablage/T/a.pptx": {"original": "/sessions/alt-a/mnt/OneDrive/a.pptx",
                                                       "stand": {"mtime": 1.0}, "liste": ["/sessions/x/mnt/B/c"]},
               "andere": "/Users/ich/a.pptx"}
        neu = ohne_server.vm_umschreiben(alt, "/sessions/neu-b/mnt/")
        self.assertEqual(neu["/sessions/alt-a/mnt/Ablage/T/a.pptx"]["original"], "/sessions/neu-b/mnt/OneDrive/a.pptx")
        self.assertEqual(neu["/sessions/alt-a/mnt/Ablage/T/a.pptx"]["liste"], ["/sessions/neu-b/mnt/B/c"])
        self.assertEqual(neu["andere"], "/Users/ich/a.pptx")

    def test_ablage_schreibt_auch_schluessel_um(self):
        import ablage
        neu = ablage.vm_umschreiben({"/sessions/a/mnt/X/k.pptx": {"original": "/sessions/a/mnt/Y/o.pptx"}},
                                    "/sessions/b/mnt/")
        self.assertEqual(neu, {"/sessions/b/mnt/X/k.pptx": {"original": "/sessions/b/mnt/Y/o.pptx"}})

    def test_am_mac_kein_umschreiben(self):
        import ablage
        if not ablage.VM:
            self.assertEqual(ablage.vm_vorn(), "")


class Datenordner(unittest.TestCase):
    def test_vm_ordner_muster(self):
        self.assertTrue(kit_basis.VM_ORDNER.fullmatch("/sessions/a-b/mnt/Claude Work/.office-daten"))
        self.assertFalse(kit_basis.VM_ORDNER.fullmatch("/sessions/a-b/mnt/.claude/x"))
        self.assertFalse(kit_basis.VM_ORDNER.fullmatch("/tmp/sessions/a/mnt/X"))

    def test_vm_ordner_am_mac_nicht_erlaubt(self):
        with mock.patch.dict(os.environ, {"KITS_DATENORDNER": "/sessions/a/mnt/X/.office-daten"}):
            if os.uname().sysname != "Linux":
                with self.assertRaises(SystemExit):
                    kit_basis.datenordner(WURZEL)


class Freigabe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        daten = Path(self.tmp.name)
        (daten / "config.json").write_text(json.dumps({"ablage": {"ordner": str(daten / "ablage")}}), encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {"KITS_DATENORDNER": str(daten)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_nachfrage_ohne_freigabe_zeigt_nur(self):
        import mcp_basis
        with mock.patch.object(mcp_basis, "bestaetigen", side_effect=AssertionError("kein Dialog")):
            code, aus, _ = lauf(["arbeitskopie_uebertragen", '{"thema": "T", "datei": "a.pptx"}'])
        self.assertEqual(code, 3)
        self.assertIn("Freigabe nötig", aus)

    def test_freigabe_nur_vorn(self):
        code, _, fehler = lauf(["arbeitskopie_uebertragen", "--freigabe", "{}"])
        self.assertEqual(code, 2)
        self.assertIn("direkt hinter dem Skript", fehler)

    def test_freigabe_nicht_fuer_andere_stufen(self):
        code, _, fehler = lauf(["--freigabe", "office_einstellungen", "{}"])
        self.assertEqual(code, 2)

    def test_freigabe_ersetzt_dialog(self):
        import mcp_basis
        alt = mcp_basis.bestaetigen
        try:
            code, aus, _ = lauf(["--freigabe", "arbeitskopie_uebertragen", '{"thema": "T", "datei": "a.pptx"}'])
        finally:
            mcp_basis.bestaetigen = alt
        self.assertEqual(code, 1)  # ohne Arbeitskopie bricht ablage.py ab, aber ohne Dialog
        self.assertNotIn("Freigabe nötig", aus)

    def test_unbekanntes_werkzeug(self):
        code, _, fehler = lauf(["gibt_es_nicht", "{}"])
        self.assertEqual(code, 2)

    def test_lesen_laeuft(self):
        code, aus, _ = lauf(["office_einstellungen"])
        self.assertEqual(code, 0)
        self.assertIn("ablage", aus)


class Einrichten(unittest.TestCase):
    def test_mac_ordner_fuer_pfad_im_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            ablage = Path(tmp).resolve() / "Claude Work"
            ablage.mkdir()
            code, aus, fehler = lauf(["einrichten", "--ablage", str(ablage), "--mac", "/Users/ich/Downloads/",
                                      "--mac", "/Users/ich/Library/CloudStorage/OneDrive-Firma"])
            self.assertEqual(code, 0, fehler)
            self.assertIn("Am Mac: Downloads -> /Users/ich/Downloads", aus)
            cfg = json.loads((ablage / ".office-daten" / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["vm"]["mac"], {"Downloads": "/Users/ich/Downloads",
                                                "OneDrive-Firma": "/Users/ich/Library/CloudStorage/OneDrive-Firma"})
            self.assertEqual(ohne_server.mac_orte(ablage / ".office-daten")["Downloads"], "/Users/ich/Downloads")
            lauf(["einrichten", "--ablage", str(ablage), "--mac", "/Users/ich/Dokumente"])  # ergänzt, ersetzt nicht
            cfg = json.loads((ablage / ".office-daten" / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(cfg["vm"]["mac"]), ["Dokumente", "Downloads", "OneDrive-Firma"])
            for falsch in ("relativ/Downloads", "/sessions/a/mnt/Downloads", "/Users/ich/../x"):
                with self.subTest(falsch=falsch):
                    code, _, _ = lauf(["einrichten", "--ablage", str(ablage), "--mac", falsch])
                    self.assertNotEqual(code, 0)

    def test_mac_ordner_in_der_vm_nur_eingebundene(self):
        with mock.patch.object(ohne_server, "VM", True), \
                mock.patch.object(ohne_server, "einhaengungen", return_value=["/sessions/a/mnt/Downloads"]):
            self.assertEqual(ohne_server.mac_eintraege(["/Users/ich/Downloads"]), {"Downloads": "/Users/ich/Downloads"})
            with self.assertRaises(SystemExit) as fehler:
                ohne_server.mac_eintraege(["/Users/ich/Andere"])
            self.assertIn("Eingebunden: Downloads", str(fehler.exception))


    def test_mac_ordner_mit_zerlegtem_umlaut(self):
        with mock.patch.object(ohne_server, "VM", True), \
                mock.patch.object(ohne_server, "einhaengungen", return_value=["/sessions/a/mnt/Entwürfe"]):
            self.assertEqual(ohne_server.mac_eintraege(["/Users/ich/Entwürfe"]),
                             {"Entwürfe": "/Users/ich/Entwürfe"}, "Name wie in der VM")


class Weg(unittest.TestCase):
    """diagnose nennt den Weg: Stufe 2 (Bash, alles in einer VM), Stufe 3 (Gerätebrücke) oder keinen."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.mnt = Path(tmp.name).resolve() / "sessions" / "a" / "mnt"
        (self.mnt / "Downloads" / "Ablage").mkdir(parents=True)
        self.kopie = self.mnt / "kit" / "werkzeuge" / "office"
        self.kopie.mkdir(parents=True)

    def diagnose(self, wurzel, ordner=("Downloads", "kit"), vm=True, **mehr):
        with mock.patch.object(ohne_server, "VM", vm), mock.patch.object(ohne_server, "WURZEL", Path(wurzel)), \
                mock.patch.object(ohne_server, "einhaengungen", return_value=[str(self.mnt / o) for o in ordner]), \
                mock.patch.dict(os.environ, {"KITS_DATENORDNER": "", "HOME": str(self.mnt / "leer"), **mehr}):
            return lauf(["diagnose"])

    def test_stufe_2_plugin_und_ordner_in_einer_vm(self):
        for ort in ("/root/.claude/plugins/office", self.mnt / ".plugins" / "office"):
            code, aus, _ = self.diagnose(ort)
            self.assertEqual(code, 0, aus)
            self.assertIn("Weg: Stufe 2, Ordner und Plugin in derselben VM, alle Aufrufe über Bash.", aus)

    def test_stufe_3_kopie_im_eingebundenen_ordner(self):
        (self.kopie / "server.py").write_text('VERSION = "9.9.9"\n', encoding="utf-8")
        (self.kopie / "STAND.json").write_text('{"stand": "abc1234"}', encoding="utf-8")
        code, aus, _ = self.diagnose(self.kopie)
        self.assertEqual(code, 0, aus)
        self.assertIn("Weg: Stufe 3, Gerätebrücke. Kopie aus einem eingebundenen Ordner, alle Aufrufe über device_bash",
                      aus)
        self.assertIn("Version: 9.9.9 (Kopie, Stand abc1234)", aus)
        self.assertIn("Datenordner: fehlt, erst einrichten", aus)

    def test_cloud_ohne_ordner_verweist_auf_die_bruecke(self):
        code, aus, _ = self.diagnose("/root/.claude/plugins/office", ordner=())
        self.assertEqual(code, 1)
        self.assertIn("Weg: keiner, Cloud-Umgebung ohne Ordner des Nutzers", aus)
        self.assertIn('device_bash', aus)
        self.assertIn('ls "$HOME"/mnt/*/werkzeuge/office/ohne_server.py', aus)
        self.assertNotIn("Unbekannter Aufbau", aus)
        _code, aus, _ = self.diagnose("/root/x", ordner=(), HOME=str(self.mnt.parent))
        self.assertIn("Unbekannter Aufbau", aus)

    def test_werkzeuge_laufen_dort_nicht(self):
        with mock.patch.object(ohne_server, "VM", True), mock.patch.object(ohne_server, "einhaengungen", return_value=[]), \
                mock.patch.dict(os.environ, {"KITS_DATENORDNER": ""}):
            code, aus, fehler = lauf(["arbeitskopie", '{"aktion": "liste"}'])
        self.assertEqual((code, aus), (1, ""))
        self.assertIn("Nichts ausgeführt: Cloud-Umgebung ohne Ordner", fehler)

    def test_am_mac(self):
        self.assertIn("Weg: Stufe 1, am Mac", self.diagnose("/x", vm=False)[1])

    def test_faehigkeiten_je_dateiart(self):
        with mock.patch.object(ohne_server.importlib.util, "find_spec", lambda m: None if m == "pptx" else object()), \
                mock.patch.object(ohne_server.shutil, "which", lambda p: None):
            zeilen = ohne_server.faehigkeiten()
        self.assertIn("Alle Dateien holen, anlegen, übertragen: ja", zeilen)
        self.assertIn("Excel ändern (excel_zellen, excel_skript): ja", zeilen)
        self.assertIn("Word lesen und ändern (word_*): ja", zeilen)
        self.assertIn("PowerPoint lesen, ändern, prüfen (folien_*): nein, fehlt: pptx", zeilen)
        self.assertIn("Vorschau als Bild: nein, fehlt: soffice, pdftoppm", zeilen)


class Sandbox(unittest.TestCase):
    def test_office_am_mac_mit_sandbox(self):
        import office
        with mock.patch.object(office, "VM", False):
            self.assertEqual(office.abgeschirmt("P", ["x"])[:3], [office.SANDBOX_EXEC, "-p", "P"])
        with mock.patch.object(office, "VM", True):
            self.assertEqual(office.abgeschirmt("P", ["x"]), ["x"])
            self.assertEqual(office.sandbox_profil({}), "")


if __name__ == "__main__":
    unittest.main()
