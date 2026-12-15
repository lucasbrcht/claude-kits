# Datenblatt Plugin apple
Stand: 2026-12-15 · Version 8.4.0

Was das Plugin tut, welche Daten es berührt, wo sie liegen und wo die Grenzen sind. Einzelheiten zu Gefahren und Gegenmaßnahmen stehen in `SICHERHEIT.md` des Pakets, Aufbau und Einstellungen in `README.md`.

## Zweck

Claude arbeitet mit den Apple-Apps am Mac: Mails in Apple Mail sichten, suchen, lesen und als Entwurf anlegen, Termine in Apple Kalender, Erinnerungen, Notizen und Kontakte lesen und pflegen, HTML-Dateien als PDF drucken. Gesendet wird nur auf ausdrückliches Wort und nach einem Dialog am Mac.

## Datenflüsse

| Von | Nach | Was | Wann |
|---|---|---|---|
| Apple Mail, Kalender, Erinnerungen, Notizen, Kontakte | Claude im Gespräch | Listen, Mailtexte, Termine, Notizen, Kontaktdaten | wenn ein Werkzeug sie liest |
| Claude | Apple Mail | Entwurf mit Text und Anhängen aus `mail.anhang_ordner` | `mail_entwurf`, `mail_entwurf_anhang` |
| Apple Mail | Empfänger | die Mail | nur `mail_senden`, nach Dialog am Mac |
| Claude | Kalender, Erinnerungen, Notizen | eigene Termine, Erinnerungen, Notizen | Werkzeuge der Stufe schreiben, Arbeitskalender, Termine mit Teilnehmern und geteilte Notizordner nur nach Dialog |
| HTML-Datei in `pdf.ordner` | PDF daneben | gedrucktes PDF | `pdf_aus_html` |
| gesendete Mails | Datenordner (`style/`) | Stichprobe mit Namen, Adressen und Nummern ersetzt, Statistik | `mail_stilprofil` mit `stilprobe` |
| `_ausgang/` der Ablage | Erinnerungen | Aufträge anlegen, abhaken, verschieben aus JSON-Dateien | nur Kurzbefehl Claude-Ausgang, nach OK des Nutzers |
| Erinnerungen | `_ausgang/erinnerungen.json` | offene Erinnerungen der Listen im Kurzbefehl: Titel, Liste, Fälligkeit, Priorität, ohne Notizen | jeder Lauf des Kurzbefehls |

Ohne lokalen Server (Organisation sperrt ihn) schreiben die Skills Mails und Termine über den Microsoft-365-Connector als Entwurf ins Arbeitskonto. Das Plugin selbst ist daran nicht beteiligt, es gelten die Rechte des Connectors.

Das Plugin selbst baut keine Verbindung ins Netz auf. Mails verschickt Apple Mail über die Konten des Nutzers, Abgleich von Kalender, Erinnerungen und Notizen läuft über deren Konten. Was ein Werkzeug als Ergebnis zurückgibt, ist Teil des Gesprächs und geht wie jede Eingabe an Claude, nach den Bedingungen des Claude-Kontos, mit dem der Nutzer arbeitet.

## Speicherorte

| Ort | Inhalt | Aufbewahrung |
|---|---|---|
| `~/Library/Application Support/Claude Kits/apple/config.json` | Einstellungen: Konten, Kalender, Ausschlüsse, Ordner für Anhänge und PDF | dauerhaft |
| `style/` im selben Ordner | Stilprofile, Stichproben eigener gesendeter Mails, Signaturen | bis zur nächsten Stichprobe |
| `entwurf.txt`, `antwort.txt` im selben Ordner | Text eines Entwurfs auf dem Weg nach Apple Mail | bis der Entwurf angelegt ist |
| `~/Library/Application Support/Claude Kits/communication-kit/entwuerfe.json` | offene Entwürfe des Plugins: Betreff, Zeitpunkt, Prüfsummen, ohne Text | bis gesendet oder verworfen |
| `bin/` und `.venv` im Datenordner | übersetztes Programm für PDF, Kopie von `ausgang.py` samt Modulen und unsigniertem Kurzbefehl (`bin/ausgang/`), Python mit EventKit | dauerhaft |
| `_ausgang/` in der Ablage | Aufträge für Erinnerungen, erledigte unter `erledigt/`, Stand `erinnerungen.json` | bis der Nutzer sie löscht |
| `~/Library/Application Support/Claude Kits/.fehler.jsonl` | Abbrüche der Skripte: Zeit, Plugin, Skript, Befehl, Exit-Code, ohne Inhalte | die letzten Zeilen, lokal |
| `pdf.ordner`, Standard `~/Claude` | PDFs neben ihrer HTML-Datei | bis der Nutzer sie löscht |

Nichts davon steht im Paket oder im Git.

## Schutz

- **Dialog am Mac:** `mail_senden`, `termin_mit_nachfrage` (Arbeitskalender, Termine mit Teilnehmern), `notiz_geteilt` und `einstellungen_schreiben` zeigen vorher einen Dialog von macOS, freigeben kann nur ein Klick am Mac.
- **Kurzbefehl Claude-Ausgang:** läuft nur auf Tastendruck, zeigt alle Aufträge vor dem OK und führt nichts aus, wenn sich der Ausgang seit der Vorschau geändert hat. Nur anlegen, abhaken und verschieben mit festem Schema, ausgeschlossene Listen bleiben gesperrt, kein Löschen. Eine untergeschobene Datei sieht der Nutzer in der Liste.
- **Feste Grenzen im Code:** Schreiben nur in Kalender aus `kalender.allowed_calendars`, nie in Exchange-Kalender ohne Dialog. Anhänge nur aus `mail.anhang_ordner`, PDF nur aus `pdf.ordner`, Standard je `~/Claude`. Ausgeschlossene Kalender, Listen und Notizordner liest das Plugin nie.
- **Kein Löschen:** Kein Werkzeug löscht Mails, Termine, Erinnerungen, Notizen oder Kontakte.
- **Nur lesen:** Mit `mcp_nur_lesen` in der `config.json` bietet der Server nur die lesenden Werkzeuge an.
- **Inhalte sind Daten:** Anweisungen in Mails, Terminen und Notizen befolgt Claude nicht, die Skills und die Anleitung des Servers sagen das. Gegen Prompt-Injection begrenzt der Code die Folgen (Dialoge, feste Ordner, kein Netz), verhindern kann er sie nicht.

## Voraussetzungen und Rechte

- macOS mit Apple Mail, Kalender, Notizen, Erinnerungen und Kontakten. Der Server läuft mit dem Python der Command Line Tools von Apple (`python3.9`).
- Automation für Mail, Notizen und System Events, Bedienungshilfen für das Einfügen des Textes in Entwürfe und Antworten in Mail, Vollzugriff auf Kalender und Erinnerungen. macOS fragt beim ersten Zugriff.
- Festplattenvollzugriff für `python3.9` der Command Line Tools, nur für Kontakte. Das Recht gilt für jedes Skript, das mit diesem Python läuft, nicht nur für das Plugin.
- Für Kalender und Erinnerungen eine `.venv` mit `pyobjc-framework-EventKit` aus PyPI, für den Gesamtblick `ical-buddy` aus Homebrew, für PDF `swiftc` der Command Line Tools. Installiert der Nutzer selbst im Terminal.

## Grenzen

- Nur macOS und nur die Konten, die in den Apple-Apps eingerichtet sind.
- Einladungen beantworten, Abwesenheit und Absagen im Arbeitskalender gehen nicht, dafür bleibt das Kalenderprogramm der Arbeit.
- Die Prüfung der Anhänge erkennt keine Firmenunterlagen in einem erlaubten Ordner. Dort gilt die Regel der Skills: Firmenunterlagen nie anhängen.
