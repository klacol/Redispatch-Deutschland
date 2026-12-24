# Redispatch-Jahresbericht 2026

**Datenstand:** 24.12.2026, 10:37:33 Uhr MEZ  
**Zeitraum:** 01.01.2026 – 24.12.2026 · **vorläufig**  
**Quelle:** [Netztransparenz – Redispatch](https://www.netztransparenz.de/de-de/Systemdienstleistungen/Betriebsfuehrung/Redispatch)

## Auf einen Blick

| Kennzahl | Wert |
|---|---:|
| EE-Reduktion (Erneuerbar, ohne Probefahrten) | **8.107,3 GWh** |
| EE-Reduktionsmaßnahmen | 6.630 |
| Betroffene EE-Cluster (verschiedene Anlagen) | 227 |
| Konventionelle Erhöhung | **8.922,9 GWh** |
| Verhältnis konv. Erhöhung / EE-Reduktion | 110 % |
| Alle Reduktionen (alle Energiearten) | 13.304,0 GWh |
| Alle Erhöhungen (alle Energiearten) | 11.534,4 GWh |

**Kurz gesagt:** Im Jahr 2026 wurden bis zum 24.12.2026 **8.107,3 GWh** erneuerbare Erzeugung gedrosselt. Im selben Zeitraum wurden **8.922,9 GWh** konventionelle Erzeugung hochgefahren. Das Verhältnis ist rechnerisch und keine 1:1-Zuordnung einzelner Maßnahmen.

> **Vorläufig:** Dezember ist nur bis 24.12.2026 enthalten. Die Monate davor sind vollständig; die Jahressummen sind keine Hochrechnung auf das Gesamtjahr.

## Monatsverlauf

![Monatliche EE-Reduktion und konventionelle Erhöhung 2026](redispatch_jahr_2026_monat.svg)

*Monatswerte: gesamte veröffentlichte Redispatch-Arbeit, zugeordnet nach Beginn der Maßnahme. Die Balken sind dieselbe Skala; die genauen Werte stehen in der Monatsliste.*

## Monatsliste

| Monat | EE-Reduktion (GWh) | Konv. Erhöhung (GWh) | Verhältnis | EE-Maßnahmen | EE-Cluster |
|---|---:|---:|---:|---:|---:|
| Januar | 847,5 | 1.164,9 | 138 % | 423 | 64 |
| Februar | 262,6 | 413,6 | 158 % | 214 | 41 |
| März | 580,7 | 599,5 | 103 % | 630 | 98 |
| April | 458,5 | 479,1 | 104 % | 628 | 110 |
| Mai | 282,0 | 175,1 | 62 % | 490 | 91 |
| Juni | 533,9 | 487,6 | 91 % | 706 | 99 |
| Juli | 702,8 | 592,6 | 84 % | 561 | 108 |
| August | 441,9 | 460,2 | 104 % | 552 | 117 |
| September | 1.322,6 | 1.539,8 | 116 % | 914 | 110 |
| Oktober | 1.388,6 | 1.412,6 | 102 % | 669 | 109 |
| November | 521,9 | 888,4 | 170 % | 446 | 94 |
| Dezember* | 764,4 | 709,5 | 93 % | 397 | 73 |
| **2026 (bis 24.12.2026)** | **8.107,3** | **8.922,9** | **110 %** | **6.630** | **227** |

*Dezember nur bis 24.12.2026 (unvollständiger Monat). Die Clusterzahl in der Jahressumme zählt jeden Cluster einmal; die Monatswerte können denselben Cluster mehrfach enthalten.*

## Kumulierte Entwicklung

![Kumulierte EE-Reduktion und konventionelle Erhöhung 2026](redispatch_jahr_2026_kumuliert.svg)

*Kumulierte Summe der Monatswerte ab 1. Januar. Die Endpunkte entsprechen den Jahressummen in der Tabelle oben.*

## Alle Redispatch-Kategorien im Jahr

Vollständiger Überblick über alle Primärenergiearten und Richtungen (ohne Probefahrten) für den Zeitraum 01.01.2026 – 24.12.2026:

| Energieart | Richtung | Maßnahmen | Cluster | Arbeit (GWh) |
|---|---|---:|---:|---:|
| Erneuerbar | Reduktion | 6.630 | 227 | 8.107,3 |
| Erneuerbar | Erhöhung | 12 | 2 | 1,7 |
| Konventionell | Reduktion | 5.443 | 108 | 5.004,0 |
| Konventionell | Erhöhung | 7.650 | 137 | 8.922,9 |
| Sonstiges | Reduktion | 678 | 33 | 192,6 |
| Sonstiges | Erhöhung | 1.846 | 21 | 2.609,9 |

## Methodik

- **Zeitraum:** Maßnahmen mit Beginn ab 01.01.2026 bis einschließlich 24.12.2026 (Europe/Berlin).
- **Monatszuordnung:** nach dem Beginn der Maßnahme (`BEGINN_DATUM`). Die gesamte veröffentlichte Arbeit `GESAMTE_ARBEIT_MWH` zählt in diesem Monat, auch wenn die Maßnahme über den Monatswechsel läuft. Deshalb sind die Monatswerte ohne Doppelzählung zur Jahressumme addierbar.
- **EE-Reduktion:** `PRIMAERENERGIEART` = „Erneuerbar“ und `RICHTUNG` = „Wirkleistungseinspeisung reduzieren“; `GRUND_DER_MASSNAHME` „Probefahrt“ ist ausgeschlossen. „Erneuerbar“ unterscheidet nicht nach Wind und PV.
- **Konventionelle Erhöhung:** `PRIMAERENERGIEART` = „Konventionell“ und `RICHTUNG` = „Wirkleistungseinspeisung erhöhen“; ohne Probefahrten.
- **Cluster:** verschiedene `BETROFFENE_ANLAGE`-Werte. Das sind veröffentlichte Anlagen- bzw. Cluster-Bezeichnungen, keine Anzahl einzelner Windräder.
- **Verhältnis:** konventionelle Erhöhung geteilt durch EE-Reduktion. Es ist ein rechnerischer Vergleich und keine Aussage, welches Kraftwerk welche Abregelung ersetzt. Konventionelle Reduktion, sonstige Maßnahmen, Importe und Laständerungen sind nicht gegengerechnet.
- **Datenstand:** Die Netztransparenz-Veröffentlichung wird im Tagesverlauf fortgeschrieben. Der Bericht ist eine Momentaufnahme; erneutes Ausführen aktualisiert ihn.

## Dateien

- Rohdaten: [redispatch_2026.csv](../data/raw/redispatch_2026.csv)
- Maschinenlesbare Auswertung: [auswertung_jahr_2026.json](../data/raw/auswertung_jahr_2026.json)
