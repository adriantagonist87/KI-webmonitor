## Projekte über einen gemeinsamen Auftrag einrichten

Neue Projekte starten mit „KI nach Projektauftrag“. Im gemeinsamen Projektformular lassen sich Startseite, fachlicher Prüfbereich und gewünschter Bericht festlegen. Für einfache öffentliche Seiten genügt ein Freitextauftrag. Webseitenzugänge werden im separaten Zugangsformular hinterlegt.

- **Quellen und Berichte.** Ein Auftrag kann die Felder einer Versionsliste, eines Atom-Feeds oder einer Katalogtabelle beschreiben. Für Fachportale lassen sich Artikelpfade, Ausgabentabellen und Berichtsvorlagen angeben. Dieselben Regeln stehen allen Projekten zur Verfügung.
- **Datierte Sammlungen.** Der visuelle Browser kann einen im Auftrag beschriebenen Menüreiter per Maus auswählen, die Kategorie anhand ihrer Überschrift mit Bestandszahl bestätigen und bis zur Jahresgrenze lesen. So lässt sich eine Vorschau von der vollständigen Liste unterscheiden.
- **Lokale KI.** Unterstützte Modellserver können strukturierte Antworten mit JSON-Schema liefern. Die Suche nach kompatiblen Modellen lässt sich in den KI-Einstellungen von Hand starten.
- **Projektverwaltung.** Vor dem Speichern eines geänderten globalen Zeitplans zeigt die App die betroffenen Projekte an. Bei archivierten Dokumenten kann die Linkbezeichnung des Herausgebers als Titel dienen, wenn sich auf der ersten Seite kein Titel belegen lässt.

Die Anleitung beschreibt den Einstieg mit einem Freitextauftrag und die verfügbaren Quellenformate. [Projekte einrichten](https://github.com/adriantagonist87/KI-webmonitor/blob/v1.6.0/docs/PROJEKTE.md)

## Installation und Update

Für Docker Compose, Dockhand und Portainer stehen fünf Images für Linux AMD64 mit dem Versions-Tag `1.6.0` bereit. Vor dem Update die Datenvolumes sichern und laufende Prüfungen abschließen lassen. Bestehende Projekte behalten beim Update ihre gespeicherten Aufträge. Für die Umstellung eines Bestandsprojekts auf „KI nach Projektauftrag“ den ersten Vergleich und seinen Quellenumfang prüfen. [Docker Compose](https://github.com/adriantagonist87/KI-webmonitor/blob/v1.6.0/docs/COMPOSE.md) · [Dockhand](https://github.com/adriantagonist87/KI-webmonitor/blob/v1.6.0/docs/DOCKHAND.md) · [Portainer](https://github.com/adriantagonist87/KI-webmonitor/blob/v1.6.0/docs/PORTAINER.md)

Das Release enthält das Quellcode-ZIP mit den Installationsdateien und die zugehörige SHA-256-Prüfsumme. [Änderungen gegenüber v1.5.21](https://github.com/adriantagonist87/KI-webmonitor/compare/v1.5.21...v1.6.0)
