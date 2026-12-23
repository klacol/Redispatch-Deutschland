# Redispatch-Deutschland

Kleine, nachvollziehbare Auswertung der von [Netztransparenz](https://www.netztransparenz.de/de-de/Systemdienstleistungen/Betriebsfuehrung/Redispatch)
veröffentlichten Redispatchmaßnahmen.

## Aktuelle Frage: Windkraft-Abregelung am 23.12.2026

**Ergebnis:** Für den 23.12.2026 verzeichnet die Netztransparenz-CSV **18 betroffene
Wind-/EE-Cluster** mit **20 Reduktionsmaßnahmen** (Stand 17:35:59 MEZ). Das ist
**nicht die Anzahl einzelner Windräder** – die Quelle veröffentlicht Anlagen- bzw.
Cluster-Bezeichnungen wie „UW Dörpen-West“ oder „AVA Cluster Voslapp“, aber keine
Stückzahl von Windenergieanlagen.

- 18 Cluster, 20 Maßnahmen, davon 13 Cluster zum Abrufzeitpunkt im laufenden Zeitfenster
- Summe der mittleren Leistungen über alle heutigen Maßnahmen: **3.402,06 MW**
- Summe der gesamten Arbeit: **36.392,63 MWh**
- Summe der mittleren Leistungen der zum Abrufzeitpunkt laufenden Maßnahmen: **2.866,01 MW**

Ausführliche Dokumentation mit allen 18 Clustern und der Methodik:
[`docs/2026-12-23_wind_abregelung.md`](docs/2026-12-23_wind_abregelung.md)

## Aufbau

```
src/redispatch_heute.py                 Abruf, Normalisierung, Tagesauswertung
requirements.txt                         Python-Abhängigkeiten
docs/2026-12-23_wind_abregelung.md      Ergebnis und Methodik
data/raw/redispatch_2026-12-23.csv      vollständiger CSV-Download (Rohdaten)
data/raw/redispatch_2026-12-23.meta.json Abrufzeitpunkt, SHA-256, Zeilen
data/raw/auswertung_2026-12-23.json     Kennzahlen und Cluster-Tabelle
```

## Nutzung

Voraussetzung: Python 3.10 oder neuer.

```powershell
python -m pip install -r requirements.txt

# Heute (Europe/Berlin) auswerten und CSV neu herunterladen
python src/redispatch_heute.py

# Bestimmten Tag auswerten
python src/redispatch_heute.py --datum 2026-12-23

# Maschinenlesbare Ausgabe
python src/redispatch_heute.py --datum 2026-12-23 --json

# Bereits heruntergeladene CSV offline auswerten
python src/redispatch_heute.py --input data/raw/redispatch_2026-12-23.csv
```

Der Download der Netztransparenz-Seite ist ein ASP.NET-WebForms-Postback. Das Skript
liest die Formularfelder der Seite (inklusive `__VIEWSTATE_CACHEKEY` und
`__EVENTVALIDATION`), setzt `__EVENTTARGET` auf den CSV-Button und schickt die
Datumsfelder mit. Die Seite liefert die CSV auch bei gesetzten Datumsfiltern für den
gesamten verfügbaren Zeitraum; das Skript filtert deshalb lokal auf den gewählten Tag
(Ortszeit Europe/Berlin).

## Zählregeln

- Maßnahmenzeitraum überlappt den gewählten Tag.
- `RICHTUNG` enthält „reduzieren“ (keine Erhöhung).
- `GRUND_DER_MASSNAHME` ist nicht „Probefahrt“.
- `PRIMAERENERGIEART` = „Erneuerbar“.
- Zählung: verschiedene `BETROFFENE_ANLAGE`-Werte (Cluster), nicht Zeilen.
- `PRIMAERENERGIEART` unterscheidet nicht nach Wind; die Einordnung der heutigen
  EE-Cluster als Wind-Cluster erfolgt über die Anlagenbezeichnungen und ist im
  Dokument erläutert.

## Datenhinweis

Die Redispatch-Veröffentlichung ist eine Momentaufnahme und wird tagesaktuell
fortgeschrieben. `MITTLERE_LEISTUNG_MW` ist der veröffentlichte Mittelwert je
Maßnahme und `GESAMTE_ARBEIT_MWH` die Arbeit der Maßnahme – die Summe über Maßnahmen
ist kein gleichzeitiger Momentanwert. Der Abrufzeitpunkt steht in der Meta-JSON.
