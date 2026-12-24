#!/usr/bin/env python3
"""Prüft die lokale Standorttabelle und ihre Abdeckung der Redispatchdaten.

Die Zuordnung läuft über den exakten Text von ``BETROFFENE_ANLAGE``. Die
Koordinaten liegen in ``data/geo/standorte.json`` und können dort manuell
gepflegt werden. Umspannwerke und Cluster werden als lokaler Verteilungsraum
verstanden; die Koordinate ist eine grobe Standortbasis, keine exakte
Anlagenposition.

Beispiel:
    uv run src/redispatch_geo.py --jahr 2026
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from redispatch_heute import BERLIN, RAW_DIR, lade_csv

ROOT = Path(__file__).resolve().parents[1]
STANDORTE = ROOT / "data" / "geo" / "standorte.json"


def lade_standorte(pfad: Path = STANDORTE) -> dict[str, Any]:
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    if "orte" not in daten or not isinstance(daten["orte"], dict):
        raise ValueError(f"{pfad}: 'orte' fehlt oder ist keine Zuordnung.")
    for name, eintrag in daten["orte"].items():
        lat, lon = eintrag.get("lat"), eintrag.get("lon")
        if (lat is None) != (lon is None):
            raise ValueError(f"{name}: nur eine der beiden Koordinaten gesetzt.")
        if lat is not None:
            if not (-90 <= float(lat) <= 90 and -180 <= float(lon) <= 180):
                raise ValueError(f"{name}: Koordinaten außerhalb des gültigen Bereichs.")
    return daten


def standard_bis(jahr: int) -> date:
    """Stichtag aus der vorhandenen Jahresauswertung oder aktuelles Datum."""
    jahresdatei = RAW_DIR / f"auswertung_jahr_{jahr}.json"
    if jahresdatei.exists():
        try:
            return date.fromisoformat(
                json.loads(jahresdatei.read_text(encoding="utf-8"))["bis"]
            )
        except (KeyError, ValueError, json.JSONDecodeError):
            pass
    heute = datetime.now(BERLIN).date()
    if jahr == heute.year:
        return heute
    return date(jahr, 12, 31)


def abdeckung(
    df: pd.DataFrame, orte: dict[str, Any], jahr: int, bis: date
) -> dict[str, Any]:
    tag_start = pd.Timestamp(date(jahr, 1, 1))
    tag_ende = pd.Timestamp(bis) + pd.Timedelta(days=1)
    basis = df[
        (df["start"] >= tag_start)
        & (df["start"] < tag_ende)
        & (~df["GRUND_DER_MASSNAHME"].eq("Probefahrt"))
    ]

    ergebnisse: dict[str, Any] = {}
    for key, art, richtung in (
        ("ee_reduktion", "Erneuerbar", "reduzieren"),
        ("konventionelle_erhoehung", "Konventionell", "erhöhen"),
    ):
        zeilen = basis[
            (basis["PRIMAERENERGIEART"] == art)
            & basis["RICHTUNG"].str.contains(richtung, case=False, na=False)
        ]
        gruppen = zeilen.groupby("BETROFFENE_ANLAGE")["GESAMTE_ARBEIT_MWH"].sum()
        mit_koordinate = [
            name for name in gruppen.index if orte.get(name, {}).get("lat") is not None
        ]
        ohne = gruppen.drop(labels=mit_koordinate, errors="ignore")
        ergebnisse[key] = {
            "menge_mwh": round(float(gruppen.sum()), 2),
            "menge_mit_koordinate_mwh": round(float(gruppen.loc[mit_koordinate].sum()), 2),
            "abdeckung_prozent": round(
                float(gruppen.loc[mit_koordinate].sum() / gruppen.sum() * 100), 2
            )
            if gruppen.sum()
            else 0.0,
            "namen": int(len(gruppen)),
            "namen_mit_koordinate": int(len(mit_koordinate)),
            "fehlende_namen": int(len(ohne)),
            "fehlende_namen_top": [
                {"name": name, "menge_mwh": round(float(wert), 1)}
                for name, wert in ohne.sort_values(ascending=False).head(20).items()
            ],
        }
    return ergebnisse


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--jahr", type=int, default=datetime.now(BERLIN).year)
    p.add_argument("--bis", type=date.fromisoformat)
    p.add_argument(
        "--input",
        type=Path,
        help="Jahres-CSV (Standard: data/raw/redispatch_<Jahr>.csv)",
    )
    args = p.parse_args(argv)

    daten = lade_standorte()
    orte = daten["orte"]
    df = lade_csv(args.input or RAW_DIR / f"redispatch_{args.jahr}.csv")
    bis = args.bis or standard_bis(args.jahr)

    status: dict[str, int] = {}
    for eintrag in orte.values():
        status[eintrag.get("status", "ohne_status")] = (
            status.get(eintrag.get("status", "ohne_status"), 0) + 1
        )

    ergebnis = {
        "jahr": args.jahr,
        "bis": bis.isoformat(),
        "standortdatei": str(STANDORTE.relative_to(ROOT)),
        "eintraege": len(orte),
        "status": status,
        "abdeckung": abdeckung(df, orte, args.jahr, bis),
    }
    ziel = RAW_DIR / f"auswertung_geo_{args.jahr}.json"
    ziel.write_text(
        json.dumps(ergebnis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"Standortdatei: {STANDORTE}")
    print(f"Einträge: {len(orte)} · Status: {status}")
    for label, key in (
        ("EE-Reduktion", "ee_reduktion"),
        ("Konventionelle Erhöhung", "konventionelle_erhoehung"),
    ):
        a = ergebnis["abdeckung"][key]
        print(
            f"{label}: {a['abdeckung_prozent']:.2f} % der Menge räumlich zugeordnet "
            f"({a['namen_mit_koordinate']}/{a['namen']} Namen; "
            f"{a['menge_mit_koordinate_mwh'] / 1000:,.1f} von {a['menge_mwh'] / 1000:,.1f} GWh)"
        )
        for fehlt in a["fehlende_namen_top"][:10]:
            print(f"    offen: {fehlt['name']} – {fehlt['menge_mwh'] / 1000:,.1f} GWh")
    print(f"Auswertung: {ziel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
