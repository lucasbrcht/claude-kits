# Wenn Übertragen abbricht

- **Original seit dem Holen geändert** (andere haben in SharePoint gearbeitet): nichts überschreiben. Dem Nutzer sagen, wann das Original zuletzt geändert wurde und welche Teile das Werkzeug als geändert nennt (etwa `ppt/slides/slide3.xml` ist Folie 3), und fragen. Wege: Er führt die Änderungen selbst zusammen, oder du holst mit `neu` frisch und ziehst die eigenen Änderungen nach. `neu` geht nur, wenn die Arbeitskopie nichts Offenes hat, sonst bricht es ab.
- **Nur Metadaten am Original neu** (Meldung: nur Metadaten geändert, Inhalt gleich): Meist hat SharePoint beim Speichern Eigenschaften neu geschrieben. Dem Nutzer das so sagen und dazu, dass Übertragen diese Eigenschaften durch die der Arbeitskopie ersetzt. Erst nach seinem Ja `arbeitskopie_uebertragen` erneut mit `metadaten` true. Nie `metadaten` ohne dieses Ja und nie, wenn das Werkzeug geänderte Inhalte nennt.
- **Ohne Liste der Teile** (vor 8.8 geholt, keine Office-Datei): wie oben, die Herkunft kennt die Teile nicht. Nach dem nächsten Holen gibt es den Vergleich.
- **In Office geöffnet:** Nutzer bitten, die Datei dort zu schließen, dann erneut.
- **Original fehlt am alten Ort:** verschoben oder umbenannt. Nutzer fragen, wo es jetzt liegt. Neu holen unter dem neuen Pfad geht nur in einem anderen Thema oder nach Aufräumen.
- Den alten Stand vor dem letzten Übertragen hebt der Server im Datenordner auf. In SharePoint hilft zusätzlich der Versionsverlauf.
