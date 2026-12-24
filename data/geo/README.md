# Standortkoordinaten

`standorte.json` ordnet die in den Redispatchdaten veröffentlichten Namen aus
`BETROFFENE_ANLAGE` einer Koordinate zu. Der Schlüssel ist immer der **exakte
Text** der Anlagenbezeichnung.

## Annahme

Umspannwerke (`UW …`) und Cluster (`AVA Cluster …`, `SHN Cluster …`,
`BAG NWAK-Cluster …`) werden als **lokaler Verteilungsraum** verstanden. Die
Koordinate ist deshalb eine grobe Standortbasis für die räumliche Auswertung –
kein exakter Standort einer einzelnen Erzeugungsanlage. Die größten
Umspannwerke wurden manuell geprüft und von groben Geocoding-Treffern korrigiert.

## Herkunft

- **A1 / J1:** Match-Tabellen aus
  <https://github.com/cucearda/redispatch-plant-mapping> (`results/A1/…` und
  `results/J1/…`). A1 ist die primäre Quelle; wenn dort eine Koordinate fehlt,
  wird J1 als Fallback genutzt.
- **manuell_geprueft:** Koordinate wurde gegen Karte/OSM geprüft; die URL steht
  in `quelle`.
- **fehlt:** noch keine Koordinate eingetragen.

Die Felder `konfidenz`, `methode`, `review` und `koordinatenquelle` geben die
Einschätzung des Quellprojekts wieder. Sie sind Hinweise, keine Gewähr.

## Eintrag

```json
"UW Dörpen-West": {
  "name": "Dörpen West",
  "typ": "substation",
  "lat": 52.980862,
  "lon": 7.256692,
  "status": "manuell_geprueft",
  "konfidenz": "manuell",
  "methode": "OSM/Mapcarta",
  "quelle": "https://mapcarta.com/de/W142487746",
  "notiz": "OSM-Weg 142487746",
  "review": false,
  "_2026_gwh": 1677.1
}
```

- `lat`, `lon`: Dezimalgrad WGS84.
- `status`: `manuell_geprueft`, `uebernommen_A1`, `uebernommen_J1` oder `fehlt`.
- `_2026_gwh`: nur Priorisierungshilfe (Menge 2026), keine Koordinate.
- Nach manueller Recherche: `lat`, `lon`, `status: "manuell_geprueft"`, `quelle`
  (URL) und kurze `notiz` setzen.

## Prüfen

```powershell
uv run src/redispatch_geo.py --jahr 2026
```

Der Befehl prüft die JSON-Struktur und meldet getrennt für EE-Reduktion und
konventionelle Erhöhung, wie viel Prozent der Menge eine Koordinate haben. Die
offenen Namen werden nach Menge sortiert ausgegeben. Zusätzlich entsteht
`data/raw/auswertung_geo_2026.json` mit derselben Abdeckung.
