# Tagesstart ohne die Werkzeuge von apple

Gilt, wenn die Organisation lokale MCP-Server sperrt: `ToolSearch` mit `termine_lesen` findet nichts. Dann fehlen `termine_lesen`, `mail_neues` und `erinnerungen_lesen`. Die übrigen Quellen bleiben wie im Skill.

- **Termine:** Ist Microsoft 365 verbunden, `outlook_calendar_search` mit dem Zeitfenster des Tagesstarts (Wochenstart 7 Tage) ohne `query`, Ortszeit wie im Skill `kalender`. Private Termine sieht der Connector nicht: das unter Infos in einem Halbsatz sagen. Ohne Connector entfällt die Tabelle still.
- **Aufgaben:** Aus `_ausgang/erinnerungen.json` im Ordner der Ablage, nur wenn es die Datei gibt. Den `stand` mit Datum und Uhrzeit in der Zeile In Erinnerungen nennen, ist er älter als ein Tag, dazusagen, dass ein Lauf des Kurzbefehls Claude-Ausgang ihn auffrischt. Erledigtes zeigt der Stand nicht: Der Abgleich mit Erledigtem entfällt. Fehlt die Datei, entfällt der Abgleich still.
- **Vorschläge:** `Erinnerung` und `abhaken` werden zu einer Datei im Ausgang, ausgeführt erst mit dem Kurzbefehl (Skill `erinnerungen`). Das bei der Auswahl in einem Satz sagen.
