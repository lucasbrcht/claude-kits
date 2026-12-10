# Erinnerungen ohne lokalen Server: Claude-Ausgang

Gilt für den Skill `erinnerungen`, wenn die Werkzeuge des Servers `apple` fehlen, etwa weil die Organisation lokale MCP-Server sperrt (`ToolSearch` mit `erinnerung_anlegen` findet nichts). Claude legt dann je Auftrag eine JSON-Datei in den Ordner `_ausgang/` der Ablage. Am Mac führt der Kurzbefehl Claude-Ausgang sie auf Tastendruck aus: Er zeigt die Liste, nach OK legt er an, hakt ab oder verschiebt, legt die erledigten Dateien nach `_ausgang/erledigt/` und schreibt den Stand nach `_ausgang/erinnerungen.json`. Nichts läuft im Hintergrund, der Nutzer gibt jeden Lauf frei.

## Ordner

`_ausgang/` liegt direkt im Ordner der Ablage, den die Session eingebunden hat. Mit Bereichen ist es der Ordner des Arbeitsbereichs, etwa `Claude Work/_ausgang/`.

Der Weg gilt nur, wenn `_ausgang/erinnerungen.json` schon existiert. Die Datei schreibt jeder Lauf des Kurzbefehls, auch der erste ohne Aufträge, sie zeigt also, dass er eingerichtet ist. Fehlt sie oder ist kein Ordner der Ablage eingebunden, keine Dateien anlegen: Sonst blieben Aufträge liegen, die nie jemand ausführt (etwa wenn der Server nur kurz fehlt oder es den Kurzbefehl nicht gibt). Dann sagen, dass die Werkzeuge für Erinnerungen fehlen, und die Aufgaben im Chat als Liste nennen.

## Schema

Je Auftrag eine Datei, UTF-8, höchstens 4 KB, Name `JJJJMMTT-HHMMSS-<kurz>.json` (Zeitpunkt des Auftrags, `<kurz>` aus Kleinbuchstaben, Ziffern und Bindestrich). Der Kurzbefehl arbeitet die Dateien nach Namen ab. Andere Felder als unten lässt er mit Grund liegen.

| Feld | anlegen | abhaken | verschieben | Inhalt |
|---|---|---|---|---|
| `schema` | Pflicht | Pflicht | Pflicht | immer `1` |
| `aktion` | Pflicht | Pflicht | Pflicht | `anlegen`, `abhaken` oder `verschieben` |
| `titel` | Pflicht | Pflicht | Pflicht | bis 200 Zeichen. Zum Abhaken und Verschieben genau wie im Stand |
| `liste` | Pflicht | wahlweise | wahlweise | Name der Liste, bei abhaken und verschieben nur bei gleichem Titel in zwei Listen |
| `faellig` | wahlweise | nein | Pflicht | `JJJJ-MM-TT` oder `JJJJ-MM-TT HH:MM` (Ortszeit, mit Uhrzeit kommt ein Wecker dazu) |
| `prioritaet` | wahlweise | nein | nein | `hoch`, `mittel`, `niedrig` oder `keine` |
| `notiz` | wahlweise | nein | nein | bis 500 Zeichen, nur die Quelle wie im Skill |
| `erstellt` | wahlweise | wahlweise | wahlweise | Zeitpunkt des Auftrags, nur zur Info |

Beispiele:

```json
{"schema": 1, "aktion": "anlegen", "titel": "Arbeit: Angebot prüfen", "liste": "Aufgaben", "faellig": "2026-12-14 09:00", "prioritaet": "hoch", "notiz": "Mail Max Mustermann, 10.12.", "erstellt": "2026-12-10 14:05"}
```

```json
{"schema": 1, "aktion": "abhaken", "titel": "Arbeit: Folien schicken", "liste": "Aufgaben"}
```

```json
{"schema": 1, "aktion": "verschieben", "titel": "Arbeit: Review vorbereiten", "faellig": "2026-12-16"}
```

Ein Auftrag je Datei, auch bei mehreren Fristen zum selben Titel. Löschen, Titel ändern, Liste wechseln, wieder öffnen und Frist entfernen gibt es auf diesem Weg nicht: sagen, dass der Nutzer es in Erinnerungen selbst macht.

## Stand lesen

`_ausgang/erinnerungen.json` schreibt der Kurzbefehl bei jedem Lauf neu, auch ohne Aufträge:

| Feld | Inhalt |
|---|---|
| `stand` | Zeitpunkt des Laufs |
| `listen` | Listen, die im Stand stehen (im Kurzbefehl festgelegt, Standard Aufgaben) |
| `offen` | je offene Erinnerung `titel`, `liste`, `faellig` (wie oben oder `null`), `prioritaet`. Ohne Notizen |
| `ausgefuehrt` | Dateien des letzten Laufs mit dem Ergebnis |
| `nicht_ausgefuehrt` | Dateien, die liegen geblieben sind, mit Grund |

Der Stand ist so alt wie der letzte Lauf. Immer `stand` mit Datum und Uhrzeit nennen, ist er älter als ein Tag, dazusagen: Ein Lauf des Kurzbefehls frischt ihn auf. Erledigtes zeigt der Stand nicht.

## Ablauf

1. **Anlegen, abhaken, verschieben:** je Auftrag eine Datei mit Write, Felder wie im Skill (Titel mit Vorsatz, Notiz nur mit der Quelle, Liste aus dem Auftrag, sonst Aufgaben). Zum Abhaken und Verschieben den Titel genau aus `offen` im Stand übernehmen, fehlt er dort, fragen.
2. Danach in einer Zeile je Auftrag sagen, was im Ausgang liegt, und einmal: Ausgeführt wird es mit dem Kurzbefehl Claude-Ausgang am Mac.
3. **Offene Aufgaben:** `erinnerungen.json` lesen und wie im Skill nach Listen gruppiert zeigen, Überfälliges zuerst, mit dem Alter des Stands. Liegen unter `nicht_ausgefuehrt` Dateien, sie mit Grund nennen und eine korrigierte Datei anbieten. Die alte löscht der Nutzer selbst.
4. Vor einem neuen Auftrag prüfen, ob dieselbe Datei schon im Ausgang liegt (gleicher Titel und gleiche Aktion), dann keine zweite anlegen.

## Kurzbefehl am Mac (einmalig, im Code-Tab)

`${CLAUDE_PLUGIN_ROOT}/kurzbefehl.py` kopiert `ausgang.py` mit seinen Modulen nach `bin/ausgang/` im Datenordner und baut den Kurzbefehl mit dem Pfad zu `_ausgang/` und den Listen für den Stand. Signieren braucht iCloud: Im Code-Tab geht das nur außerhalb der Sandbox, sonst nennt das Skript den Befehl für das Terminal. Der Nutzer importiert die Datei mit Doppelklick, legt in den Details des Kurzbefehls ein Tastenkürzel fest, erlaubt Skripte (Kurzbefehle, Einstellungen, Erweitert, Skripte ausführen erlauben) und startet ihn einmal ohne Aufträge. Dabei fragt macOS nach Erinnerungen, und es entsteht `_ausgang/erinnerungen.json`, ab dann nutzt Claude den Weg. Nach einem Update des Plugins mit geändertem `ausgang.py` neu bauen.
