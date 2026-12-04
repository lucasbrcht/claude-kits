# office einrichten und ändern

Die Einstellungen von `office` stehen in der `config.json` im Datenordner `~/Library/Application Support/Claude Kits/office/`. Fehlt sie, legt der Server beim ersten Start eine mit der Ablage in `~/Claude` an: Alle Werkzeuge laufen ohne Einrichtung.

`office_einstellungen` zeigt den Stand und die Abschnitte, die noch fehlen. `office_einstellungen_schreiben` ersetzt ganze Abschnitte (`ablage`, `suche`, `motor`), jeder Aufruf zeigt vorher einen Dialog am Mac. Einen Abschnitt immer vollständig schicken: erst den Stand aus `office_einstellungen` übernehmen, dann ändern.

## Ablage

| Wunsch | `ablage` |
|---|---|
| Standard | `{"ordner": "~/Claude", "aufbewahren_tage": 90}` |
| anderer Ordner | `ordner` auf den Ordner, absolut oder mit `~` |
| getrennte Bereiche | je Bereich ein Eintrag `"<name>": "<Ordner>"`, Name aus Kleinbuchstaben, Ziffern, `-` und `_`. `ordner` kann dazu bleiben oder wegfallen |
| ohne Hinweis auf alte Themen | `aufbewahren_tage` 0 |

Den Ort wählt der Nutzer, nach Name und Ordner fragen (Freitext). Bestehende Themen zieht das Werkzeug nicht mit um: Liegt im alten Ordner schon etwas, dem Nutzer sagen, dass er die Themen-Ordner selbst im Finder verschiebt. Arbeitskopien, die so umziehen, verlieren ihre Herkunft und sind danach nicht mehr übertragbar. Vorher übertragen, was zurück soll. Danach `arbeitskopie` mit `liste` aufrufen und Ordner und Bereiche nennen.

In Cowork sieht Claude die Ablage nur, wenn ihr Ordner oder einer darüber eingebunden ist. Nach einem neuen Ort den Nutzer bitten, ihn hinzuzufügen.

## Suche

`suche.ordner` ist die Liste, in der `folien_finden` ohne eigenen `ordner` nach Decks sucht, etwa ein Projektordner oder der Ordner von OneDrive oder SharePoint. Ohne Eintrag `~/Documents` und `~/Downloads`.

## Motor

Für `folien_*`, `excel_*` und `office_vorschau`. `gesperrt`: Ordner, die der Motor weder lesen noch schreiben darf, etwa ein Ordner mit persönlichem Kontext. `umgebung` und `pptx_validate` wie in der Vorlage. Meldet ein Werkzeug `Motor nicht eingerichtet`, braucht es einmal im Terminal (Mac mit Intel: `/usr/local` statt `/opt/homebrew`, ohne Homebrew zuerst dessen Befehl von brew.sh), rund 2 GB:

```
/opt/homebrew/bin/brew install python@3.12 poppler && /opt/homebrew/bin/brew install --cask libreoffice
/opt/homebrew/opt/python@3.12/bin/python3.12 -m venv "$HOME/Library/Application Support/Claude Kits/office/.venv"
"$HOME/Library/Application Support/Claude Kits/office/.venv/bin/pip" install python-pptx openpyxl lxml defusedxml
```

Danach Claude mit Cmd+Q beenden und neu öffnen.
