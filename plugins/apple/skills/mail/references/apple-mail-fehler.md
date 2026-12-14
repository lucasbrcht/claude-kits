# Apple Mail: Codes und Sonderfälle

Lesen, wenn `mail_entwurf` oder `mail_senden` einen Code (3, 5, 6) meldet oder eine Sendebestätigung aussteht.

## Entwurf ändern

- Ein angelegter Entwurf ist nicht änderbar. Für eine neue Fassung einen neuen Entwurf anlegen und dem Nutzer sagen, dass er den alten in Mail schließt und verwirft. Verwerfen kann das Plugin nicht.
- `mail_senden` gilt nur für Entwürfe, die das Plugin in diesem Mail-Lauf angelegt hat. Nach einem Neustart von Mail sendet der Nutzer selbst.

## Codes

- **Code 3** (neue Mail und Antwort): Das Werkzeug fügt den Text per Bedienungshilfen ins offene Fenster ein und prüft danach, ob er ankam. Code 3 heißt: Fenster offen, Text oder Anhang nicht nachweisbar angekommen, oder der Text steht nicht über der Signatur. Nicht blind wiederholen: den Nutzer im Fenster nachsehen lassen und den Text zum Kopieren geben. `mail_senden` verweigert so einen Entwurf, der Nutzer sendet ihn in Mail selbst oder verwirft ihn. Heißt es bei einer Antwort "ließ sich nicht nachzählen", ist der Text eingefügt, aber ungeprüft, das dazusagen. Die Bedienungshilfen-Freigabe braucht die App, aus der Claude läuft.
- **Inhalt nicht lesbar:** Zeigt `mail_entwuerfe` 0 Zeichen und diesen Zusatz, ist das kein Fehler. Mail gibt den Inhalt eingefügter Texte nicht heraus, beim Anlegen hat das Werkzeug ihn im Fenster geprüft. Was der Nutzer danach im Fenster ändert, sieht das Plugin nicht.
- **Code 5**: Mail hat den Absender aus der `config.json` nicht übernommen, der Entwurf ist offen. Dem Nutzer das sagen, er wählt im Fenster bei Von das Konto, bis dahin verweigert `mail_senden`.
- **Code 6**: Im Entwurf steht nicht die Signatur aus `signatur_name` des Profils, etwa die Arbeitssignatur in einer privaten Mail. Der Entwurf ist offen, Text und Absender stimmen. Dem Nutzer sagen, welche Signatur er im Fenster unten bei Signatur wählt (die Meldung nennt sie), nicht neu anlegen. Meldet das Werkzeug, die Signatur gebe es nicht, nennt es die vorhandenen: `signatur_name` in der `config.json` mit `einstellungen_schreiben` auf einen davon setzen, nach Ja des Nutzers.

## Senden

`mail_senden` prüft nach dem Senden bis 30 s im Postfach Gesendet, das Ergebnis weitergeben. Steht die Bestätigung aus oder hat Mail auf das Senden nicht geantwortet, nie erneut senden, sondern mit `mail_suchen` im Postfach `sent` und dem Betreff prüfen.
