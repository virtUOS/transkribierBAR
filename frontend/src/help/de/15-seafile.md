# In {{seafile_name}} speichern

## Wofür das gedacht ist

transkribierBAR kann Ihre Transkriptionen in einer Ihrer Bibliotheken in {{seafile_name}} speichern. Sie verbinden die Bibliothek einmal. Danach wird jede Transkription, die fertig wird, automatisch dorthin kopiert, sofern Sie das nicht ausschalten, und **In {{seafile_name}} speichern** auf der Seite einer Transkription speichert ihren aktuellen Stand.

transkribierBAR löscht nichts in {{seafile_name}}. Wird eine Transkription hier gelöscht, mit **Transkription löschen** oder nach Ablauf ihrer Frist (siehe „Archiv“), bleibt ihre Kopie in {{seafile_name}} erhalten.

## Wohin die Dateien kommen

Jede Transkription erhält einen eigenen Ordner in dem Ordner, den Sie in den Einstellungen wählen, `/transkribierBAR`, wenn Sie nichts ändern. Der Ordner ist nach dem Datum benannt, an dem die Transkription erstellt wurde, und nach ihrem Titel, zum Beispiel `/transkribierBAR/2026-12-03 Teambesprechung`. Das Datum gilt in UTC, kurz nach Mitternacht kann es deshalb noch das Datum des Vortags sein. Ohne Titel wird der Dateiname ohne Endung verwendet. Zeichen wie `/` oder `:` werden zu `_`, und sehr lange Namen werden gekürzt. Fehlende Ordner werden angelegt. Wurde schon eine andere Ihrer Transkriptionen in einen Ordner mit diesem Namen gespeichert, erhält der neue Ordner eine Nummer, zum Beispiel `/transkribierBAR/2026-12-03 Teambesprechung (2)`. Ein Ordner mit diesem Namen, den keine Transkription hier verwendet, zum Beispiel einer aus der Zeit vor dem Trennen der Verbindung, wird so verwendet, wie er ist.

Der Ordner wird beim ersten Speichern festgelegt. Spätere Speichervorgänge derselben Transkription gehen in denselben Ordner, auch wenn Sie die Transkription umbenannt haben.

## Bibliothek verbinden

Erstellen Sie zuerst in {{seafile_name}} ein API-Token für die Bibliothek:

1. Zeigen Sie in {{seafile_name}} auf die Bibliothek, in die gespeichert werden soll, und öffnen Sie mit dem kleinen Pfeil daneben ihr Menü. Wählen Sie **Erweitert** und dann **API Token**.
2. Geben Sie unter **Name der App** einen Namen ein, zum Beispiel transkribierBAR. Wählen Sie unter **Berechtigung** die Option **Lesen und Schreiben** und klicken Sie auf **Absenden**.
3. Kopieren Sie das Token, das in der Spalte **API Token** erscheint.

Klicken Sie dann in der Kopfzeile von transkribierBAR auf **Einstellungen**. Fügen Sie im Bereich **In {{seafile_name}} speichern** das Token in das Feld **API-Token der Bibliothek** ein. Die anderen Felder sind voreingestellt:

- **Ordner** ist der Ordner in der Bibliothek, der die Ordner Ihrer Transkriptionen enthält. Voreinstellung: `/transkribierBAR`.
- **Formate** sind die Formate des Transkripts, aus TXT, SRT, VTT und JSON. Voreinstellung: TXT und SRT. Mindestens eines bleibt ausgewählt.
- **Aufnahme einbeziehen** speichert auch die Audio- oder Videodatei, aus der die Transkription entstanden ist. Voreinstellung: an.
- **Automatisch speichern, wenn eine Transkription fertig ist** schaltet die automatische Kopie ein. Voreinstellung: an.

Klicken Sie auf **Verbinden**. transkribierBAR prüft das Token bei {{seafile_name}} und legt den Ordner an, falls es ihn noch nicht gibt. Nach dem Verbinden zeigt der Bereich den Namen der Bibliothek und einen Link, der den Ordner in {{seafile_name}} öffnet. Das Token wird nicht wieder angezeigt; transkribierBAR speichert es verschlüsselt.

Ihr Konto verbindet eine Bibliothek. **Änderungen speichern** speichert Änderungen an Ordner, Formaten und Optionen. Ändern Sie den **Ordner**, erhält jede Transkription beim nächsten Speichern ihren Ordner am neuen Ort; zuvor gespeicherte Kopien bleiben, wo sie sind. Für eine andere Bibliothek klicken Sie auf **Trennen** und verbinden dann neu mit einem Token dieser Bibliothek.

## Die automatische Kopie

Ist **Automatisch speichern, wenn eine Transkription fertig ist** eingeschaltet, wird jede Ihrer Transkriptionen kopiert, die ab dann fertig wird. Bietet dieser Dienst KI-Funktionen, beginnt die Kopie, nachdem der Titel erzeugt wurde, denn der Titel benennt den Ordner. Die Kopie enthält:

- das Transkript in jedem gewählten Format, benannt nach der Datei, zum Beispiel `interview.txt` und `interview.srt`;
- die Aufnahme unter ihrem Dateinamen, wenn **Aufnahme einbeziehen** eingeschaltet ist.

Die Kopie läuft im Hintergrund. Ob sie gelingt oder fehlschlägt, die Transkription selbst bleibt, wie sie ist. Transkriptionen, die fertig wurden, bevor Sie die Bibliothek verbunden haben, werden nicht automatisch kopiert. Spätere Änderungen wie Bearbeitungen, Namen der Sprechenden, eine Verfeinerung, eine Übersetzung oder Analysen werden ebenfalls nicht automatisch kopiert. Für beides nutzen Sie die Schaltfläche, die im nächsten Abschnitt beschrieben ist.

## Den aktuellen Stand speichern

Auf der Seite einer fertigen Transkription steht **In {{seafile_name}} speichern** neben **Transkription löschen**. Die Schaltfläche speichert die Transkription, wie sie jetzt ist:

- das Transkript mit Ihren gespeicherten Bearbeitungen und den Namen der Sprechenden, in jedem gewählten Format, zum Beispiel `interview.txt`;
- die Verfeinerung, falls es eine gibt, zum Beispiel `interview.refined.txt`;
- die Übersetzung, falls es eine gibt, mit ihrem Sprachcode im Namen, zum Beispiel `interview.en.txt`;
- jede Analyse als Markdown-Datei, zum Beispiel `interview_analysis_summary.md`;
- die Aufnahme, wenn **Aufnahme einbeziehen** eingeschaltet ist und der Ordner noch keine Datei mit ihrem Namen enthält.

Dateien mit demselben Namen werden überschrieben. {{seafile_name}} behält ihre älteren Versionen im Dateiverlauf, soweit die Verlaufseinstellung der Bibliothek das zulässt. Dateien, die ein früherer Speichervorgang geschrieben hat und dieser nicht, bleiben im Ordner.

Solange der Editor ungespeicherte Änderungen hat, ist die Schaltfläche gesperrt; zeigen Sie darauf, erscheint **Speichern Sie zuerst Ihre Änderungen.** Speichern Sie sie zuerst mit **Änderungen speichern**. Während ein Speichervorgang läuft, ist die Schaltfläche ebenfalls gesperrt.

Ist keine Bibliothek verbunden oder funktioniert ihr Token nicht mehr, zeigt die Seite stattdessen die Schaltfläche **{{seafile_name}} verbinden**, die die Einstellungen öffnet.

## Status und Fehler

Neben der Schaltfläche zeigt eine Zeile den letzten Speichervorgang dieser Transkription, die automatische Kopie eingeschlossen: **Speichern in {{seafile_name}} …**, solange er läuft, danach **In {{seafile_name}} gespeichert** mit Datum und Uhrzeit und dem Link **Ordner öffnen**, oder eine rote Meldung, wenn das Speichern fehlgeschlagen ist. Die Fehlermeldungen erscheinen auch in den Einstellungen, wenn das Verbinden fehlschlägt.

| Meldung | Bedeutung und was zu tun ist |
| --- | --- |
| **Das API-Token der Bibliothek ist ungültig oder wurde widerrufen. Erstellen Sie in {{seafile_name}} ein neues.** | {{seafile_name}} hat das Token nicht angenommen. Erstellen Sie ein neues Token, wie unter „Bibliothek verbinden“ beschrieben, und fügen Sie es in den **Einstellungen** in das Feld **API-Token der Bibliothek** ein, das wieder angezeigt wird. Klicken Sie dann auf **Änderungen speichern** oder, wenn Sie gerade verbinden wollten, auf **Verbinden**. |
| **Das API-Token der Bibliothek erlaubt nur Lesen. Es benötigt Lese- und Schreibrechte.** | Erstellen Sie ein Token mit Lese- und Schreibrechten. Ist die Bibliothek schon verbunden, klicken Sie zuerst in den **Einstellungen** auf **Trennen**. Verbinden Sie dann mit dem neuen Token. |
| **Die Bibliothek oder der Ordner wurde nicht gefunden.** | Prüfen Sie in {{seafile_name}}, ob es die Bibliothek noch gibt. |
| **Die Bibliothek hat ihr Speicherkontingent überschritten.** | Die Bibliothek ist voll. Schaffen Sie darin Platz und speichern Sie dann erneut. |
| **Das ist zu viel, um es auf einmal zu speichern.** | **In {{seafile_name}} speichern** sendet höchstens 50 Dateien und 20 MB Text auf einmal, oder {{seafile_name}} hat eine Datei als zu groß abgelehnt. Wählen Sie weniger Formate, oder schalten Sie **Aufnahme einbeziehen** aus, wenn die Aufnahme zu groß ist. |
| **{{seafile_name}} war nicht erreichbar.** | Versuchen Sie es später erneut. |
| **Das Speichern wurde unterbrochen. Versuchen Sie es erneut.** | transkribierBAR wurde während des Speicherns neu gestartet oder konnte nicht festhalten, wie das Speichern ausgegangen ist. Klicken Sie erneut auf **In {{seafile_name}} speichern**. |
| **Der Ordnername ist nicht gültig.** | Ein **Ordner** darf keinen Backslash, keine Steuerzeichen und keine Emojis enthalten, und keiner seiner Teile darf `.` oder `..` sein. Korrigieren Sie ihn. |
| **Es ist keine Bibliothek verbunden.** | Verbinden Sie in den **Einstellungen** eine Bibliothek. |
| **Das Speichern in {{seafile_name}} ist fehlgeschlagen.** | Ein anderer Fehler. Versuchen Sie es später erneut. |

## Verbindung trennen

In den **Einstellungen** fragt **Trennen** nach: **Verbindung zu {{seafile_name}} trennen? Dort bereits gespeicherte Dateien bleiben erhalten.** Nach Ihrer Bestätigung löscht transkribierBAR das gespeicherte Token und vergisst, in welche Ordner es gespeichert hat. Es werden keine neuen Kopien angelegt.

Das Token gibt es in {{seafile_name}} weiterhin. Löschen Sie es auch dort, im Menü der Bibliothek unter **Erweitert** und **API-Token**.
