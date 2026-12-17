# Archiv

## Meine Transkriptionen

Nach der Anmeldung sehen Sie die Übersicht. Unter **Meine Transkriptionen** stehen alle Ihre Transkriptionen, die neueste zuerst.

![Die Übersicht mit zwei Transkriptionen; nummerierte Markierungen heben die Teile einer Zeile hervor](shots/archive.png)

1. Der Titel und darunter der Dateiname, oder nur der Dateiname, wenn es keinen Titel gibt. Die Schaltfläche „Umbenennen“ daneben – ein nicht beschriftetes Stiftsymbol, dessen Tooltip „Umbenennen“ lautet – öffnet einen Dialog zum gleichzeitigen Ändern beider Namen (siehe „Umbenennen“).
2. Das Modell, der Status, das Erstellungsdatum, das Datum des Aufbewahrungszeitraums und, wenn die Transkription archiviert ist, ein Schild-Symbol. Der Status ist grün „Abgeschlossen“, gelb „Wartend“ oder „In Bearbeitung“ (wartet oder läuft) oder rot „Fehlgeschlagen“.

Ein Klick auf eine Zeile öffnet die Transkription. Den Titel erzeugt transkribierBAR nach der Transkription automatisch mit dem Sprachmodell. Gelingt das nicht, zeigt die Zeile nur den Dateinamen.

Haben Sie noch keine Transkription, sehen Sie stattdessen **Neu hier?** mit dem Link **Einführung öffnen**.

## Umbenennen

Klicken Sie auf die Schaltfläche „Umbenennen" bei einer Zeile. Ein Dialog zeigt Titel und Dateiname gleichzeitig an; ändern Sie entweder den einen oder den anderen (oder beide) und speichern Sie, oder brechen Sie ab. Die Dateiendung bleibt unverändert.

## Frist und Archivieren

Die Frist gilt für die hochgeladene Datei: Sie wird nach Ablauf automatisch gelöscht, zusammen mit allen Transkriptionen und Ergebnissen, die zu ihr gehören (Analysen, Verfeinerung, Übersetzung, Namen der Sprechenden). Die Frist beträgt {{retention_days}} Tage ab dem Hochladen. In der Detailansicht steht das Datum hinter **Läuft ab:**; sind weniger als 24 Stunden übrig, wird es rot.

**Archivieren** in der Detailansicht setzt die Frist auf {{archive_retention_days}} Tage ab diesem Moment. Statt der Schaltfläche steht dann **Archiviert**, und die Übersicht zeigt das Schild-Symbol.

> **Rechtzeitig herunterladen.** Nach Ablauf der Frist können Sie die Transkription nicht wiederherstellen. Laden Sie Ergebnisse, die Sie behalten möchten, vorher herunter.

## Löschen

**Transkription löschen** fragt nach und löscht dann die Transkription mit ihren Ergebnissen sofort, und zwar in der Übersicht wie in der Detailansicht. In der Übersicht wird die Zeile gelöscht, in der Detailansicht sind Sie danach wieder in der Übersicht. Die hochgeladene Datei wird mitgelöscht, sofern keine andere Transkription sie verwendet. Das Löschen kann nicht rückgängig gemacht werden.
