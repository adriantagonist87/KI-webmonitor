## Projektansicht und Wochenberichte

- **Letzte Prüfung.** Bei einem erfolgreichen Vergleich ohne relevante Änderung beginnt das Ergebnis mit **Keine Änderungen erkannt.** Frühere, noch offene Meldungen lassen sich nach Prüfung aufklappen. Datum und Folgeprüfungen zeigen, wann zuletzt etwas Neues gefunden wurde.
- **Wochenberichte per E-Mail.** Jedes Dokument, jede Norm und jeder Artikel hat eine eigene fettgedruckte Überschrift. Mehrere Meldungen zum selben Titel stehen gemeinsam darunter. Kennnummern, Erläuterungen und Seitenangaben stehen in eigenen Zeilen.

## Neue und erweiterte Quellen

- **Codeberg.** Eine Codeberg-Release-Seite lässt sich wie eine GitHub-Release-Seite überwachen. Die erste Prüfung erfasst den Ausgangsstand. Spätere Prüfungen melden neue stabile Versionen mit einem Link und werten deren Release Notes aus.
- **DKE.** Der VDE-Nummernfilter berücksichtigt die Reihen 00xx, 01xx, 02xx, 06xx und 08xx. Neue gültige Normen und Vornormen erscheinen in eigenen Abschnitten. Entwürfe entfallen. Der Filter gilt auch für Monatslisten und frühere Prüfungen.

## Dokumente und lokale KI

- **Dokumentvergleich.** Pro Projekt lässt sich der Vergleich der digitalen Texte zweier Dateifassungen aktivieren. Der Bericht verlinkt beide Originale und nennt Belegseiten für gefundene Änderungen.
- **Dateiverzeichnis.** Filter für Projekt, Tag, Dateityp, Name, Fassung, Größe und Datum lassen sich kombinieren. Die Auswahl kann als ZIP heruntergeladen werden. Das Archiv dokumentiert die Herkunft der Dateizeitstempel.
- **Modellauswahl.** In den KI-Einstellungen lässt sich nach kompatiblen Modellen suchen. Für Browseragent, Textanalyse und Bildanalyse zeigt die App passende Modelle zur Auswahl. Die Liste wird täglich aktualisiert.

## Installation

Für Docker Compose, Dockhand und Portainer stehen fünf Images für Linux AMD64 mit dem Versions-Tag `1.5.21` bereit. Vor dem Update die Datenvolumes sichern und laufende Prüfungen abschließen lassen. [Docker Compose](https://github.com/adriantagonist87/KI-webmonitor/blob/v1.5.21/docs/COMPOSE.md) · [Dockhand](https://github.com/adriantagonist87/KI-webmonitor/blob/v1.5.21/docs/DOCKHAND.md) · [Portainer](https://github.com/adriantagonist87/KI-webmonitor/blob/v1.5.21/docs/PORTAINER.md)

Das Quellcode-ZIP und die zugehörige SHA-256-Prüfsumme sind diesem Release beigefügt. [Änderungen gegenüber v1.5.20](https://github.com/adriantagonist87/KI-webmonitor/compare/v1.5.20...v1.5.21)
