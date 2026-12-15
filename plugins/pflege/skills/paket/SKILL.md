---
name: paket
description: Das Paket claude-kits im Code-Tab pflegen mit paket.py, Einstellungen und CLAUDE.md der Instanz neu schreiben, vor einem Release prüfen und ZIPs bauen. Nicht für das erste Kennenlernen (Skill einrichten) und den Kontext selbst (Skill kontext).
---

# paket

> **Plugin-Ordner: `${CLAUDE_PLUGIN_ROOT}`.** Befehle wie unten: absoluter Pfad, je ein eigener Befehl ohne `cd`, Pipe oder Umleitung.

Der Alltag läuft in Cowork über die Werkzeuge der Plugins. `paket.py` gehört zur Pflege im Code-Tab: Es lädt die Plugins aus dem Paketordner, schreibt die `CLAUDE.md` der Instanz aus `profil.md` und Index des Kontextordners, wenige Rechte für die Pflege und die Sperren der Apple-Datenordner in die `settings.json`. Der Paketordner ist die Ablage von claude-kits mit `einrichtung.json` und `.claude-plugin/marketplace.json`, standardmäßig `~/Claude Kits/claude-kits`.

## Bausteine

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/paket.py"                      # Trockenlauf, ändert nichts
python3 "${CLAUDE_PLUGIN_ROOT}/paket.py" --apply              # schreibt settings.json und CLAUDE.md
python3 "${CLAUDE_PLUGIN_ROOT}/paket.py" --pruefen            # Skills, gleiche Dateien, Sicherheit, Doku, Vorlagen, Persönliches
python3 "${CLAUDE_PLUGIN_ROOT}/paket.py" --zips "<Ordner>"    # ZIP je Plugin aus dem letzten Commit
python3 "${CLAUDE_PLUGIN_ROOT}/paket.py" --instructions       # Text für Instructions for Claude nach einrichtung/
python3 "${CLAUDE_PLUGIN_ROOT}/paket.py" --werkzeuge "<Ordner>"  # Kopie von office nach <Ordner>/werkzeuge/office
```

`--werkzeuge` hält die Kopie von `office` für Cloud-Sessions mit Verbindung zum Mac aktuell (README von office, Abschnitt Ohne MCP-Werkzeuge). Es nimmt den Arbeitsstand, schreibt nur Unterschiede und lehnt synchronisierte Ordner ab. Ohne Ordner nimmt es die Ordner unter `werkzeuge` der Einrichtung, `--apply` zieht diese Kopien mit nach. Ist der Ordner für diese Instanz gesperrt, den Befehl ausgeschrieben nennen: Der Nutzer führt ihn im Terminal aus, für die zweite Instanz mit `--einrichtung <name>`.

`--pruefen` vergleicht `kit_basis.py` und `mcp_basis.py` samt Tests in `apple`, `chat` und `office` und in den Plugins der eigenen Marketplaces aus `eigene_plugins` der Einrichtung. Kann diese Instanz einen eigenen Marketplace nicht lesen, steht dort eine INFO: Den Vergleich macht dann die Instanz, die ihn lesen darf.

Dazu prüft `--pruefen`:
- **`SICHERHEIT.md`** im Hauptordner: FEHLER, wenn die Datei fehlt oder ein Werkzeug der Stufe nachfrage aus `apple`, `chat` oder `office` dort nicht in Backticks steht. Neues Werkzeug mit Dialog: eine Zeile mit Gefahr, Gegenmaßnahme und Stelle ergänzen, `Stand` auf heute.
- **Doku-Tests** `tests/test_doku.py` von `apple`, `chat` und `office` als eigener Lauf: Jedes Werkzeug aus `WERKZEUGE` in `server.py` steht in genau einer Tabelle `| Werkzeug | Zweck | Stufe |` eines Skills im Paket, mit der Stufe aus dem Server (nachfrage heißt dort `fragt`). Fehlt der Test oder schlägt er fehl, ein FEHLER mit dem Grund. Neues Werkzeug: Zeile in der Tabelle des passenden Skills.
- **Vorlagen** `config.example.json` der Plugins: FEHLER, wenn ein Wert (nicht die Felder mit `_` am Anfang) iCloud Drive (`Mobile Documents`) oder `CloudStorage` nennt. Standards sind lokal.
- **Versionen:** FEHLER, wenn `VERSION` im Server oder die Zeile `Stand` im `DATENBLATT.md` nicht zur `plugin.json` passt. Beim Release alle drei Stellen anheben.
- **Kopien von office** unter `werkzeuge` der Einrichtung: WARNUNG, wenn eine nicht zur Version von `office` passt.

## Einstellungen oder CLAUDE.md neu schreiben

Nach einer Änderung an `einrichtung.json`, an `profil.md` oder am Index im Kontextordner:
1. Trockenlauf ausführen und die Änderungen in wenigen Zeilen zusammenfassen.
2. `--apply` läuft im Terminal, der Auto-Modus lässt es aus der Session nicht zu: den Befehl ausgeschrieben nennen.
3. Sagen: Plugins und `CLAUDE.md` gelten ab der nächsten Session, die Rechte sofort.

Meldet der Trockenlauf eine eigene `CLAUDE.md` des Nutzers, nichts überschreiben: den Inhalt mit ihm in `profil.md` übernehmen, er benennt die alte Datei selbst um.

## Release

1. Tests je geänderten Plugin, dann `--pruefen`: FEHLER zuerst nennen, WARNUNG danach, je mit Datei. Funde zu persönlichen Daten zeigen nie den Fund selbst, nur Datei und Zeile: die Stelle lesen und neutral umschreiben.
   Ändert sich die Version von ha-mcp (`PAKET_STANDARD` in `service/ha_start.py` oder `paket` in der `config.json` von service), vorher der Rauchtest außerhalb der Sandbox: `/Library/Developer/CommandLineTools/usr/bin/python3 "${CLAUDE_PLUGIN_ROOT}/../service/ha_start.py" --rauchtest ha-mcp@<version>`. Nur bei "Rauchtest bestanden" weiter, sonst die Fehlerzeile nennen und die alte Version lassen.
2. Version jedes geänderten Plugins erhöhen (`.claude-plugin/plugin.json`, `VERSION` im Server, Zeile `Stand` im `DATENBLATT.md`), `CHANGELOG.md` ergänzen, committen.
3. Ausgerollt wird über GitHub: Tag `v<Paketversion>` auf den Commit, dann Push von `main` und Tag nach `origin`. Push nur nach Ja des Nutzers. Ein Marketplace mit Sync automatically holt die neue Version nach dem Push selbst.
4. **Nach jedem Push immer** unter Deine Schritte, ausgeschrieben mit absolutem Pfad: `--apply` je Instanz im Terminal, für jede weitere Einrichtung (`einrichtung.<name>.json` im Paketordner) mit `--einrichtung <name>`. Das zieht Einstellungen, `CLAUDE.md` und die Kopien unter `werkzeuge` nach, ohne Kopie arbeitet die Gerätebrücke mit dem alten Stand. Zur Kontrolle danach `--pruefen --einrichtung <name>`: Kopien und Versionen OK. Dazu Claude in jeder Instanz mit Cmd+Q neu starten.
5. ZIPs mit `--zips` nur auf Wunsch, für hochgeladene Plugins (in der Seitenleiste oben unter Plugins oder Anpassen gegen das neue ZIP tauschen, nicht über Einstellungen > Plugins). Ein ZIP gleicher Version bleibt liegen, meldet das Skript nicht committete Änderungen, erst committen.
