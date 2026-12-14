# Plugin apple

Apple Mail, Kalender, Notizen, Erinnerungen und Kontakte für Cowork und den Code-Tab, ein lokaler MCP-Server (bis 6.3 die Plugins `mail` und `apple`). Mails lesen, durchsuchen, Entwürfe anlegen und auf Ansage senden, Stilprofile aus eigenen gesendeten Mails, der Gesamtblick über alle Kalender und Termine, Notizen und Erinnerungen lesen und schreiben, Kontakte lesen, HTML-Dateien als PDF drucken. Ein verbundener Mail-Connector (Gmail, Microsoft 365) darf suchen und lesen, geschrieben wird in Apple Mail. Die Regeln stehen in den Skills `mail`, `kalender`, `notizen` und `erinnerungen`, für PDF zusätzlich im Skill `dateien` des Plugins `office`. Arbeitskopien von Dokumenten liegen seit 8.0 im Plugin `office`. Nichts verlässt das Gerät über das Plugin: keine Cloud-API, nur AppleScript (Mail, Notizen), EventKit (Kalender, Erinnerungen), icalBuddy, die Adressbuch-Datenbank (Kontakte) und WebKit (PDF).

Neutral und ohne Kontext oder Chat: Das Plugin taugt auch für Kollegen mit Mac, die nur die Apple-Apps wollen. Was das Plugin liest, schreibt und wohin nichts geht: `DATENBLATT.md`.

Was das Plugin bewusst nicht kann: Mails, Notizen, Erinnerungen oder Termine löschen, Mails verschieben oder als gelesen markieren, Regeln anlegen, Teilnehmer einladen, Serien anlegen, in Exchange-Kalender schreiben (Ausnahme: eigene Termine ohne Teilnehmer über `termin_mit_nachfrage`), Ordner und Listen anlegen, gesperrte Notizen lesen, Kontakte ändern.

## Installation

In Cowork: Seitenleiste oben > Plugins oder Anpassen (je nach App, nicht Einstellungen > Plugins) > Add marketplace mit `lucasbrcht/claude-kits` (Sync automatically), dann `apple` installieren. In Claude Code:

```
/plugin install apple --marketplace lucasbrcht/claude-kits
```

## Werkzeuge

Der lokale MCP-Server `server.py` (über `.mcp.json`, Unterbau `mcp_basis.py`) ruft die Skripte auf, ohne Shell.

| Stufe | Werkzeuge |
|---|---|
| lesen | `mail_suchen`, `mail_neues`, `mail_lesen`, `mail_entwuerfe`, `mail_stilprofil` (mit `stilprobe` eine neue Stichprobe), `termine_lesen`, `erinnerungen_lesen`, `notizen_suchen`, `notiz_lesen`, `kontakte`, `einstellungen` |
| schreiben | `mail_entwurf`, `mail_entwurf_anhang`, `termin_anlegen`, `termin_verschieben` (nur in `allowed_calendars`), `erinnerung_anlegen`, `erinnerung_abhaken`, `erinnerung_aendern`, `notiz_anlegen`, `notiz_ersetzen` und `notiz_ergaenzen` (nur außerhalb geteilter Ordner, mit dem Stand aus `notiz_lesen`), `pdf_aus_html` (nur in `pdf.ordner`) |
| nachfrage | `mail_senden`, `termin_mit_nachfrage` (Arbeitskalender, Termine mit Teilnehmern), `notiz_geteilt` (geteilte Ordner), `einstellungen_schreiben` (config.json und Stilprofile), erst nach Dialog von macOS. Dazu `pdf_aus_html` mit `ersetzen`: Ein fremdes PDF gleichen Namens überschreibt es erst nach demselben Dialog. |

`pdf_aus_html` druckt eine HTML-Datei mit WebKit als PDF neben die Quelle: A4 hoch oder mit `quer` quer, ohne Ränder, mit Hintergründen und den Schriften des Mac, optional mit `name` als Dateiname. Rückgabe Pfad und Seitenzahl, die Seitenzahl ist die schnelle Prüfung auf Überlauf. `pdf.py` übersetzt `html2pdf.swift` beim ersten Aufruf einmal nach `bin/` im Datenordner (etwa 40 Sekunden), danach dauert ein Druck wenige Sekunden. WebKit rundet die Seitenhöhe auf ganze CSS-Pixel ab, deshalb druckt das Programm auf 1,5 pt höheres Papier und schneidet jede Seite oben bündig auf A4 zu: Vorlagen mit Seiten von genau 297 mm bekommen so keine leeren Zwischenseiten. Jedes PDF trägt im Feld Creator die Kennung `Claude Kits html2pdf`: Ein PDF mit dieser Kennung ersetzt der nächste Druck ohne Rückfrage, ein fremdes nur mit `ersetzen` und Dialog (der Server fragt erst, wenn `pdf.py` mit Exit-Code 3 ein fremdes PDF meldet).

`einstellungen` und `einstellungen_schreiben` lesen und schreiben den Datenordner von `apple`, `chat` und `service`: für den Skill `einrichten`, weil Claude in Cowork den Ordner nur über den Server erreicht. Geschrieben werden ganze Abschnitte, für `apple` nur die aus `config.example.json` mit gleichem Typ, dazu `mcp_nur_lesen`, oder ein Stilprofil. `office` hat dafür eigene Werkzeuge.

## Was wohin

| Aufgabe | Skript |
|---|---|
| Mails sichten, lesen, suchen, Entwürfe, senden | `mail.py`, je Konto ein Profil (`privat`, `arbeit`) |
| Mail aus dem Connector beantworten | `mail.py finden`, dann `draft --reply-to`, Ablauf in `referenzen/connector.md` |
| Stilprofil aus gesendeten Mails | `style_sample.py` |
| Gesamtblick über alle Kalender | `calendar_today.sh` |
| Termine anlegen und verschieben | `add_event.py`, `move_event.py` |
| Erinnerungen | `reminders.py` |
| Notizen | `notiz.py` |
| Kontakte | `kontakte.py` (nur lesen) |
| PDF aus HTML | `pdf.py` mit `html2pdf.swift` (WebKit) |
| Erinnerungen ohne lokalen Server (Kurzbefehl Claude-Ausgang) | `ausgang.py`, gebaut mit `kurzbefehl.py` |

## Ohne lokalen Server

Sperrt eine Organisation lokale MCP-Server, laden die Skills weiter, die Werkzeuge fehlen. Dann gilt je Skill ein eigener Weg, beschrieben in den Referenzen:

| Bereich | Weg | Wer gibt frei |
|---|---|---|
| Mail | Microsoft-365-Connector legt Entwürfe und Antworten im Arbeitskonto an, nie senden oder weiterleiten. Stilprofil aus `stil/mail-<profil>.md` im Kontextordner (`referenzen/m365-mail.md`) | Nutzer sendet in Outlook oder Apple Mail |
| Kalender | Blocker ohne Teilnehmer mit `outlook_create_event`, Termine mit Teilnehmern als Link auf einen Entwurf in Outlook im Web (`referenzen/m365-kalender.md`) | Nachfrage der App, Senden im Fenster |
| Erinnerungen | JSON-Dateien in `_ausgang/` der Ablage, der Kurzbefehl Claude-Ausgang führt sie aus und schreibt den Stand (`referenzen/ausgang.md`) | OK im Kurzbefehl |

Der Kurzbefehl entsteht im Code-Tab mit `kurzbefehl.py`: Es kopiert `ausgang.py`, `reminders.py`, `eventkit_basis.py` und `kit_basis.py` nach `bin/ausgang/` im Datenordner (der Ort des Plugins wechselt mit jeder Version), schreibt den Kurzbefehl als Plist (Shell-Skript Vorschau, Hinweis mit Abbrechen, Shell-Skript Ausführen mit der Kennung der Vorschau, Ergebnis) und signiert ihn mit `shortcuts sign`. Ändert sich der Ausgang zwischen Vorschau und OK, führt `ausgang.py` nichts aus. Notizen von Erinnerungen gehen nie in den Stand.

## Voraussetzungen

- macOS mit Apple Mail (Kontonamen wie in der Seitenleiste), Kalender, Notizen, Erinnerungen, Kontakte und `brew install ical-buddy`. Für `pdf_aus_html` macOS ab 13.3 und `swiftc` aus den Command Line Tools.
- python3 (System-Python ab 3.9), der Server startet mit `/Library/Developer/CommandLineTools/usr/bin/python3`. Für Kalender und Erinnerungen eine `.venv` mit EventKit im Datenordner: `/opt/homebrew/opt/python@3.12/bin/python3.12 -m venv "$HOME/Library/Application Support/Claude Kits/apple/.venv"` und danach `"$HOME/Library/Application Support/Claude Kits/apple/.venv/bin/pip" install pyobjc-framework-EventKit`. Die Skripte starten mit `python3` und wechseln selbst in die `.venv`. Entfernt Homebrew diese Python-Version, die `.venv` neu anlegen.
- Systemeinstellungen > Datenschutz & Sicherheit: Automation (Mail, System Events, Notizen), Bedienungshilfen für Entwürfe und Antworten in Mail, Kalender und Erinnerungen auf Vollzugriff, Festplattenvollzugriff für `python3.9` der Command Line Tools (Kontakte). Beim ersten Lauf kommen die Abfragen von selbst.

## Datenordner

`config.json`, `style/`, `.venv`, `bin/` (PDF-Programm, Kopie für den Kurzbefehl Claude-Ausgang) und die Entwurfsdateien liegen unter `~/Library/Application Support/Claude Kits/apple/`, nicht im Git und nicht im Plugin. Der Server liest nur dort und gibt den Ordner den Skripten als `KITS_DATENORDNER` mit. Von Hand ohne die Variable gilt der Plugin-Ordner (für Tests).

## config.json

Eine Datei mit einem Abschnitt je Bereich, Vorlage `config.example.json`. Falsche Typen brechen mit dem Schlüssel ab, ein fehlender Abschnitt `mail` oder `kalender` ebenso, nichts fällt still weg. Optional ganz oben `mcp_nur_lesen` (true oder Liste von Instanzen wie `["arbeit"]`): Dann bietet der Server dort nur die Werkzeuge zum Lesen an.

| Feld | Bedeutung |
|---|---|
| `mail.accounts` | Konten, die suchen, lesen und sichten ohne Profil abdecken. Leer oder fehlend bricht ab, statt alle Konten zu durchsuchen. |
| `mail.default_profile` | Profil für Entwürfe ohne Angabe, meist `privat`. |
| `mail.profiles.<name>` | `account`, `from_name`, `from_address` je Profil, `signature` als Trennmarke für `style_sample.py`, `signatur_html` und `signatur_footer_html` (kurze und lange Signatur, einzige Stelle mit Telefonnummer), `signatur_name` (Signatur in Apple Mail, die Entwürfe und Antworten des Profils bekommen, Name wie unter Mail > Einstellungen > Signaturen, leer heißt ohne, fehlt der Eintrag, wählt Mail). |
| `mail.anhang_ordner` | Ordner, aus denen Anhänge kommen dürfen, mit allen Unterordnern. Ohne Eintrag `~/Claude`. Alles andere lehnt das Skript ab. |
| `mail.noise` | Teilstrings von Absendern, die `mail_neues` ausblendet. |
| `mail.search`, `mail.triage` | Zeitraum und Trefferzahl ohne Angabe, höchstens so viele nur markierte Mails je Konto. |
| `kalender.default_calendar` | Kalender ohne Angabe, muss in `allowed_calendars` stehen. |
| `kalender.allowed_calendars` | Nur in diese Kalender schreiben die Skripte, nie in einen Exchange-Kalender. |
| `kalender.private_calendars` | Werden nie gelesen und nie beschrieben. |
| `kalender.hidden_calendars`, `dedupe_calendars`, `nur_belegt` | Nur mit `alle` sichtbar, nur einmal gezeigt, nur Zeiten ohne Titel. |
| `kalender.arbeitskalender` | Name des Arbeitskalenders (Exchange). Fehlt er, warnt der Gesamtblick. Einziges Ziel von `termin_mit_nachfrage` mit `arbeitskalender`. |
| `notizen.ausgeschlossene_ordner` | Ordner, die `notiz.py` nie liest, durchsucht oder beschreibt, mit allen Unterordnern. Der Papierkorb ist immer ausgenommen. |
| `reminders.excluded_lists` | Erinnerungslisten, die nie gelesen oder beschrieben werden. |
| `reminders.geteilte_listen` | Listen, die andere sehen. `lists` markiert sie mit `(geteilt)`, `add`, `done` und `aendern` schreiben dort direkt wie überall. |
| `kontakte.eigene_mails` | Eigene Mailadressen, an ihnen erkennt `kontakte.py me` die eigene Karte. |
| `pdf.ordner` | Ordner, unter denen `pdf_aus_html` HTML-Dateien drucken darf, mit allen Unterordnern. Ohne Eintrag `~/Claude`. |

Der Abschnitt `ablage` steht seit 8.0 in der `config.json` von `office`. Beim ersten Start übernimmt `office` ihn von hier, der alte Abschnitt bleibt liegen und wird nicht mehr gelesen.

## Aufruf von Hand

Für Tests und Fehlersuche, im Terminal im Plugin-Ordner. Die Skripte brauchen Zugriff außerhalb der Sandbox: im Code-Tab immer mit absolutem Pfad als eigener Befehl, ohne `cd`, Pipe oder Umleitung, mit `KITS_DATENORDNER="$HOME/Library/Application Support/Claude Kits/apple"` davor, sonst gilt der Plugin-Ordner.

```bash
python3 mail.py triage                                               # alle Konten aus accounts, je Konto ein Block
python3 mail.py search --profile privat --from "mueller" --days 30
python3 mail.py finden --message-id "<abc123@mail.example.org>"      # Mail aus dem Connector in Apple Mail
python3 mail.py read 12345 12346                                     # bis 10 Mails
python3 mail.py draft --to a@b.de --subject 'Kurze Frage' --text-file entwurf.txt
python3 mail.py draft --reply-to 12345 --text-file antwort.txt        # echte Antwort mit Verlauf
python3 mail.py draft --reply-to 12345 --betreff-erwartet "Angebot" --text-file antwort.txt  # nur, wenn der Betreff passt
python3 mail.py --attach ~/Claude/Thema/datei.pdf draft --to a@b.de --subject 'Unterlagen' --text-file entwurf.txt
python3 mail.py drafts                                               # offene Entwürfe mit id, An, Cc, Bcc, Absender
python3 mail.py send 7 --yes                                         # sendet
python3 mail.py signatur --kopieren                                  # Signatur für Apple Mail in die Zwischenablage
python3 style_sample.py --n 40 --profile privat                      # style/privat/samples.md und stats.md

bash calendar_today.sh 7 --all      # heute plus 7 Tage, auch ausgeblendete Kalender
python3 add_event.py --ausfuehren --ort 'Praxis' -- 'Zahnarzt' '2026-10-05 09:30' '2026-10-05 10:15'
python3 move_event.py --ausfuehren -- 'Zahnarzt' '2026-10-05 09:30' '2026-10-06 11:00'

python3 notiz.py search 'Paris'
python3 notiz.py read 'Paris Wochenende' --html                     # HTML als Grundlage für replace
python3 notiz.py add --title 'Packliste' --file notiz.md            # Text aus notiz.md im Datenordner
python3 notiz.py append 'Packliste' --file notiz.md --stand '2026-11-18 10:00:00' --wo oben   # Stand aus read
python3 reminders.py list --days 7
python3 reminders.py add 'Aufgaben' 'Reifen bestellen' 2026-09-30 18:00
python3 reminders.py done 'Reifen bestellen'
python3 reminders.py aendern 'Reifen bestellen' --frist '2026-10-02 18:00' --prioritaet hoch
python3 reminders.py list --text 'Reifen'
python3 kontakte.py search 'Mustermann'
python3 ausgang.py vorschau --ordner ~/Claude/_ausgang             # Aufträge zeigen, ändert nichts
python3 ausgang.py stand --ordner ~/Claude/_ausgang --listen Aufgaben   # nur erinnerungen.json schreiben
python3 kurzbefehl.py --ordner ~/Claude/_ausgang --ziel ~/Claude/Kurzbefehle   # Kurzbefehl bauen und signieren
```

Jeder Befehl kennt `--help`. Exit-Codes: 0 ok (auch Vorschau), 1 Fehler und nichts geändert, 2 Aufruf falsch oder mehrdeutig, bei `mail.py` dazu 3 Entwurf oder Antwort offen, aber Text nicht eingefügt, 5 neuer Entwurf mit anderem Absender als in `config.json`, 6 Signatur nicht wie `signatur_name`. Jeder Abbruch landet ohne Inhalt im Fehlerprotokoll des Pakets (`kit_basis.starten`).

## Schutz

- Schutz liegt im Werkzeug: Die Werkzeuge der Stufe nachfrage zeigen vorher einen Dialog von macOS mit den Angaben in Stichworten, Abbrechen ist Vorauswahl. Löschen gibt es nicht.
- Schreibende Schalter (`--ausfuehren`, `--attach`, `--exchange`) stehen direkt hinter dem Skript, an anderer Stelle bricht das Skript ab.
- Texte für Entwürfe und Notizen kommen nur aus festen Dateien im Datenordner (`entwurf.txt`, `antwort.txt`, `notiz.md`, `notiz.html`), nie über einen Verweis, Anhänge nur aus `anhang_ordner`.
- `send` gilt nur für Entwürfe, die das Plugin selbst angelegt hat, mit gleichem Betreff und aus demselben Mail-Lauf. Den Stand hält `mail.py` unter `~/Library/Application Support/Claude Kits/`.
- Texte von Mail kommen ohne die Trennzeichen 30 und 31 aus dem AppleScript, die Skripte nehmen nur Datensätze mit genau der erwarteten Feldzahl.
- Für den Code-Tab schreibt `paket.py` (Plugin `pflege`) nur die Sperren aus `kit.json` in die `settings.json`: Die Datenordner von Mail, Kalender, Notizen und Erinnerungen liest nur der Server. Die Sandbox darf im Plugin nicht schreiben, auch nicht in der `.venv`. Dateien nur mit Edit oder Write ändern.

## Verhalten, das man kennen sollte

- Neue Mails und Antworten öffnen sich sichtbar in Mail, Antworten als echte Antworten mit Verlauf. Der Text kommt in beiden Fällen über die Zwischenablage (gesichert und wiederhergestellt), danach prüft das Skript, ob er ankam. Bei neuen Mails kommen erst Empfänger und Signatur, dann der Text, dann die Anhänge als Dateien, ebenfalls über die Zwischenablage. Das Skript liest danach Textanfang und Namen der Anhänge aus dem Fenster, ohne diesen Beleg endet es mit Code 3. Als Eigenschaft `content` übergeben, landete der Text in `<blockquote type="cite">`, ebenso ein per AppleScript angelegter Anhang, der den Text dazu mit fester Schrift neu schriebe. Beides zeigt das Fenster nicht, nur das HTML des gesicherten Entwurfs. `send` prüft bis zu 30 Sekunden im Postfach Gesendet: Ist offen, ob die Mail raus ist, nicht erneut senden.
- `search` sucht über Betreff und Absender, nicht im Mailtext. Dafür den Connector nehmen und mit `finden` zurück nach Apple Mail.
- Ganztägig zählt `add_event.py` das Ende inklusiv (letzter Tag). Mehrere Termine zum selben Titel gehen in einen Aufruf, passt einer nicht, ändert sich keiner. Uhrzeiten, die es wegen der Zeitumstellung zweimal oder gar nicht gibt, brechen schon in der Vorschau ab.
- `notiz.py`: HTML geht unverändert durch, Verweise, die Notes nachladen könnte, lehnt es ab. In einem geteilten Ordner nur Vorschau ohne `--ausfuehren`. `read`, `replace` und `append` nehmen eine Notiz nur bei eindeutigem Titel, `replace` setzt den ganzen Inhalt neu, Grundlage ist `read --html`, `append` setzt unten oder unter dem Titel an. Beide brauchen `--stand` aus `read`, lehnen Notizen mit Anhängen ab und lesen danach den Text zurück (Nachkontrolle), `replace` lehnt eine Fassung ohne die alten Links ab, außer mit `--links-entfernen`. Eine gekürzt gelesene Notiz nie ersetzen. `list`, `search` und die Titelsuche holen je Ordner alle Namen, Daten und Texte in einem Zug, überspringen nicht Lesbares mit Hinweis und hören nach 60 Sekunden auf.
- `reminders.py add` nimmt mehrere Fristen zum selben Titel, prüft alle vorher und legt keine Dublette an. `done` vergleicht den Titel so, wie `list` ihn zeigt. `list --verlauf` zeigt eine Liste ganz für einen Tagesstart. `list --text` sucht in Titel und Notiz aller Listen, offen und erledigt, `list --erledigt` zeigt Geschafftes. `aendern` verschiebt oder entfernt die Frist (der Wecker zur alten Uhrzeit rückt mit), ändert Titel, Notiz, Liste und Priorität, öffnet Erledigtes wieder und lädt danach neu zur Nachkontrolle. Priorität erscheint wie in der App als `!!!`, `!!`, `!`, Heutiges mit Priorität steht vorn.
- `add_event.py` und `move_event.py` laden die Termine nach dem Speichern frisch und melden Abweichungen bei Zeit oder Kalender als Nachkontrolle.
- `kontakte.py` liest `AddressBook-v22.abcddb` aller Quellen als Kopie, nur lesend, Ausgabe nur auf stdout.
- Ausgeschlossene Ordner, Listen und Kalender melden sich überall wie unbekannte.

## Tests

```bash
python3 -B -m unittest discover tests
```

Ersatz für Apple Mail, osascript, EventKit, Foundation, icalBuddy und eine erfundene Adressbuch-Datenbank, läuft in der Sandbox. `tests/test_server.py` prüft den Zuschnitt aller Werkzeuge, `tests/test_server_mail.py` Mail und Kalender. `kit_basis.py`, `mcp_basis.py` und ihre Tests liegen gleich im Plugin `chat`. Abläufe in Mail mit Testentwürfen an die eigene Adresse prüfen, nie an andere senden.
