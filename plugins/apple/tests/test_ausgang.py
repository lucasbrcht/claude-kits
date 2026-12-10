"""Tests für ausgang.py (Kurzbefehl Claude-Ausgang) ohne EventKit und ohne Apple Erinnerungen. Ersatzmodule aus
ersatz_eventkit.py, Listen und Store wie in test_reminders.py.

Aufruf im Kit-Ordner: python3 -B -m unittest discover tests
"""
import contextlib
import io
import json
import tempfile
from pathlib import Path
from unittest import mock

from test_reminders import Basis

import ausgang  # noqa: E402


class Ausgang(Basis):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ordner = Path(tmp.name) / "_ausgang"
        self.ordner.mkdir()

    def auftrag(self, name, **felder):
        daten = {"schema": 1, **felder}
        (self.ordner / name).write_text(json.dumps(daten, ensure_ascii=False), encoding="utf-8")

    def vorschau(self) -> str:
        out, fehler = self.lauf(ausgang.main, "vorschau", "--ordner", str(self.ordner))
        self.assertIsNone(fehler)
        return out

    def ausfuehren(self, eingabe=None, *mehr):
        eingabe = self.vorschau() if eingabe is None else eingabe
        with mock.patch("sys.stdin", io.StringIO(eingabe)):
            return self.lauf(ausgang.main, "ausfuehren", "--ordner", str(self.ordner), *mehr)

    def stand(self) -> dict:
        return json.loads((self.ordner / "erinnerungen.json").read_text(encoding="utf-8"))

    def test_vorschau_zeigt_auftraege_und_aendert_nichts(self):
        self.auftrag("01.json", aktion="anlegen", titel="Arbeit: Angebot prüfen", liste="Aufgaben",
                     faellig="2026-12-11 09:00", prioritaet="hoch", notiz="Mail Max, 10.12.")
        self.auftrag("02.json", aktion="abhaken", titel="Arbeit: Folien schicken")
        self.auftrag("03.json", aktion="verschieben", titel="Arbeit: Review", liste="Aufgaben", faellig="2026-12-14")
        out = self.vorschau()
        self.assertIn("Claude-Ausgang: 3 Aufträge", out)
        self.assertIn("1. Anlegen in Aufgaben: !!! Arbeit: Angebot prüfen, fällig Fr 11.12., 9 Uhr, mit Notiz", out)
        self.assertIn("2. Abhaken: Arbeit: Folien schicken", out)
        self.assertIn("3. Verschieben: Arbeit: Review (Aufgaben), neu fällig Mo 14.12.", out)
        self.assertRegex(out, r"Kennung: [0-9a-f]{12}\n$")
        self.assertEqual(self.s.gespeichert, [])
        self.assertEqual(sorted(p.name for p in self.ordner.iterdir()), ["01.json", "02.json", "03.json"])

    def test_ausfuehren_legt_an_hakt_ab_verschiebt(self):
        offen = self.erinnerung("Arbeit: Folien schicken", tage=1)
        review = self.erinnerung("Arbeit: Review", tage=1)
        self.auftrag("01.json", aktion="anlegen", titel="Arbeit: Angebot prüfen", liste="Aufgaben",
                     faellig="2026-12-11 09:00", notiz="Mail Max, 10.12.")
        self.auftrag("02.json", aktion="abhaken", titel="Arbeit: Folien schicken", liste="Aufgaben")
        self.auftrag("03.json", aktion="verschieben", titel="Arbeit: Review", faellig="2026-12-14")
        out, fehler = self.ausfuehren()
        self.assertIsNone(fehler, out)
        neu = [r for r in self.s.erinnerungen if r.title() == "Arbeit: Angebot prüfen"]
        self.assertEqual(len(neu), 1)
        self.assertEqual(neu[0].notes(), "Mail Max, 10.12.")
        self.assertTrue(offen.isCompleted())
        self.assertEqual(review.dueDateComponents().day(), 14)
        self.assertEqual(sorted(p.name for p in (self.ordner / "erledigt").iterdir()),
                         ["01.json", "02.json", "03.json"])
        self.assertEqual(sorted(p.name for p in self.ordner.iterdir()), ["erinnerungen.json", "erledigt"])
        self.assertIn("OK: Angelegt in Aufgaben: Arbeit: Angebot prüfen", out)
        stand = self.stand()
        self.assertEqual(stand["listen"], ["Aufgaben"])
        self.assertEqual({e["titel"] for e in stand["offen"]}, {"Arbeit: Angebot prüfen", "Arbeit: Review"})
        self.assertEqual(len(stand["ausgefuehrt"]), 3)
        self.assertNotIn("notiz", json.dumps(stand["offen"]))

    def test_fehlschlag_bleibt_liegen_und_steht_im_stand(self):
        self.auftrag("01.json", aktion="abhaken", titel="Gibt es nicht")
        self.auftrag("02.json", aktion="anlegen", titel="X", liste="Unbekannt")
        out, fehler = self.ausfuehren()
        self.assertIsNone(fehler, out)
        self.assertIn("Nicht ausgeführt: Abhaken: Gibt es nicht. Nichts gefunden", out)
        self.assertIn("Liste 'Unbekannt' nicht gefunden oder gesperrt", out)
        self.assertTrue((self.ordner / "01.json").exists())
        self.assertFalse((self.ordner / "erledigt").exists())
        self.assertEqual([e["datei"] for e in self.stand()["nicht_ausgefuehrt"]], ["01.json", "02.json"])

    def test_ausgeschlossene_liste_gesperrt(self):
        self.auftrag("01.json", aktion="anlegen", titel="Geheim", liste="Tagebuch")
        out, _fehler = self.ausfuehren()
        self.assertIn("nicht gefunden oder gesperrt", out)
        self.assertEqual(self.s.gespeichert, [])
        _out, _f = self.lauf(ausgang.main, "stand", "--ordner", str(self.ordner), "--listen", "Tagebuch")
        self.assertEqual(self.stand()["offen"], [])
        self.assertEqual(self.stand()["listen_fehlen"], ["Tagebuch"])

    def test_dublette_wird_nicht_angelegt(self):
        self.erinnerung("Arbeit: Angebot", tage=1)
        tag = (self.heute.date().toordinal() + 1)
        import datetime as dt
        morgen = dt.date.fromordinal(tag).isoformat()
        self.auftrag("01.json", aktion="anlegen", titel="Arbeit: Angebot", liste="Aufgaben", faellig=morgen)
        out, _fehler = self.ausfuehren()
        self.assertIn("steht schon offen", out)
        self.assertEqual(self.s.gespeichert, [])

    def test_schema_fehler_werden_uebersprungen(self):
        self.auftrag("01.json", aktion="loeschen", titel="X")
        self.auftrag("02.json", aktion="anlegen", titel="X", liste="Aufgaben", befehl="rm")
        self.auftrag("03.json", aktion="anlegen", titel="X")
        self.auftrag("04.json", aktion="anlegen", titel="X", liste="Aufgaben", faellig="morgen")
        self.auftrag("05.json", aktion="abhaken", titel="X", faellig="2026-12-12")
        self.auftrag("06.json", aktion="anlegen", titel="X", liste="Aufgaben", prioritaet="sofort")
        (self.ordner / "07.json").write_text("kein json", encoding="utf-8")
        (self.ordner / "08.json").write_text(json.dumps({"schema": 1, "aktion": "anlegen", "titel": "x" * 5000,
                                                         "liste": "Aufgaben"}), encoding="utf-8")
        (self.ordner / "09.json").write_text(json.dumps({"schema": 2, "aktion": "abhaken", "titel": "X"}),
                                             encoding="utf-8")
        out = self.vorschau()
        self.assertIn("keine Aufträge", out)
        for teil in ("01.json (aktion ist", "02.json (Felder befehl", "03.json (liste fehlt", "04.json (faellig als",
                     "05.json (Felder faellig", "06.json (prioritaet ist", "07.json (kein gültiges JSON",
                     "08.json (größer als", "09.json (schema muss 1"):
            self.assertIn(teil, out)
        out, fehler = self.ausfuehren(out)
        self.assertIsNone(fehler)
        self.assertEqual(self.s.gespeichert, [])
        self.assertEqual(len(self.stand()["nicht_ausgefuehrt"]), 9)

    def test_ohne_oder_mit_alter_kennung_nichts(self):
        self.auftrag("01.json", aktion="anlegen", titel="X", liste="Aufgaben")
        _out, fehler = self.ausfuehren("")
        self.assertEqual(fehler, 2)
        alt = self.vorschau()
        self.auftrag("02.json", aktion="anlegen", titel="Untergeschoben", liste="Aufgaben")
        _out, fehler = self.ausfuehren(alt)
        self.assertIn("seit der Vorschau geändert", fehler)
        self.assertEqual(self.s.gespeichert, [])

    def test_erledigt_ueberschreibt_nichts(self):
        (self.ordner / "erledigt").mkdir()
        (self.ordner / "erledigt" / "01.json").write_text("alt", encoding="utf-8")
        self.auftrag("01.json", aktion="anlegen", titel="X", liste="Aufgaben")
        _out, fehler = self.ausfuehren()
        self.assertIsNone(fehler)
        self.assertEqual((self.ordner / "erledigt" / "01.json").read_text(encoding="utf-8"), "alt")
        self.assertTrue((self.ordner / "erledigt" / "01-2.json").exists())

    def test_stand_sortiert_und_nur_gewollte_listen(self):
        self.erinnerung("Später", tage=5)
        self.erinnerung("Ohne Frist")
        self.erinnerung("Bald", tage=1, uhrzeit=(9, 0), prioritaet=1)
        self.erinnerung("Milch", liste=self.einkauf)
        out, fehler = self.lauf(ausgang.main, "stand", "--ordner", str(self.ordner))
        self.assertIsNone(fehler)
        offen = self.stand()["offen"]
        self.assertEqual([e["titel"] for e in offen], ["Bald", "Später", "Ohne Frist"])
        self.assertEqual(offen[0]["prioritaet"], "hoch")
        self.assertRegex(offen[0]["faellig"], r"^\d{4}-\d{2}-\d{2} 09:00$")
        self.assertIn("Stand: 3 offene in Aufgaben", out)
        _out, _f = self.lauf(ausgang.main, "stand", "--ordner", str(self.ordner), "--listen", "Aufgaben",
                             "--listen", "Einkaufsliste")
        self.assertEqual(len(self.stand()["offen"]), 4)

    def test_verweis_und_versteckte_dateien(self):
        ziel = self.ordner.parent / "fremd.json"
        ziel.write_text(json.dumps({"schema": 1, "aktion": "abhaken", "titel": "X"}), encoding="utf-8")
        (self.ordner / "01.json").symlink_to(ziel)
        (self.ordner / ".versteckt.json").write_text("{}", encoding="utf-8")
        out = self.vorschau()
        self.assertIn("01.json (keine einfache Datei)", out)
        self.assertNotIn("versteckt", out)

    def test_aufruf_falsch(self):
        meldung = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(meldung):
            with self.assertRaises(SystemExit) as ende:
                ausgang.main(["loeschen", "--ordner", "x"])
        self.assertEqual(ende.exception.code, 2)


class Kurzbefehl(Basis):
    """Bauplan des Kurzbefehls ohne Kopieren und ohne Signieren."""

    def test_aktionen_und_verknuepfung(self):
        import shlex
        import kurzbefehl
        daten, ordner = Path("/tmp/Daten mit Leerzeichen"), Path("/tmp/Claude Work/_ausgang 'x'")
        plan = kurzbefehl.kurzbefehl(daten, ordner, ["Aufgaben", "Arbeit & Co"])
        ids = [a["WFWorkflowActionIdentifier"] for a in plan["WFWorkflowActions"]]
        self.assertEqual(ids, ["is.workflow.actions.runshellscript", "is.workflow.actions.alert",
                               "is.workflow.actions.runshellscript", "is.workflow.actions.showresult"])
        vorschau, hinweis, ausfuehren, ergebnis = [a["WFWorkflowActionParameters"] for a in plan["WFWorkflowActions"]]
        self.assertTrue(hinweis["WFAlertActionCancelButtonShown"])
        verweis = hinweis["WFAlertActionMessage"]["Value"]["attachmentsByRange"]["{0, 1}"]["OutputUUID"]
        self.assertEqual(verweis, vorschau["UUID"])
        self.assertEqual(ausfuehren["Input"]["Value"]["OutputUUID"], vorschau["UUID"])
        self.assertEqual(ergebnis["Text"]["Value"]["attachmentsByRange"]["{0, 1}"]["OutputUUID"], ausfuehren["UUID"])
        zeile = ausfuehren["Script"].splitlines()[1]
        teile = shlex.split(zeile)
        self.assertEqual(teile[:2], ["exec", kurzbefehl.PYTHON])
        self.assertIn("ausfuehren", teile)
        self.assertEqual(teile[teile.index("--ordner") + 1], str(ordner))
        self.assertEqual([teile[i + 1] for i, t in enumerate(teile) if t == "--listen"], ["Aufgaben", "Arbeit & Co"])
        self.assertNotIn("--listen", vorschau["Script"])
        self.assertIn("MenuBar", plan["WFWorkflowTypes"])


if __name__ == "__main__":
    import unittest
    unittest.main()
