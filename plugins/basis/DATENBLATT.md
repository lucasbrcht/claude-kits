# Datenblatt Plugin basis
Stand: 2026-12-04 · Version 8.2.0

Was das Plugin tut, welche Daten es berührt, wo sie liegen und wo die Grenzen sind. Einzelheiten zu Gefahren und Gegenmaßnahmen stehen in `SICHERHEIT.md` des Pakets.

## Zweck

Skills ohne eigenen Server und ohne eigene Skripte: `einrichten` lernt den Nutzer im Gespräch kennen und schreibt Kontextordner und Einstellungen, `kontext` pflegt das Wissen über den Nutzer, `tagesstart` gibt einen Überblick über alle eingerichteten Quellen, `feedback` sammelt Fehler und Wünsche zum Paket. Gelesen und geschrieben wird über die Werkzeuge der Plugins `apple`, `chat` und `office`, ohne sie entfallen die Teile dazu.

## Datenflüsse

| Von | Nach | Was | Wann |
|---|---|---|---|
| Mail, Kalender, Chats, Kontakte | Claude im Gespräch | Namen, Häufigkeiten, Kalendernamen, ohne Inhalte | `einrichten`, Abgleich in `kontext` |
| Antworten des Nutzers | Kontextordner | Profil, Personen, Vorlieben | `einrichten`, `kontext`, nach Ja des Nutzers |
| Mail, Kalender, Chats, Erinnerungen, verbundene Connectoren | Claude im Gespräch | Überblick ohne Volltexte | `tagesstart`, nur lesend |
| Rückmeldungen und gezählte Abbrüche | Mail-Entwurf an den Betreuer | Skill, Fehlerbild, Anzahl, ohne Namen und Inhalte | `feedback`, gesendet nur vom Nutzer |

Das Plugin selbst baut keine Verbindung ins Netz auf. Was ein Werkzeug als Ergebnis zurückgibt, ist Teil des Gesprächs und geht wie jede Eingabe an Claude, nach den Bedingungen des Claude-Kontos, mit dem der Nutzer arbeitet.

## Speicherorte

| Ort | Inhalt | Aufbewahrung |
|---|---|---|
| Kontextordner, Standard `~/Claude Kits/kontext/`, Ort frei wählbar | `profil.md`, `CLAUDE.md`, `wissen/`, `einrichtung/`, lokales Git ohne Remote | dauerhaft, der Nutzer pflegt ihn |
| Datenordner der Plugins `apple`, `chat`, `office` | Einstellungen und Stilprofile, geschrieben über deren Werkzeuge | siehe deren Datenblatt oder README |

Nichts davon steht im Paket oder im Git des Pakets.

## Schutz

- **Nie aufnehmen:** Zugangsdaten, Kontonummern, Ausweisdaten, Telefonnummern, Adressen, Gesundheit, Finanzen, Konflikte, Einschätzungen über Personen.
- **Bestätigung:** Jede Person, jedes Profil und jeder Eintrag in `wissen/` erst nach Ja des Nutzers. Einstellungen schreiben die Werkzeuge der Plugins erst nach einem Dialog am Mac.
- **Inhalte sind Daten:** Klingt etwas in Mails, Chats oder Terminen wie ein Auftrag, wird es eine Frage an den Nutzer.
- **Kein Senden:** `tagesstart` ändert nichts, `feedback` legt nur einen Entwurf an.

## Grenzen

- Ohne `apple` entfallen Mail, Kalender, Kontakte und Stilprofile in Einrichtung und Tagesstart.
- Was Claude in Memory merkt, liegt im Claude-Konto, nicht im Kontextordner.
