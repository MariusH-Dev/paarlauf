# Paarlauf

Lohnt sich ein zusätzliches Review durch einen zweiten Coding-Agenten?
Paarlauf vergleicht zwei Vorgehensweisen an derselben Aufgabe. Für jede Runde
zeigt es, welche Lösung die Tests bestanden hat und wie viel Arbeit dafür
nötig war. Auch abgebrochene Versuche und Wiederholungen zählen.

## Den Grenzfall selbst prüfen

Aus dem Projektordner unter macOS oder Linux mit Python ab 3.11 starten.
Die Simulation läuft offline und braucht weder Modellzugang noch Docker.

```sh
python3 -m paarlauf simulate --case minimum --pairs 3 --wall-s 60 --summary
```

Wer genau 18 ist, soll die Altersprüfung bestehen. Beide Varianten beginnen
mit `age > 18`. A gibt diese Lösung direkt ab. B ergänzt einen Test für den
18. Geburtstag, reproduziert den Fehler und korrigiert die Bedingung auf
`age >= 18`. Pro Durchlauf braucht A 30 und B 60 virtuelle Sekunden.

Mit `--wall-s 45` reicht die Zeit für die Diagnose, die Reparatur steht noch
aus. In der Spalte für Fehler zeigt Paarlauf ein Fragezeichen. Ein Timeout
liefert keinen Messwert für verbleibende Fehler. Alle Zeiten und Kosten
dieses Beispiels sind simuliert.

## Vom Ergebnis zum Code

```sh
python3 -m paarlauf ui --port 0 --workspace runs/demo
```

Unter **Beispiel ansehen** liegt ein zweites, unabhängiges Rechenbeispiel
zum Warenkorbrabatt. Zehn Versuche kosten ohne Review zusammen 42 USD.
Sieben bestehen die Tests, also kostet ein Erfolg 6 USD. Mit Review kosten
zehn Versuche 51 USD. Neun bestehen, der Preis pro Erfolg fällt auf 5,67 USD.
Unter **Nur Unterschiede** führt die zweite Runde direkt zum Grenzfall bei 100 Euro.

Beide Beispiele erklären die Auswertung. Für eine belastbare Entscheidung
braucht es eigene Aufgaben, identische Prüfbedingungen und bisher unbekannte
Testfälle. [Versuchsaufbau](DESIGN.md) und [Handbuch](GUIDE.md) erklären die
nächsten Schritte auf Englisch.

## Eine Minute Bild und Ton auf der Mac-GPU

Für **Lichtspur** brauchst du einen Mac mit Apple Silicon, Python für arm64
und die Xcode Command Line Tools. Der erste Befehl prüft die GPU offline
mit einem Testsignal. Der zweite öffnet die Oberfläche für echte Modellaufrufe.

```sh
python3 -m paarlauf metal-check
python3 -m paarlauf ui --library --port 0 --workspace runs/lichtspur
```

Wähle unter **Neuer Vergleich → Lichtspur · Metal** ein Modell für einen
Solo-Lauf oder zwei Varianten für einen Vergleich. Je nach Aufgabe stehen
4, 16 oder 64 KiB für die Formeln zur Verfügung. Prüfe Modell und Kosten in
der Vorschau. Ein leeres Sekundenfeld hebt das Zeitlimit für das Modell auf.

Die GPU rendert jede gültige Lösung dreimal. Paarlauf [misst die Zeiten](SUITES.md#lichtspur-on-apple-silicon)
und prüft für jede Sekunde der letzten Aufnahme, ob sich Bild und Ton ändern.
Wie gut beides zusammenpasst, beurteilst du beim Abspielen.

[Zur Projektübersicht](../README.md) · [Umgang mit Daten](../SECURITY.md) · [MIT-Lizenz](../LICENSE)
