# Plugin office

Dokumente bearbeiten, ohne das Original anzufassen, für Cowork und den Code-Tab, ein lokaler MCP-Server. Claude holt eine Arbeitskopie je Thema in die Ablage, alle Runden laufen darin, ins Original geht sie erst auf ausdrückliches "übertragen". Mit dem Motor findet, liest, ändert und prüft Claude PowerPoint-Decks, Excel-Mappen und Word-Dokumente und zeigt sie als Vorschau. Neue Folien entstehen aus Musterfolien einer Vorlage oder mit den Skills `pptx`, `xlsx` und `docx` von Anthropic, danach werden sie mit `anlegen` zur Arbeitskopie. Nichts verlässt das Gerät über das Plugin: kein Netz, auch nicht für LibreOffice.

Neutral und ohne Kontext: Das Plugin taugt auch für Kollegen mit Mac. Regeln eines Kunden oder Arbeitgebers (Vorlagen, Add-ins) gehören in den Kontextordner des Nutzers, nie in die Skills.

Was das Plugin bewusst nicht kann: löschen, neue Dateien oder Ordner neben dem Original anlegen, das Original direkt bearbeiten.

## Installation

In Cowork: Seitenleiste oben > Plugins oder Anpassen (je nach App, nicht Einstellungen > Plugins) > Add marketplace mit `lucasbrcht/claude-kits` (Sync automatically), dann `office` installieren. In Claude Code:

```
/plugin install office --marketplace lucasbrcht/claude-kits
```

Die Grundstufe braucht nur macOS und läuft gleich nach der Installation, die Ablage liegt dann in `~/Claude`. Den Motor richtet `/basis:einrichten` ein, die Anleitung im Skill `dateien` (`references/einrichten.md`) oder der Abschnitt Motor für Office in `INSTALL.md` des Pakets. Was das Plugin liest, schreibt und wohin nichts geht: `DATENBLATT.md`.

## Werkzeuge

Der Server `server.py` (über `.mcp.json` mit dem Python der Command Line Tools, Unterbau `mcp_basis.py`) ruft die Skripte ohne Shell auf. Höchstens 15 Werkzeuge (`GRENZE_OFFICE` in `tests/test_server.py`).

| Stufe | Grundstufe | Motor |
|---|---|---|
| lesen | `office_einstellungen` | `folien_finden`, `folien_lesen`, `folien_pruefen`, `word_lesen` |
| schreiben | `arbeitskopie` (holen, anlegen, liste, zeigen, zuruecknehmen mit Motor), `sprache` (prüfen oder setzen, .pptx und .docx) | `folien_aendern`, `excel_zellen`, `excel_skript`, `excel_fertig`, `word_aendern`, `office_vorschau` |
| nachfrage | `arbeitskopie_uebertragen` (Arbeitskopie ins Original, Dialog von macOS mit `Achtung: Shared Folder` bei geteilten Ordnern), `office_einstellungen_schreiben` (Abschnitte der `config.json`, Dialog mit den Abschnitten) | |

Mit `mcp_nur_lesen` bleiben die lesenden Werkzeuge. Fehlt der Motor, melden seine Werkzeuge das mit Installationszeile, die Grundstufe läuft weiter.

**Runden und Änderungen von Hand:** `excel_skript` und `folien_aendern` arbeiten auf dem aktuellen Stand der Arbeitskopie. Jede Runde läuft über `motor/stand.py`: Merkmale je Zelle, Format, Tabelle, Form, Text und Folie nach der letzten Runde liegen im Zustandsordner, Abweichungen meldet die nächste Runde als VON HAND und schützt sie. Die Änderung entsteht in einer Kopie im Temp-Ordner und geht nur ohne Überschneidung zurück (bei Excel auch ohne Verlust durch openpyxl), sonst HALT, `ueberschreiben` nur nach Ja des Nutzers. Danach stehen die geänderten Bereiche unter GEÄNDERT. `arbeitskopie` mit `aktion` zuruecknehmen setzt die letzte Runde zurück, solange niemand die Datei danach geändert hat.

**Werte in Excel:** `excel_zellen` setzt Text, Zahl, Datum oder Formel in bestehende Zellen, ohne openpyxl. `motor/zellen.py` ändert nur die Stellen dieser Zellen im XML des Blatts. Dazu kommt ein Schalter in `workbook.xml`, und `calcChain.xml` entfällt, wenn eine Formel ersetzt wird (Excel baut sie neu auf). Alle anderen Teile der Datei bleiben Byte für Byte gleich. So bleiben Dropdowns und bedingte Formatierung neuerer Art, Tabellen, Formeln, Diagramme und Makros, und die Zelle behält ihr Format. Excel rechnet beim Öffnen neu (`fullCalcOnLoad`). Der Stand-Schutz ist derselbe wie bei `excel_skript`. Zeilen, Spalten, Überschriften von Tabellen und Matrixformeln ändert es nicht, das bleibt `excel_skript`.

**Word:** `word_aendern` ändert Stellen, Absätze und Tabellenzeilen direkt im XML (`motor/word.py`), als Runde mit demselben Schutz wie bei Excel und PowerPoint. Word hat keine festen Adressen: Jeder Absatz bekommt eine Kennung, die beim Abgleich mit dem letzten Stand mitwandert, auch wenn davor Absätze dazukommen. Text, Format und Inhalt (Bilder, Felder, Kommentare) zählen je Absatz getrennt. Was Word beim Speichern selbst setzt (rsid, Sprache, Prüfmarken, geteilte Läufe), zählt nicht. Längere Texte, die der Nutzer entfernt hat, kommen nicht als neuer Absatz zurück.

**Neue Dateien:** `arbeitskopie` mit `aktion` anlegen macht eine neue Datei zur Arbeitskopie ohne Original, aus einer Vorlage (.potx, .dotx, .xltx werden .pptx, .docx, .xlsx) oder so, wie ein Skill sie im Thema gebaut hat. Den Stand beim Anlegen hebt `ablage-ausgang/` im Datenordner auf, er steht in den Runden für das Original: So erkennt schon die erste Runde Änderungen von Hand, und Altlasten der Vorlage zählen in der Prüfung nicht. Danach setzt der Server die Sprache und prüft das Deck. Übertragen gibt es für neue Dateien nicht.

**Gestaltung:** `folien_pruefen` meldet zusätzlich als WARNUNG, ohne dass sie als Fund zählen: getippte Aufzählungszeichen, Schrift unter 10 pt, Formen über den Folienrand und Textfelder auf einer Form ohne eigenen Text. `folien_aendern` behebt das mit `absaetze` und `punkt` (echte Aufzählung) und mit `in_form` (Text in die Form, Textfeld weg). `sprache` ergänzt lang auch an Textstellen ohne Sprache, wie python-pptx sie schreibt. `stand.py` zählt einen Lauf ohne `a:rPr` wie einen mit leerem, so wird das keine Änderung von Hand.

**Prüfung von Decks:** `folien_pruefen` prüft Zip, XML, Inhaltstypen, alle Verweise in allen Teilen, fehlende Ziele von Beziehungen und eingebettete Schriften ohne Datei (daran scheitert PowerPoint, die XSD-Prüfung merkt es nicht), dazu die bekannten Fallen. `[trash]/` von PowerPoint für Mac zählt nie. Die XSD-Prüfung nimmt `validate.py` aus `motor.pptx_validate` oder sucht den Skill pptx, den Cowork am Mac ablegt, und braucht `defusedxml` in der `.venv`.

## Ohne MCP-Werkzeuge

Sperrt eine Organisation lokale Server oder läuft die Session in der Cloud (claude.ai mit Verbindung zum Mac), ruft Claude dieselben Werkzeuge über `ohne_server.py` auf. Den Weg wählt es selbst, die Reihenfolge steht in `skills/dateien/references/ohne-server.md`, `python3 ohne_server.py diagnose` nennt ihn. Das gilt für alle Dateiarten.

In einer Cloud-Session liegt das Plugin in der Cloud, die Dateien liegen am Mac. Damit beides zusammenkommt, braucht es eine Kopie von office in einem Ordner, den du zur Session hinzufügst: `<Ordner>/werkzeuge/office/`. Der Ordner liegt lokal, nicht in iCloud Drive, OneDrive oder SharePoint.

**Anlegen und nachziehen**, im Terminal mit dem Paketordner:

```bash
python3 "<Paketordner>/plugins/pflege/paket.py" --werkzeuge "<Ordner>"
```

- Der Befehl kopiert die Skripte und `motor/` ohne Tests, schreibt nur Unterschiede und entfernt, was es in der Quelle nicht mehr gibt. `STAND.json` nennt Version und Commit. Synchronisierte Ordner lehnt er ab.
- Quelle ist immer `plugins/office` im Repo. In der Kopie nichts ändern, der nächste Lauf überschreibt es.
- Nach jedem Update von office einmal ausführen. `diagnose` nennt die Version der Kopie.
- Einfacher mit einem festen Ort: Steht der Ordner in `werkzeuge` der Einrichtung (`einrichtung.json` oder `einrichtung.<name>.json`), reicht `--werkzeuge` ohne Ordner. `--apply` zieht die Kopie dann mit nach, der Trockenlauf und `--pruefen` melden eine veraltete.
- Einmal je Ablage richtet Claude `<Ablage>/.office-daten` ein (Herkunft der Arbeitskopien, Pfade am Mac für den Pfad im Chat).

## Skills

| Skill | Inhalt |
|---|---|
| `dateien` | Ablage je Thema, Holen, Übertragen, Aufräumen, Sprache, PDF aus HTML. Gilt für alle Formate |
| `folien` | bestehende Decks finden, lesen, ändern, prüfen, Vorschau, Sprache nach jeder Änderung |
| `excel` | bestehende Mappen ändern, prüfen, nachrechnen. Original vorher schließen, Excel öffnet nie zwei Mappen gleichen Namens |
| `word` | bestehende Dokumente lesen und ändern, Änderungen des Nutzers bleiben |

## Aufbau

| Datei | Aufgabe |
|---|---|
| `server.py` | Werkzeuge, Stufen, Umzug aus 7.3, Start des Motors unter `sandbox-exec` |
| `ablage.py` | Arbeitskopien: `holen`, `liste`, `zeigen`, `uebertragen` mit Stand-Schutz (Prüfsumme), Sperrdatei von Office und Sicherung. Nennt zu jeder Datei `Pfad im Chat` (unter iCloud Drive ab dessen Wurzel, sonst Pfad am Mac) als Hinweis, den Klick zur Datei liefert die Karte aus `SendUserFile` |
| `sprache.py` | Sprache von .pptx und .docx prüfen und setzen, nur in der Ablage |
| `office.py` | Vorschau (PDF, PNG) und Nachrechnen mit LibreOffice und pdftoppm, mit dem Python des Servers |
| `ohne_server.py` | dieselben Werkzeuge ohne MCP, in der VM von Cowork oder über die Gerätebrücke, mit `diagnose` und `einrichten` |
| `sperren.py` | gesperrte Orte und Regeln für `sandbox-exec`, gemeinsam für Server und `office.py` |
| `motor/` | `finden.py`, `lesen.py`, `pruefen.py`, `aendern.py` mit `uebernehmen.py`, `excel.py`, `zellen.py` (Werte direkt im XML), `word.py`, `stand.py` (Runden, Änderungen von Hand, zurücknehmen), `gemeinsam.py`. Laufen mit der `.venv` (python-pptx, openpyxl, lxml, defusedxml) |
| `kit_basis.py`, `mcp_basis.py` | gleich in `apple`, `chat` und `office`, nur zusammen ändern |

## Sandbox des Motors

Jedes Skript in `motor/` und jeder Python-Code für Excel läuft unter `sandbox-exec`: kein Netz, Schreiben nur im Zwischenordner, in Temp und in den Ordnern der Ablage, kein Lesen der gesperrten Orte. Gesperrt sind immer die Datenordner von Mail, Kalender, Notizen, Erinnerungen, Kontakten, Nachrichten und WhatsApp wie in `kit.json` von `apple` und `chat`, Schlüsselbund, Cookies, Safari, `.ssh`, `.gnupg`, die Datenordner der anderen Plugins und das Fehlerprotokoll, dazu `motor.gesperrt`. Ohne Sandbox läuft nichts, es gibt keinen Schalter dafür.

`office.py` nimmt Eingaben nur aus dem Thema der Ablage, jeden Pfadteil mit `O_NOFOLLOW`, wandelt eine Kopie in `staging/` um und legt PDF und Bilder per rename über den Ordner-Deskriptor in `zwischen/vorschau`. LibreOffice und pdftoppm laufen unter `sandbox-exec` ohne Verbindungen ins Netz und ohne Zugriff auf die gesperrten Orte.

## Datenordner

`~/Library/Application Support/Claude Kits/office/`, nicht im Git und nicht im Plugin:

| Ort | Inhalt |
|---|---|
| `config.json` | Abschnitte `ablage`, `motor`, `suche` (Vorlage `config.example.json`) |
| `ablage.json`, `ablage-sicherung/` | Herkunft und Stand jeder Arbeitskopie, alter Stand vor dem letzten Übertragen |
| `ablage-ausgang/` | Stand neuer Dateien beim Anlegen, Vergleich für die Runden, verwaiste fallen beim nächsten Anlegen weg |
| `.venv` | python3.12 mit python-pptx, openpyxl, lxml, defusedxml (für Bash gesperrt) |
| `zwischen/` | `listen`, `zustand` (je Arbeitskopie Stand und Stand davor), `vorschau`, `tmp`: einziger Schreibort des Motors außer Ablage und Temp |
| `staging/`, `libreoffice-profil/`, `libreoffice-rechnen/` | für `office.py`, für den Motor nicht beschreibbar |

Fehlt die `config.json`, legt der Server beim ersten Start eine mit der Ablage in `~/Claude` an (`erststart`), so läuft office ohne Einrichtung und ohne andere Plugins. Gelesen und geschrieben wird sie über `office_einstellungen` und `office_einstellungen_schreiben` (Dialog am Mac), mit dem Plugin `apple` auch über dessen `einstellungen` mit `plugin` office.

**Umzug aus 7.3:** Fehlt `ablage` in der eigenen `config.json`, übernimmt der Server beim ersten Start den Abschnitt aus der `config.json` von `apple` und kopiert `ablage.json` und `ablage-sicherung/` aus dessen Datenordner. Die Dateien bei `apple` bleiben liegen.

## config.json

| Feld | Bedeutung |
|---|---|
| `ablage.ordner` | Ordner der Ablage je Thema (Ergebnisse, Quellen, Arbeitskopien), absolut oder mit `~`. Ohne Eintrag `~/Claude`. Fehlt der Ordner, legt das erste `holen` ihn an |
| `ablage.<name>` | weitere Bereiche mit eigenem Ordner, Name aus Kleinbuchstaben, Ziffern, `-` und `_`. Gibt es Bereiche, nennt jeder Aufruf seinen `bereich`, `arbeitskopie` mit `liste` zeigt alle. Bis 8.2 hießen sie fest `privat` und `arbeit`, bestehende Einstellungen laufen unverändert weiter |
| `ablage.aufbewahren_tage` | Themen ohne Änderung seit so vielen Tagen meldet `liste` zum Aufräumen, Sicherungen anderer Originale in `ablage-sicherung/`, die älter sind, fallen beim nächsten Übertragen weg. Standard 90, 0 schaltet beides ab |
| `suche.ordner` | Ordner, in denen `folien_finden` ohne eigenen `ordner` sucht |
| `motor.gesperrt` | weitere Ordner, die der Motor weder lesen noch schreiben darf, etwa der Kontextordner. Ein falscher Eintrag bricht ab |
| `motor.umgebung` | `FONTCONFIG_FILE` für LibreOffice, sonst Ersatzschriften |
| `motor.pptx_validate` | Pfad zu `validate.py` aus dem Skill `pptx` von Anthropic für die XSD-Prüfung. Leer sucht der Server ihn unter `~/Library/Application Support/*/local-agent-mode-sessions/skills-plugin/`, `aus` schaltet die XSD-Prüfung ab |

## Voraussetzungen

- Grundstufe: macOS, der Server startet mit `/Library/Developer/CommandLineTools/usr/bin/python3`.
- Motor: `brew install python@3.12 poppler`, `brew install --cask libreoffice`, eine `.venv` im Datenordner mit `pip install python-pptx openpyxl lxml defusedxml`. Befehle in `INSTALL.md`.

## Tests

Im Plugin-Ordner `python3 -B -m unittest discover tests`, dazu mit `/Library/Developer/CommandLineTools/usr/bin/python3` (so startet der Server) und mit `python3.12`, wenn python-pptx und lxml dort installiert sind: Ohne sie überspringen sich die Folien-Tests. `sandbox-exec`, `soffice` und `pdftoppm` ersetzen in den Tests Skripte, die Profile prüft ein Test mit dem echten `sandbox-exec` auf Syntax.
