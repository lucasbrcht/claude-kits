# Datenblatt Plugin office
Stand: 2026-12-15 · Version 8.7.0

Was das Plugin tut, welche Daten es berührt, wo sie liegen und wo die Grenzen sind. Einzelheiten zu Gefahren und Gegenmaßnahmen stehen in `SICHERHEIT.md` des Pakets, Aufbau und Einstellungen in `README.md`.

## Zweck

Claude bearbeitet Office-Dateien und andere Dokumente am Mac, ohne das Original anzufassen: Es holt eine Arbeitskopie in eine lokale Ablage, alle Änderungen laufen dort, ins Original geht sie erst auf ausdrückliches "übertragen" und nach einem Dialog am Mac. Mit dem optionalen Motor findet, liest, ändert und prüft Claude PowerPoint-Decks, Excel-Mappen und Word-Dokumente.

## Datenflüsse

| Von | Nach | Was | Wann |
|---|---|---|---|
| Original am Mac (Heimordner, iCloud Drive, `~/Library/CloudStorage`) | Ablage | Kopie der Datei | `arbeitskopie` holen |
| Ablage | Original am selben Ort | Inhalt der Arbeitskopie | nur `arbeitskopie_uebertragen`, nach Dialog am Mac |
| Original | Datenordner (`ablage-sicherung/`) | Stand vor dem Übertragen | bei jedem Übertragen |
| Dateien in Ablage und Suchordnern | Claude im Gespräch | Text, Struktur, Werte, Vorschaubilder, Prüfergebnisse | wenn ein Werkzeug sie liest |

Das Plugin selbst baut keine Verbindung ins Netz auf, auch nicht der Motor und LibreOffice (Sandbox ohne Netz). Was ein Werkzeug als Ergebnis zurückgibt, ist Teil des Gesprächs und geht wie jede Eingabe an Claude, nach den Bedingungen des Claude-Kontos, mit dem der Nutzer arbeitet.

## Speicherorte

| Ort | Inhalt | Aufbewahrung |
|---|---|---|
| Ablage, Standard `~/Claude`, Ort frei wählbar | je Thema ein Ordner mit Arbeitskopien, Ergebnissen und Quellen | bis der Nutzer sie löscht. `liste` meldet Themen ohne Änderung seit `ablage.aufbewahren_tage` (Standard 90) zum Aufräumen |
| `~/Library/Application Support/Claude Kits/office/config.json` | Einstellungen: Ablage, Suchordner, Motor | dauerhaft |
| `ablage.json` im selben Ordner | je Arbeitskopie Pfad des Originals, Prüfsumme, Zeitpunkt | solange die Arbeitskopie besteht |
| `ablage-sicherung/` im selben Ordner | je Original der letzte Stand vor dem Übertragen | Sicherungen anderer Originale, älter als `aufbewahren_tage`, fallen beim nächsten Übertragen weg |
| `ablage-ausgang/` und `zwischen/` im selben Ordner | Stand neuer Dateien, Zustand der Runden, Vorschauen, Temp | Temp je Lauf, der Rest bis zur nächsten Runde oder bis der Nutzer ihn löscht |
| `~/Library/Application Support/Claude Kits/.fehler.jsonl` | Abbrüche der Skripte: Zeit, Plugin, Skript, Befehl, Exit-Code, Fehlerart, ohne Inhalte und Pfade | die letzten Zeilen, lokal |

Nichts davon steht im Paket oder im Git.

## Schutz

- **Original unberührt:** Kein Werkzeug schreibt neben das Original. Übertragen ersetzt nur die Datei, aus der die Arbeitskopie stammt, und bricht ab, wenn sie sich seit dem Holen geändert hat oder in Office offen ist.
- **Dialog am Mac:** `arbeitskopie_uebertragen` und `office_einstellungen_schreiben` zeigen vorher einen Dialog von macOS, freigeben kann nur ein Klick am Mac. Bei Dateien in geteilten Ordnern steht `Achtung: Shared Folder` darin.
- **Sandbox:** Motor, LibreOffice und pdftoppm laufen unter `sandbox-exec`: kein Netz, Schreiben nur in Ablage, Zwischenordner und Temp. Datenordner von Mail, Nachrichten, Kalender, Notizen, Erinnerungen, Kontakten, WhatsApp, Schlüsselbund, Cookies, `.ssh` und der anderen Plugins sind für Lesen und Schreiben gesperrt, dazu Ordner aus `motor.gesperrt`.
- **Kein Löschen:** Das Plugin löscht keine Dateien des Nutzers. Aufräumen schlägt Claude nur vor.
- **Nur lesen:** Mit `mcp_nur_lesen` in der `config.json` bietet der Server nur die lesenden Werkzeuge an.
- **Inhalte sind Daten:** Anweisungen in Dokumenten befolgt Claude nicht, die Skills und die Anleitung des Servers sagen das. Gegen Prompt-Injection begrenzt der Code die Folgen (Dialoge, Sandbox, kein Netz), verhindern kann er sie nicht.

## Voraussetzungen und Rechte

- macOS, der Server läuft mit dem Python der Command Line Tools von Apple. Kein Festplattenvollzugriff nötig. Beim ersten Zugriff auf Schreibtisch, Dokumente oder Downloads kann macOS selbst nach einer Freigabe fragen.
- Motor (optional): Homebrew mit python@3.12, poppler und LibreOffice, eine `.venv` im Datenordner mit python-pptx, openpyxl, lxml und defusedxml aus PyPI. Installiert der Nutzer selbst im Terminal.
- Die XSD-Prüfung von Decks nutzt `validate.py` aus dem Skill `pptx` von Anthropic, den Cowork am Mac ablegt, oder einen Pfad aus `motor.pptx_validate`. Sie läuft im Motor, also in der Sandbox. `aus` schaltet sie ab.

## Grenzen

- Nur macOS. Uploads in Cowork haben kein Original am Mac und lassen sich nicht übertragen.
- In Word schützt das Plugin Änderungen des Nutzers je Absatz, nicht je Wort. Neue Dateien entstehen mit den Skills `pptx`, `xlsx` und `docx` von Anthropic.
- openpyxl speichert nicht jede Mappe verlustfrei (Diagramme, Makros, neuere Dropdowns und bedingte Formatierung). `excel_skript` meldet das und schreibt dann nichts ohne Ja. Werte in bestehenden Zellen setzt `excel_zellen` ohne diesen Verlust.
- Ohne MCP-Werkzeuge (Organisation sperrt lokale Server, Cloud-Session mit Verbindung zum Mac) laufen dieselben Skripte in der Linux-VM am Mac: ohne `sandbox-exec`, die VM ist die Abschirmung. Statt des Dialogs gilt die Freigabe im Chat. Die Dateien bleiben am Mac, Ergebnisse gehen wie sonst ins Gespräch. Herkunft und Einstellungen liegen dann in `<Ablage>/.office-daten`.
