# Redispatch am 23.12.2026 – wie viele Windkraftanlagen sind abgeregelt?

**Kurz:** In der Veröffentlichung von Netztransparenz sind für heute **18 betroffene
Wind-/EE-Cluster mit 20 Reduktionsmaßnahmen** verzeichnet. Das ist die Zahl der
veröffentlichten Anlagen- bzw. Cluster-Bezeichnungen – **nicht die Anzahl einzelner
Windräder**. Eine Stückzahl von Windenergieanlagen enthält der Datensatz nicht.

- **Datenstand:** 23.12.2026, 17:35:59 MEZ (Abruf der CSV)
- **Quelle:** [Netztransparenz – Redispatch](https://www.netztransparenz.de/de-de/Systemdienstleistungen/Betriebsfuehrung/Redispatch), Button „Download CSV“ (Redispatchmaßnahmen)
- **Rohtext des Downloads:** [`data/raw/redispatch_2026-12-23.csv`](../data/raw/redispatch_2026-12-23.csv)
- **Maschinenlesbare Kennzahlen:** [`data/raw/auswertung_2026-12-23.json`](../data/raw/auswertung_2026-12-23.json)

## Was heißt „abgeregelt“ in dieser Zählung?

Gezählt wurden alle Zeilen der CSV, deren Maßnahmenzeitraum den 23.12.2026 (Ortszeit
Europe/Berlin) überlappt und die folgende Bedingungen erfüllen:

1. `RICHTUNG` = „Wirkleistungseinspeisung reduzieren“ (keine Erhöhungen)
2. `GRUND_DER_MASSNAHME` ≠ „Probefahrt“ (Probeabrufe sind keine Netzengpass-Maßnahme)
3. `PRIMAERENERGIEART` = „Erneuerbar“

Dabei ergeben sich **20 Maßnahmen** an **18 verschiedenen** `BETROFFENE_ANLAGE`-Werten.
Alle 20 Maßnahmen sind „Strombedingter Redispatch“; anweisender ÜNB ist durchgehend
TenneT DE. Zwei Cluster (UW Diele, UW Büttel) haben je zwei Maßnahmen.

**Wind-Zuordnung:** Die Spalte `PRIMAERENERGIEART` kennt nur „Konventionell“,
„Erneuerbar“ und „Sonstiges“, nicht „Wind“. In der heutigen EE-Reduktionsliste sind
alle 18 Bezeichnungen nach ihrer Benennung Wind-Cluster (u. a. `OWP Nordsee`,
`WP Emsland`, SHN-/AVA-Cluster und UW-Netzknoten); ausdrücklich als PV bezeichnete
Anlagen kommen nicht vor. Die 18 ist daher eine Zählung betroffener Wind-Cluster,
keine Windrad-Zählung.

## Kennzahlen für den 23.12.2026

| Kennzahl | Wert |
|---|---:|
| Betroffene EE-Cluster (verschiedene `BETROFFENE_ANLAGE`) | **18** |
| Reduktionsmaßnahmen (Zeilen) | 20 |
| Summe der veröffentlichten mittleren Leistungen | 3.402,06 MW |
| Gesamte Arbeit (Reduktion) | 36.392,63 MWh |
| Rechnerisches Tagesmittel (Arbeit / 24 h) | 1.516,36 MW |
| Zum Abrufzeitpunkt laufende Cluster | 13 |
| Summe der mittleren Leistungen der laufenden Maßnahmen | 2.866,01 MW |

**Lesart der Leistungswerte:** `MITTLERE_LEISTUNG_MW` ist der vom ÜNB veröffentlichte
Mittelwert je Maßnahme; `GESAMTE_ARBEIT_MWH` die gesamte Arbeit der Maßnahme.
Die Summen sind Summen dieser Maßnahmenwerte und kein gleichzeitiger Momentanwert.
Der Tageswert enthält auch Maßnahmen, die am Abrufzeitpunkt noch für den späteren
Abend angesetzt waren. „Laufend“ heißt: Das veröffentlichte Zeitfenster enthält den
Abrufzeitpunkt (17:35:59 MEZ); der Wert ist die Summe der Maßnahmen-Mittelwerte,
keine Messung des aktuellen Reduktionsleistungsbedarfs.

## Die 18 betroffenen Cluster

Zeitfenster und Werte sind aus der CSV aggregiert (MEZ). Bei zwei Maßnahmen pro
Cluster sind die mittleren Leistungen addiert; „Maximal“ ist das Maximum der
Einzelmaßnahmen.

| Cluster (BETROFFENE_ANLAGE) | Zeitfenster (MEZ) | Maßnahmen | Mittlere Leistung (MW) | Maximale Leistung (MW) | Arbeit (MWh) |
|---|---|---:|---:|---:|---:|
| UW Dörpen-West | 23.12. 06:00–24.12. 00:00 | 1 | 734,85 | 1.180,00 | 13.227,25 |
| UW Emden-Ost | 23.12. 08:00–24.12. 00:00 | 1 | 761,75 | 2.136,00 | 12.187,94 |
| UW Diele | 23.12. 08:00–23.12. 23:00 | 2 | 436,50 | 461,00 | 2.728,75 |
| AVA Cluster Voslapp | 23.12. 14:45–24.12. 00:00 | 1 | 263,16 | 491,39 | 2.434,23 |
| SHN Cluster Handewitt T414 T415 | 23.12. 15:00–24.12. 00:00 | 1 | 96,95 | 142,43 | 872,58 |
| SHN Cluster Süderdonn T412 T413 | 23.12. 16:15–24.12. 00:00 | 1 | 95,16 | 100,00 | 737,50 |
| SHN Cluster Süderdonn T411 | 23.12. 16:15–24.12. 00:00 | 1 | 95,16 | 100,00 | 737,50 |
| UW Büttel | 23.12. 10:00–23.12. 18:00 | 2 | 127,89 | 300,00 | 603,00 |
| WP Emsland | 23.12. 14:45–24.12. 00:00 | 1 | 55,59 | 66,00 | 514,25 |
| SHN Cluster Heide West T411 T412 | 23.12. 16:15–24.12. 00:00 | 1 | 50,00 | 50,00 | 387,50 |
| SHN Cluster Klixbüll | 23.12. 16:15–24.12. 00:00 | 1 | 50,00 | 50,00 | 387,50 |
| SHN Cluster Heide West T413 | 23.12. 16:15–24.12. 00:00 | 1 | 50,00 | 50,00 | 387,50 |
| SHN Cluster Husum Nord | 23.12. 16:15–24.12. 00:00 | 1 | 50,00 | 50,00 | 387,50 |
| AVA Cluster Twistetal | 23.12. 18:30–23.12. 20:30 | 1 | 145,49 | 216,01 | 290,99 |
| AVA Cluster Würgassen | 23.12. 18:45–23.12. 20:15 | 1 | 166,99 | 200,72 | 250,49 |
| AVA Cluster Elsen | 23.12. 18:45–23.12. 20:15 | 1 | 121,63 | 171,00 | 182,45 |
| OWP Nordsee | 23.12. 12:00–23.12. 12:45 | 1 | 62,67 | 123,67 | 47,00 |
| SHN Cluster Baltic Cable | 23.12. 20:15–23.12. 21:00 | 1 | 38,27 | 45,10 | 28,70 |

## Warum keine Zahl von Windrädern?

`BETROFFENE_ANLAGE` ist die Bezeichnung, unter der der ÜNB eine Maßnahme
veröffentlicht. Bei Wind ist das hier ein Aggregat bzw. Cluster – etwa ein Umspannwerk
(„UW Dörpen-West“), ein Windpark („WP Emsland“) oder ein Offshore-Windpark
(„OWP Nordsee“). Aus einem Cluster lässt sich ohne weitere Quelle nicht ablesen, wie
viele einzelne Windenergieanlagen dahinterstehen. Der Datensatz liefert dazu weder
Stückzahl noch Nennleistung. Die 18 ist deshalb die belastbare Zählung aus dieser
Quelle; eine Windrad-Zahl wäre erst mit einer Zuordnung der Cluster zu den einzelnen
Anlagen (z. B. über Anlagenregister/Netzbetreiberdaten) möglich.

## Reproduktion

```powershell
python -m pip install -r requirements.txt
python src/redispatch_heute.py --datum 2026-12-23
```

Das Skript lädt die Seite, löst den CSV-Download per Postback aus, speichert die
Rohdatei unter `data/raw/`, filtert lokal auf den Tag und schreibt die Kennzahlen als
JSON. Die Tageswerte können sich im Laufe des Tages ändern; der hier dokumentierte
Stand ist der Abruf vom 23.12.2026 um 17:35:59 MEZ.

Die Datumsfelder der Webseite werden mitgesendet; der CSV-Download enthielt in diesem
Abruf aber den gesamten verfügbaren Bereich (01.01.2026 00:00 bis 28.12.2026 10:00,
23.195 Zeilen). Deshalb filtert das Skript die Maßnahmen lokal auf den gewählten Tag.
