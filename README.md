# Redispatch-Deutschland

**Tagesberichte:** [Report-Ordner öffnen](reports/) – dort liegen alle Berichte als `redispatch_<Datum>.md`.

Mit [uv](https://docs.astral.sh/uv/) verwaltetes Python-Werkzeug, um die von [Netztransparenz](https://www.netztransparenz.de/de-de/Systemdienstleistungen/Betriebsfuehrung/Redispatch) veröffentlichten Redispatchmaßnahmen für den aktuellen Tag abzurufen, auszuwerten und als lesbaren Markdown-Bericht abzulegen.

## Was macht der VS-Code-Task?

Der Task **„Redispatch: Heute holen“** erledigt alles in einem Schritt:

1. Er lädt die Redispatch-CSV von Netztransparenz für das heutige Datum (Europe/Berlin).
2. Er speichert Rohdaten und maschinenlesbare Kennzahlen unter `data/raw/`.
3. Er erzeugt einen lesbaren Tagesbericht unter `reports/redispatch_<JJJJ-MM-TT>.md` –
   inklusive Vergleichsgrafik als SVG.
4. Er öffnet den Bericht in VS Code (wenn die VS-Code-CLI verfügbar ist).

Für die Kostenschätzung ruft der Task zusätzlich die stündlichen Day-Ahead-Preise von
SMARD (Marktgebiet DE-LU) ab.

## Nutzung in VS Code

Voraussetzung ist [uv](https://docs.astral.sh/uv/) (getestet mit 0.9.17). uv sorgt für die passende Python-Umgebung (Python ≥ 3.10) und installiert die Abhängigkeiten aus [`pyproject.toml`](pyproject.toml) in der Version aus [`uv.lock`](uv.lock):

```powershell
uv sync
```

1. Den Ordner dieses Projekts in VS Code öffnen.
2. **`Strg+Umschalt+B`** drücken – der Task ist als Standard-Build-Task eingerichtet.
3. Alternativ: **`Strg+Umschalt+P`** → **Tasks: Run Task** → **Redispatch: Heute holen**.

Der Task startet `uv run src/redispatch_heute.py --oeffnen`. `uv run` synchronisiert die Umgebung bei Bedarf automatisch.

Der Bericht erscheint im Terminal und wird als Markdown-Datei gespeichert. Für die gerenderte Vorschau in VS Code bei geöffnetem Bericht **`Strg+Umschalt+V`** drücken.

Ein Beispiel für den automatisch erzeugten Bericht ist [`reports/redispatch_2026-12-24.md`](reports/redispatch_2026-12-24.md).

## Nutzung auf der Kommandozeile

```powershell
# Heute (Europe/Berlin) abrufen, auswerten und Bericht erzeugen
uv run src/redispatch_heute.py

# Bericht nach dem Erzeugen in VS Code öffnen
uv run src/redispatch_heute.py --oeffnen

# Bestimmten Tag auswerten
uv run src/redispatch_heute.py --datum 2026-12-23

# Maschinenlesbare Ausgabe (JSON auf stdout)
uv run src/redispatch_heute.py --datum 2026-12-23 --json

# Bereits heruntergeladene CSV offline auswerten
uv run src/redispatch_heute.py --input data/raw/redispatch_2026-12-23.csv

# Anderen Pfad für den Markdown-Bericht verwenden
uv run src/redispatch_heute.py --bericht reports/mein-redispatch.md
```

`uv run` richtet bei Bedarf automatisch die virtuelle Umgebung ein. Die Abhängigkeiten
stehen in `pyproject.toml` und sind mit `uv.lock` reproduzierbar festgeschrieben.

## Aufbau

```
src/redispatch_heute.py                    Abruf, Normalisierung, Auswertung, Markdown-Bericht
.vscode/tasks.json                         VS-Code-Task „Redispatch: Heute holen“
pyproject.toml                             Projekt- und Abhängigkeitsdefinition (uv)
uv.lock                                    festgeschriebene Abhängigkeiten
.gitignore                                 .venv und Python-Caches
reports/redispatch_<Datum>.md              automatisch erzeugter Tagesbericht
reports/redispatch_<Datum>_vergleich.svg   Vergleichsgrafik (EE-Reduktion vs. konventionelle Erhöhung)
data/raw/redispatch_<Datum>.csv            vollständiger CSV-Download (Rohdaten)
data/raw/redispatch_<Datum>.meta.json      Abrufzeitpunkt, SHA-256, Zeilen
data/raw/auswertung_<Datum>.json           Kennzahlen und Cluster-Tabelle
data/raw/smard_preise_<Datum>.json         abgerufene SMARD-Day-Ahead-Stundenpreise
docs/2026-12-23_wind_abregelung.md         Dokumentation des ersten Testlaufs
```

## Was steht im Markdown-Bericht?

- **Vergleichsgrafik (SVG):** wie viel erneuerbare Erzeugung gedrosselt und wie viel
  konventionelle Erzeugung erhöht wurde – als Tagesarbeit in GWh, mit Anteil und
  Differenz.
- **Auf einen Blick:** betroffene erneuerbare Cluster, Reduktionsmaßnahmen, Summe der mittleren Leistungen, gesamte Reduktionsarbeit, rechnerisches Tagesmittel und die zum Abrufzeitpunkt aktiven Cluster.
- **Größte Cluster:** die fünf Cluster mit der meisten Reduktionsarbeit.
- **Alle betroffenen Cluster:** Tabelle mit Zeitraum, Maßnahmenzahl, mittlerer Leistung und Arbeit, absteigend sortiert.
- **Alle Redispatch-Kategorien:** Überblick über alle Primärenergiearten und Richtungen (Reduktion/Erhöhung), jeweils ohne Probefahrten.
- **Was kostet das? (Schätzung):** Marktwert der EE-Reduktion und der konventionellen Mehreinspeisung anhand der stündlichen SMARD-Day-Ahead-Preise (DE-LU), inklusive Preisabrufzeitpunkt, Methode und Jahreskontext.
- **Methodik und Dateilinks:** Filterregeln, Einordnung der Werte und Links zu Rohdaten und JSON.

Die Vergleichsgrafik stellt die Summe der veröffentlichten `GESAMTE_ARBEIT_MWH` für
„Erneuerbar – Reduktion“ und „Konventionell – Erhöhung“ gegenüber. Sie zeigt keine
1:1-Zuordnung einzelner Abregelungs- und Ersatzmaßnahmen; konventionelle Reduktion
und sonstige Maßnahmen sind nicht dargestellt. Die Zeile „Nicht als konventionelle
Erhöhung erfasst“ heißt nicht, dass diese Energie nicht ersetzt wurde: Die
vermarktete oder geplante Einspeisung fällt weg und muss im System anderweitig
ausgeglichen werden – auch durch eine geringere Last bzw. Lastreduktion, andere
Erzeugung, Importe oder Speicher.

Der Abschnitt **„Was kostet das?“** bewertet die EE-Reduktion und die konventionelle
Erhöhung mit den stündlichen Day-Ahead-Preisen von SMARD (DE-LU). Die Arbeit jeder
Maßnahme wird dafür gleichmäßig über ihr Zeitfenster verteilt. Das Ergebnis ist eine
Schätzung des Marktwerts – keine Abrechnung tatsächlicher Redispatchkosten und ohne
Importe, Lastmaßnahmen oder Reservekraftwerke. Quelle und Preisabrufzeitpunkt stehen
im Bericht.

## Zählregeln und Datenhinweise

- Ausgewertet werden Maßnahmen, deren Zeitraum den gewählten Tag überlappt.
- Für die erneuerbaren Reduktionen gilt: `RICHTUNG` enthält „reduzieren“,   `GRUND_DER_MASSNAHME` ist nicht „Probefahrt“ und `PRIMAERENERGIEART` = „Erneuerbar“.
- Die Zählung nutzt verschiedene `BETROFFENE_ANLAGE`-Werte (Anlagen bzw. Cluster), nicht die Zahl der Zeilen. Mehrere Maßnahmen pro Cluster werden in der Tabelle   addiert.
- `MITTLERE_LEISTUNG_MW` ist der veröffentlichte Mittelwert je Maßnahme und `GESAMTE_ARBEIT_MWH` die Arbeit der Maßnahme. Die Summe über Maßnahmen ist kein gleichzeitiger Momentanwert.
- Die Quelle weist die Energieart „Erneuerbar“ aus, nicht „Wind“. Die Zahl einzelner Windenergieanlagen steht nicht in den Daten; veröffentlicht werden Anlagen- bzw. Cluster-Bezeichnungen wie „UW Dörpen-West“ oder „AVA Cluster Voslapp“.
- Die Veröffentlichung ist eine Momentaufnahme und wird im Tagesverlauf fortgeschrieben. Der Abrufzeitpunkt steht im Bericht und in der Meta-JSON.

Der Download ist ein ASP.NET-WebForms-Postback. netztransparenz.de stellt kein auffindbares freie API bereit. Das Skript liest die Formularfelder der Seite (inklusive `__VIEWSTATE_CACHEKEY` und `__EVENTVALIDATION`), setzt `__EVENTTARGET` auf den CSV-Button und schickt die Datumsfelder mit. Die Seite liefert die CSV auch bei gesetzten Datumsfiltern für den gesamten verfügbaren Zeitraum; das Skript filtert deshalb lokal auf den gewählten Tag (Ortszeit Europe/Berlin).
