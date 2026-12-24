#!/usr/bin/env python3
"""Tagesauswertung der Netztransparenz-Redispatchdaten.

Der CSV-Download der Netztransparenz-Redispatchseite ist ein ASP.NET-WebForms-
Postback. Dieses Skript holt die Seite, baut den Postback mit den Formularfeldern
der Seite nach und filtert die gelieferte CSV anschließend lokal auf den
gewünschten Tag (Europe/Berlin). Zusätzlich entsteht ein lesbarer
Markdown-Tagesbericht unter reports/redispatch_<Datum>.md. Für eine
Kostenschätzung werden stündliche SMARD-Day-Ahead-Preise (DE-LU) verwendet.

Beispiel:
    uv run src/redispatch_heute.py --oeffnen
    uv run src/redispatch_heute.py --datum 2026-12-23
    uv run src/redispatch_heute.py --datum 2026-12-23 --json
    uv run src/redispatch_heute.py --input data/raw/redispatch_2026-12-23.csv
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import subprocess
import sys
import time
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from bs4 import BeautifulSoup

URL = (
    "https://www.netztransparenz.de/de-de/Systemdienstleistungen/"
    "Betriebsfuehrung/Redispatch"
)
BERLIN = ZoneInfo("Europe/Berlin")
ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
REPORT_DIR = ROOT / "reports"

# SMARD (Bundesnetzagentur): stündlicher Day-Ahead-Preis Deutschland/Luxemburg.
SMARD_PRICE_API = "https://www.smard.de/app/chart_data/4169/DE-LU"
SMARD_PRICE_PAGE = "https://www.smard.de/home/marktdaten"
SMARD_JAHRESKONTEXT = (
    "https://www.smard.de/page/home/topic-article/216804/219906/"
    "massnahmenvolumen-im-gesamtjahr-stabil"
)

# Der erste Redispatch-Block der Seite; Modul 5852 ist "kurativer Redispatch".
MODUL_PREFIX = "dnn$ctr2598$View$"
DOWNLOAD_BUTTON = MODUL_PREFIX + "DownloadCSVButton"
FROM_FIELD = MODUL_PREFIX + "FromDatePicker"
TO_FIELD = MODUL_PREFIX + "ToDatePicker"

NUMERIC_COLUMNS = [
    "MITTLERE_LEISTUNG_MW",
    "MAXIMALE_LEISTUNG_MW",
    "GESAMTE_ARBEIT_MWH",
]
REQUIRED_COLUMNS = [
    "BEGINN_DATUM",
    "BEGINN_UHRZEIT",
    "ENDE_DATUM",
    "ENDE_UHRZEIT",
    "GRUND_DER_MASSNAHME",
    "RICHTUNG",
    *NUMERIC_COLUMNS,
    "ANWEISENDER_UENB",
    "BETROFFENE_ANLAGE",
    "PRIMAERENERGIEART",
]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0 Safari/537.36"
)


def _de_zu_zahl(text: str) -> float:
    """'1.234,56' -> 1234.56; '87,5' -> 87.5."""
    return float(text.replace(".", "").replace(",", "."))


def _hole_csv_einmal(datum: str, timeout: int = 180) -> tuple[bytes, datetime]:
    """Löst den CSV-Download der Redispatchseite aus.

    Gibt die CSV-Bytes und den Zeitstempel der Antwort (Europe/Berlin) zurück.
    Die Datumsauswahl der Seite wird mitgeschickt; der Download enthält aber
    den gesamten verfügbaren Zeitraum. Gefiltert wird deshalb lokal.
    """
    tag = date.fromisoformat(datum)
    if not (2021 <= tag.year <= 2100):
        raise ValueError("Datum liegt außerhalb des erwarteten Bereichs.")

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    seite = session.get(URL, timeout=timeout)
    seite.raise_for_status()
    soup = BeautifulSoup(seite.content, "html.parser")
    form = soup.find("form")
    if form is None:
        raise RuntimeError("Die Redispatchseite enthält kein Formular.")

    # Alle Felder des Forms übernehmen, die nicht zum zweiten Modul gehören.
    felder: dict[str, str] = {}
    for el in form.find_all(["input", "select", "textarea"]):
        name = el.get("name")
        if not name:
            continue
        if el.name == "select":
            opt = el.find("option", selected=True) or el.find("option")
            felder[name] = opt.get("value", "") if opt else ""
        elif el.get("type") in ("checkbox", "radio"):
            if el.has_attr("checked"):
                felder[name] = el.get("value", "on")
        else:
            felder[name] = el.get("value", "")

    for name in list(felder):
        if name.startswith("dnn$ctr5852$"):
            del felder[name]

    felder["__EVENTTARGET"] = DOWNLOAD_BUTTON
    felder["__EVENTARGUMENT"] = ""

    # Datumsfelder: verstecktes Datenfeld (ISO) + sichtbares Eingabefeld (dt.).
    for feld in (FROM_FIELD, TO_FIELD):
        felder[feld] = datum
        felder[feld + "$dateInput"] = tag.strftime("%d.%m.%Y")
    felder[MODUL_PREFIX + "cbbDownloadTimZone"] = "ME(S)Z"

    # Wichtig: Die Telerik-ClientState-Felder nicht selbst setzen; mit einem
    # handgebauten JSON antwortet die Seite mit einem Serverfehler.
    antwort = session.post(
        URL,
        data=felder,
        headers={"Referer": URL, "Origin": "https://www.netztransparenz.de"},
        timeout=timeout,
    )
    antwort.raise_for_status()

    content_type = antwort.headers.get("Content-Type", "")
    if "text/csv" not in content_type:
        raise RuntimeError(
            "Der Postback lieferte keine CSV, sondern "
            f"{content_type!r} ({len(antwort.content)} Bytes). "
            "Wahrscheinlich hat sich die Seite geändert."
        )

    try:
        abgerufen = parsedate_to_datetime(antwort.headers["Date"]).astimezone(BERLIN)
    except (KeyError, TypeError, ValueError):
        abgerufen = datetime.now(BERLIN)

    return antwort.content, abgerufen


def hole_csv(
    datum: str, timeout: int = 180, versuche: int = 3
) -> tuple[bytes, datetime]:
    """Ruft die Redispatch-CSV mit kurzer Wiederholung bei Serverfehlern ab.

    Der Postback liefert gelegentlich statt der CSV wieder die HTML-Seite
    (z. B. bei einem abgelaufenen ViewState). In diesem Fall wird der Abruf mit
    einer frischen Sitzung wiederholt.
    """
    letzter_fehler: Exception | None = None
    for versuch in range(1, versuche + 1):
        try:
            return _hole_csv_einmal(datum, timeout)
        except (requests.RequestException, RuntimeError) as exc:
            letzter_fehler = exc
            if versuch < versuche:
                time.sleep(versuch * 2)
    raise RuntimeError(
        f"CSV-Abruf nach {versuche} Versuchen fehlgeschlagen: {letzter_fehler}"
    ) from letzter_fehler


def hole_smard_preise(datum: str, timeout: int = 60) -> dict[str, Any]:
    """Holt stündliche Day-Ahead-Preise (Marktgebiet DE-LU) von SMARD.

    Die SMARD-Chart-API ist offen und liefert Wochenfenster. Aus dem Index wird
    das passende Fenster gewählt und daraus die Stunden des gewählten Tages in
    Ortszeit (Europe/Berlin) extrahiert.
    """
    ziel = date.fromisoformat(datum)
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    index_antwort = session.get(
        f"{SMARD_PRICE_API}/index_hour.json", timeout=timeout
    )
    index_antwort.raise_for_status()
    index_daten = index_antwort.json()

    passend: list[tuple[date, int]] = []
    for ms in index_daten.get("timestamps", []):
        start = datetime.fromtimestamp(ms / 1000, BERLIN).date()
        if start <= ziel:
            passend.append((start, ms))
    if not passend:
        raise RuntimeError(f"Kein SMARD-Preisfenster für {datum} gefunden.")

    _, fenster_ms = max(passend)
    daten_url = f"{SMARD_PRICE_API}/4169_DE-LU_hour_{fenster_ms}.json"
    daten_antwort = session.get(daten_url, timeout=timeout)
    daten_antwort.raise_for_status()
    daten = daten_antwort.json()

    stunden: list[dict[str, Any]] = []
    for ms, preis in daten.get("series", []):
        if preis is None:
            continue
        dt = datetime.fromtimestamp(ms / 1000, BERLIN)
        if dt.date() == ziel:
            stunden.append(
                {"zeit": dt.isoformat(), "preis_eur_mwh": float(preis)}
            )
    stunden.sort(key=lambda h: h["zeit"])
    if not stunden:
        raise RuntimeError(
            f"Keine SMARD-Day-Ahead-Preise für {datum} verfügbar."
        )

    return {
        "datum": datum,
        "quelle": SMARD_PRICE_PAGE,
        "api_url": daten_url,
        "abgerufen_am": datetime.now(BERLIN).isoformat(timespec="seconds"),
        "fenster_timestamp_ms": fenster_ms,
        "meta_data": daten.get("meta_data"),
        "stunden": stunden,
    }


def berechne_kostenschaetzung(
    df: pd.DataFrame, datum: str, preise: dict[str, Any]
) -> dict[str, Any] | None:
    """Schätzt den Börsenwert der EE-Reduktion und der konventionellen Erhöhung.

    Die veröffentlichte Arbeit einer Maßnahme wird gleichmäßig über ihr
    Zeitfenster verteilt und stündlich mit dem Day-Ahead-Preis bewertet.
    Das ist eine Marktwert-Schätzung, keine Abrechnung der Redispatchkosten.
    """
    tag = pd.Timestamp(date.fromisoformat(datum))
    tag_ende = tag + pd.Timedelta(days=1)

    preis_map: dict[pd.Timestamp, float] = {}
    for h in preise.get("stunden", []):
        zeit = pd.Timestamp(h["zeit"]).tz_localize(None)
        preis_map[zeit] = float(h["preis_eur_mwh"])
    if not preis_map:
        return None

    heute = df[(df["start"] < tag_ende) & (df["ende"] > tag)]
    ohne_test = heute[~heute["GRUND_DER_MASSNAHME"].eq("Probefahrt")]
    ee = ohne_test[
        (ohne_test["PRIMAERENERGIEART"] == "Erneuerbar")
        & ohne_test["RICHTUNG"].str.contains("reduzieren", case=False, na=False)
    ]
    konv = ohne_test[
        (ohne_test["PRIMAERENERGIEART"] == "Konventionell")
        & ohne_test["RICHTUNG"].str.contains("erhöhen", case=False, na=False)
    ]

    def bewerte(zeilen: pd.DataFrame) -> tuple[float, float, float]:
        wert = 0.0
        menge = 0.0
        ohne_preis = 0.0
        for _, r in zeilen.iterrows():
            dauer = (r["ende"] - r["start"]).total_seconds() / 3600.0
            if dauer <= 0:
                continue
            for stunde in pd.date_range(
                tag, tag_ende - pd.Timedelta(hours=1), freq="h"
            ):
                a = max(r["start"], stunde)
                b = min(r["ende"], stunde + pd.Timedelta(hours=1))
                if b <= a:
                    continue
                anteil = (b - a).total_seconds() / 3600.0 / dauer
                energie = float(r["GESAMTE_ARBEIT_MWH"]) * anteil
                preis = preis_map.get(stunde)
                if preis is None:
                    ohne_preis += energie
                else:
                    wert += energie * preis
                    menge += energie
        return menge, wert, ohne_preis

    ee_menge, ee_wert, ee_offen = bewerte(ee)
    konv_menge, konv_wert, konv_offen = bewerte(konv)
    if ee_menge <= 0 or (ee_offen + konv_offen) > 0.01:
        return None

    tagesmittel = sum(preis_map.values()) / len(preis_map)
    gesamt_menge = ee_menge + konv_menge
    return {
        "art": "Schätzung",
        "methode": (
            "Stundengewichtung mit SMARD-Day-Ahead-Preisen (DE-LU); "
            "Energie je Maßnahme gleichmäßig über das Zeitfenster verteilt"
        ),
        "quelle_url": SMARD_PRICE_PAGE,
        "preis_api_url": preise.get("api_url"),
        "preis_abgerufen_am": preise.get("abgerufen_am"),
        "preisstunden": len(preis_map),
        "tagesmittelpreis_eur_mwh": round(tagesmittel, 2),
        "ee_abregelung": {
            "menge_mwh": round(ee_menge, 2),
            "gewichteter_preis_eur_mwh": round(ee_wert / ee_menge, 2),
            "marktwert_eur": round(ee_wert, 2),
        },
        "konventionelle_erhoehung": {
            "menge_mwh": round(konv_menge, 2),
            "gewichteter_preis_eur_mwh": (
                round(konv_wert / konv_menge, 2) if konv_menge else None
            ),
            "marktwert_eur": round(konv_wert, 2),
        },
        "summe_marktwert_eur": round(ee_wert + konv_wert, 2),
        "vergleich_tagesmittel_eur": round(tagesmittel * gesamt_menge, 2),
    }


def lade_csv(quelle: str | Path | io.BytesIO) -> pd.DataFrame:
    """Liest die Netztransparenz-CSV und normalisiert Zahlen und Zeiten."""
    df = pd.read_csv(quelle, sep=";", encoding="utf-8-sig", dtype=str)
    df.columns = [c.strip().lstrip("\ufeff") for c in df.columns]

    fehlend = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if fehlend:
        raise ValueError(f"CSV-Spalten fehlen: {fehlend}")

    for c in NUMERIC_COLUMNS:
        df[c] = df[c].map(_de_zu_zahl)

    # Die Zeiten der CSV sind Ortszeit (ZEITZONE_VON/BIS = CET/CEST).
    df["start"] = pd.to_datetime(
        df["BEGINN_DATUM"] + " " + df["BEGINN_UHRZEIT"],
        format="%d.%m.%Y %H:%M",
        errors="raise",
    )
    df["ende"] = pd.to_datetime(
        df["ENDE_DATUM"] + " " + df["ENDE_UHRZEIT"],
        format="%d.%m.%Y %H:%M",
        errors="raise",
    )
    return df


def werte_aus(df: pd.DataFrame, datum: str, abgerufen: datetime | None) -> dict[str, Any]:
    """Kennzahlen für einen Kalendertag (Europe/Berlin).

    Betrachtet werden Maßnahmen, die den Tag überlappen (begonnen am Tag
    oder davor und noch nicht beendet). Als "abgeregelt" zählen nur
    Reduction-Maßnahmen; "Probefahrt" wird ausgeschlossen.
    """
    tag = pd.Timestamp(date.fromisoformat(datum))
    tag_ende = tag + pd.Timedelta(days=1)

    heute = df[(df["start"] < tag_ende) & (df["ende"] > tag)].copy()

    reduziert = heute[
        heute["RICHTUNG"].str.contains("reduzieren", case=False, na=False)
    ].copy()
    probefahrt = reduziert["GRUND_DER_MASSNAHME"].eq("Probefahrt")
    echt = reduziert[~probefahrt].copy()

    ee = echt[echt["PRIMAERENERGIEART"] == "Erneuerbar"].copy()

    def richtungskurz(text: str) -> str:
        if "reduzieren" in text:
            return "Reduktion"
        if "erhöhen" in text:
            return "Erhöhung"
        return text

    alle_echt = heute[~heute["GRUND_DER_MASSNAHME"].eq("Probefahrt")].copy()
    gesamt = alle_echt.assign(Richtungskurz=alle_echt["RICHTUNG"].map(richtungskurz))
    gruppen = (
        gesamt.groupby(["PRIMAERENERGIEART", "Richtungskurz"], sort=False)
        .agg(
            massnahmen=("start", "size"),
            cluster=("BETROFFENE_ANLAGE", "nunique"),
            summe_mittlere_leistung_mw=("MITTLERE_LEISTUNG_MW", "sum"),
            summe_arbeit_mwh=("GESAMTE_ARBEIT_MWH", "sum"),
        )
        .reset_index()
    )
    alle_kategorien: list[dict[str, Any]] = []
    for _, r in gruppen.iterrows():
        alle_kategorien.append(
            {
                "primaerenergieart": r["PRIMAERENERGIEART"],
                "richtung": r["Richtungskurz"],
                "massnahmen": int(r["massnahmen"]),
                "cluster": int(r["cluster"]),
                "summe_mittlere_leistung_mw": round(
                    float(r["summe_mittlere_leistung_mw"]), 2
                ),
                "summe_arbeit_mwh": round(float(r["summe_arbeit_mwh"]), 2),
            }
        )
    art_reihenfolge = {"Erneuerbar": 0, "Konventionell": 1, "Sonstiges": 2}
    richtung_reihenfolge = {"Reduktion": 0, "Erhöhung": 1}
    alle_kategorien.sort(
        key=lambda x: (
            art_reihenfolge.get(x["primaerenergieart"], 99),
            richtung_reihenfolge.get(x["richtung"], 99),
        )
    )

    def summe(d: pd.DataFrame, spalte: str) -> float:
        return round(float(d[spalte].sum()), 2)

    agg = (
        ee.groupby("BETROFFENE_ANLAGE", sort=False)
        .agg(
            von=("start", "min"),
            bis=("ende", "max"),
            massnahmen=("start", "size"),
            mittlere_leistung_mw=("MITTLERE_LEISTUNG_MW", "sum"),
            maximale_leistung_mw=("MAXIMALE_LEISTUNG_MW", "max"),
            arbeit_mwh=("GESAMTE_ARBEIT_MWH", "sum"),
        )
        .sort_values("arbeit_mwh", ascending=False)
        .reset_index()
    )
    cluster = []
    for _, r in agg.iterrows():
        cluster.append(
            {
                "name": r["BETROFFENE_ANLAGE"],
                "von": r["von"].strftime("%d.%m.%Y %H:%M"),
                "bis": r["bis"].strftime("%d.%m.%Y %H:%M"),
                "massnahmen": int(r["massnahmen"]),
                "mittlere_leistung_mw": round(float(r["mittlere_leistung_mw"]), 2),
                "maximale_leistung_mw": round(float(r["maximale_leistung_mw"]), 2),
                "arbeit_mwh": round(float(r["arbeit_mwh"]), 2),
            }
        )

    stunden = (tag_ende - tag) / pd.Timedelta(hours=1)
    ergebnis: dict[str, Any] = {
        "datum": datum,
        "zeitzone": "Europe/Berlin",
        "quelle": URL,
        "abgerufen_am": abgerufen.isoformat(timespec="seconds") if abgerufen else None,
        "hinweis_zaehlung": (
            "BETROFFENE_ANLAGE ist die veröffentlichte Anlagen-/Cluster-"
            "Bezeichnung. Der Datensatz enthält keine Stückzahl einzelner "
            "Windenergieanlagen und unterscheidet nur die Primaerenergieart "
            "'Erneuerbar' (nicht Wind)."
        ),
        "kennzahlen": {
            "ee_massnahmen": int(len(ee)),
            "ee_cluster": int(ee["BETROFFENE_ANLAGE"].nunique()),
            "summe_mittlere_leistung_mw": summe(ee, "MITTLERE_LEISTUNG_MW"),
            "summe_maximale_leistung_mw": summe(ee, "MAXIMALE_LEISTUNG_MW"),
            "summe_arbeit_mwh": summe(ee, "GESAMTE_ARBEIT_MWH"),
            "rechnerisches_tagesmittel_mw": round(
                float(ee["GESAMTE_ARBEIT_MWH"].sum()) / stunden, 2
            ),
            "probefahrt_in_ee_ausgeschlossen": int(
                (probefahrt & (heute["PRIMAERENERGIEART"] == "Erneuerbar")).sum()
            ),
        },
        "cluster": cluster,
        "alle_kategorien": alle_kategorien,
    }

    if abgerufen is not None:
        jetzt = pd.Timestamp(abgerufen.replace(tzinfo=None))
        aktiv = ee[(ee["start"] <= jetzt) & (ee["ende"] > jetzt)]
        ergebnis["kennzahlen"].update(
            {
                "aktive_ee_cluster_zum_abrufzeitpunkt": int(
                    aktiv["BETROFFENE_ANLAGE"].nunique()
                ),
                "aktive_ee_massnahmen_zum_abrufzeitpunkt": int(len(aktiv)),
                "aktive_summe_mittlere_leistung_mw": summe(
                    aktiv, "MITTLERE_LEISTUNG_MW"
                ),
            }
        )
    return ergebnis


def formatiere_zahl(wert: float) -> str:
    return f"{wert:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _abruf_text(iso: str | None) -> str:
    if not iso:
        return "nicht verfügbar"
    dt = datetime.fromisoformat(iso)
    if dt.tzinfo is not None:
        dt = dt.astimezone(BERLIN)
    tz = (dt.tzname() or "").strip()
    tz = {"CET": "MEZ", "CEST": "MESZ"}.get(tz, tz)
    return f"{dt:%d.%m.%Y, %H:%M:%S} Uhr {tz}".strip()


def _zeitraum_text(von: str, bis: str) -> str:
    """'24.12.2026 00:00' + '24.12.2026 13:00' -> '00:00–13:00'."""
    a = datetime.strptime(von, "%d.%m.%Y %H:%M")
    b = datetime.strptime(bis, "%d.%m.%Y %H:%M")
    if a.date() == b.date():
        return f"{a:%H:%M}–{b:%H:%M}"
    return f"{a:%d.%m. %H:%M}–{b:%d.%m. %H:%M}"


def _vergleichswerte(ergebnis: dict[str, Any]) -> dict[str, float] | None:
    """Liefert EE-Reduktion und konventionelle Erhöhung für die Vergleichsgrafik."""
    gruppen = {
        (g["primaerenergieart"], g["richtung"]): g
        for g in (ergebnis.get("alle_kategorien") or [])
    }
    ee = gruppen.get(("Erneuerbar", "Reduktion"))
    if not ee or float(ee["summe_arbeit_mwh"]) <= 0:
        return None
    konv = gruppen.get(("Konventionell", "Erhöhung"))
    ee_mwh = float(ee["summe_arbeit_mwh"])
    konv_mwh = float(konv["summe_arbeit_mwh"]) if konv else 0.0
    return {
        "ee_mwh": ee_mwh,
        "konv_mwh": konv_mwh,
        "anteil_prozent": konv_mwh / ee_mwh * 100.0,
        "differenz_mwh": ee_mwh - konv_mwh,
    }


def _abruf_kurz(iso: str | None) -> str:
    if not iso:
        return "Datenstand unbekannt"
    dt = datetime.fromisoformat(iso)
    if dt.tzinfo is not None:
        dt = dt.astimezone(BERLIN)
    tz = (dt.tzname() or "").strip()
    tz = {"CET": "MEZ", "CEST": "MESZ"}.get(tz, tz)
    return f"{dt:%d.%m.%Y, %H:%M} Uhr {tz}".strip()


def _gwh(mwh: float) -> str:
    """MWh als GWh mit einer Nachkommastelle im deutschen Zahlenformat."""
    return f"{mwh / 1000.0:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _mio_euro(wert: float) -> str:
    return (
        f"{wert / 1_000_000:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        + " Mio. €"
    )


def erzeuge_vergleich_svg(ergebnis: dict[str, Any]) -> str | None:
    """Erzeugt eine einfache Vergleichsgrafik als eigenständiges SVG.

    Zwei Balken zeigen die EE-Reduktionsarbeit und die konventionelle
    Erhöhungsarbeit in GWh. Die Grafik ist bewusst ohne Chart-Bibliothek
    gebaut, damit sie offline und in der VS-Code-Markdown-Vorschau funktioniert.
    """
    v = _vergleichswerte(ergebnis)
    if v is None:
        return None

    ee = v["ee_mwh"]
    konv = v["konv_mwh"]
    anteil = v["anteil_prozent"]
    differenz = v["differenz_mwh"]
    datum = date.fromisoformat(ergebnis["datum"]).strftime("%d.%m.%Y")
    stand = _abruf_kurz(ergebnis.get("abgerufen_am"))

    plot_breite = 904.0
    max_wert = max(ee, konv, 1.0)
    ee_breite = plot_breite * ee / max_wert
    konv_breite = plot_breite * konv / max_wert

    if differenz >= 0:
        differenz_text = (
            f"{_gwh(differenz)} GWh · {differenz / ee * 100:.0f} % der EE-Abregelung"
        )
    else:
        differenz_text = (
            f"Konventionelle Erhöhung übersteigt EE-Abregelung um {_gwh(-differenz)} GWh"
        )

    in_bar = ""
    if konv_breite >= 270:
        in_bar = (
            f'<text x="66" y="333" class="inbar">≈ {anteil:.0f} % der EE-Abregelung</text>'
        )

    style = """
    text { font-family: "Segoe UI", Arial, Helvetica, sans-serif; fill: #0f172a; }
    .kicker { font-size: 14px; font-weight: 700; letter-spacing: 1.4px; fill: #64748b; }
    .title { font-size: 30px; font-weight: 700; }
    .subtitle { font-size: 17px; fill: #475569; }
    .label { font-size: 20px; font-weight: 700; }
    .value { font-size: 28px; font-weight: 700; }
    .inbar { font-size: 17px; font-weight: 700; fill: #ffffff; }
    .diff-label { font-size: 16px; font-weight: 600; fill: #475569; }
    .diff-value { font-size: 19px; font-weight: 700; }
    .note { font-size: 13px; fill: #64748b; }
    """
    beschreibung = (
        f"{_gwh(ee)} GWh erneuerbare Erzeugung wurden per Redispatch gedrosselt; "
        f"{_gwh(konv)} GWh konventionelle Erzeugung wurden erhöht. "
        f"Das entspricht etwa {anteil:.0f} Prozent der EE-Reduktion."
    )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 510" width="100%" role="img" aria-labelledby="chart-title chart-desc">
  <title id="chart-title">EE-Abregelung und konventionelle Erhöhung am {datum}</title>
  <desc id="chart-desc">{beschreibung}</desc>
  <style>{style}</style>
  <rect x="0" y="0" width="1000" height="510" rx="18" fill="#f8fafc"/>
  <rect x="0" y="0" width="8" height="510" rx="4" fill="#16a34a"/>

  <text x="48" y="50" class="kicker">REDISPATCH-TAGESBILANZ · {datum}</text>
  <text x="48" y="96" class="title">EE-Erzeugung gedrosselt, konventionell hochgefahren</text>
  <text x="48" y="126" class="subtitle">Tagesarbeit der veröffentlichten Maßnahmen · Energie in Gigawattstunden (GWh)</text>

  <text x="48" y="180" class="label">EE-Erzeugung gedrosselt</text>
  <text x="952" y="180" text-anchor="end" class="value">{_gwh(ee)} GWh</text>
  <rect x="48" y="194" width="{ee_breite:.1f}" height="58" rx="8" fill="#16a34a"/>

  <text x="48" y="298" class="label">Konventionell hochgefahren</text>
  <text x="952" y="298" text-anchor="end" class="value">{_gwh(konv)} GWh</text>
  <rect x="48" y="312" width="{konv_breite:.1f}" height="58" rx="8" fill="#475569"/>
  {in_bar}

  <line x1="48" y1="396" x2="952" y2="396" stroke="#cbd5e1" stroke-width="1"/>
  <text x="48" y="426" class="diff-label">Nicht als konventionelle Erhöhung erfasst</text>
  <text x="952" y="426" text-anchor="end" class="diff-value">{differenz_text}</text>

  <text x="48" y="459" class="note">Quelle: Netztransparenz – Redispatch · Stand: {stand} · ohne Probefahrten</text>
  <text x="48" y="477" class="note">Summe der veröffentlichten Maßnahmen-Arbeit (GESAMTE_ARBEIT_MWH). Keine 1:1-Zuordnung von Abregelung und Ersatz.</text>
  <text x="48" y="495" class="note">Nicht dargestellt: konventionelle Reduktion und sonstige Maßnahmen.</text>
</svg>
'''


def erzeuge_markdown(
    ergebnis: dict[str, Any], bild_datei: str | None = None
) -> str:
    """Erzeugt einen lesbaren Tagesbericht aus den Kennzahlen."""
    k = ergebnis["kennzahlen"]
    datum = date.fromisoformat(ergebnis["datum"]).strftime("%d.%m.%Y")
    abgerufen = _abruf_text(ergebnis.get("abgerufen_am"))
    dateiname = f"redispatch_{ergebnis['datum']}.csv"
    jsonname = f"auswertung_{ergebnis['datum']}.json"

    zeilen: list[str] = [
        f"# Redispatch-Bericht – {datum}",
        "",
        f"**Datenstand:** {abgerufen}  ",
        f"**Quelle:** [Netztransparenz – Redispatch]({URL})",
        "",
        "## Auf einen Blick",
        "",
    ]
    if bild_datei:
        zeilen += [
            f"![EE-Erzeugung gedrosselt und konventionell hochgefahren am {datum}]({bild_datei})",
            "",
            "*EE-Abregelung und konventionelle Erhöhung als Tagesarbeit in GWh.*",
            "",
        ]
    zeilen += [
        "| Kennzahl | Wert |",
        "|---|---:|",
        f"| Betroffene erneuerbare Cluster | **{k['ee_cluster']}** |",
        f"| Reduktionsmaßnahmen | **{k['ee_massnahmen']}** |",
        f"| Summe der mittleren Leistungen | {formatiere_zahl(k['summe_mittlere_leistung_mw'])} MW |",
        f"| Gesamte Reduktionsarbeit | {formatiere_zahl(k['summe_arbeit_mwh'])} MWh |",
        f"| Rechnerisches Tagesmittel | {formatiere_zahl(k['rechnerisches_tagesmittel_mw'])} MW |",
    ]
    if "aktive_ee_cluster_zum_abrufzeitpunkt" in k:
        zeilen += [
            f"| Zum Abrufzeitpunkt aktiv | {k['aktive_ee_cluster_zum_abrufzeitpunkt']} Cluster ({k['aktive_ee_massnahmen_zum_abrufzeitpunkt']} Maßnahmen) |",
            f"| Summe der mittleren Leistungen der aktiven Maßnahmen | {formatiere_zahl(k['aktive_summe_mittlere_leistung_mw'])} MW |",
        ]
    zeilen += [
        "",
        "**Einordnung:** Die Leistungswerte sind Summen der veröffentlichten "
        "Maßnahmen-Mittelwerte und kein gleichzeitiger Momentanwert. Die Quelle "
        "veröffentlicht Anlagen-/Cluster-Bezeichnungen; eine Anzahl einzelner "
        "Windenergieanlagen steht nicht in den Daten. Die Energieart heißt dort "
        "„Erneuerbar“, nicht „Wind“.",
        "Die Differenz zur konventionellen Erhöhung kann auch durch Lastreduktion, "
        "Importe, Speicher oder andere Maßnahmen ausgeglichen werden.",
        "",
    ]

    cluster = ergebnis.get("cluster") or []
    if cluster:
        zeilen += ["## Größte Cluster nach Reduktionsarbeit", ""]
        for i, c in enumerate(cluster[:5], 1):
            zeilen.append(
                f"{i}. **{c['name']}** – {formatiere_zahl(c['arbeit_mwh'])} MWh "
                f"(mittlere Leistung {formatiere_zahl(c['mittlere_leistung_mw'])} MW)"
            )
        zeilen += [
            "",
            "## Alle betroffenen Cluster",
            "",
            "Absteigend nach Reduktionsarbeit sortiert. Zeitraum in Ortszeit "
            "(MEZ/MESZ, Europe/Berlin).",
            "",
            "| Cluster | Zeitraum | Maßnahmen | Mittlere Leistung (MW) | Arbeit (MWh) |",
            "|---|---|---:|---:|---:|",
        ]
        for c in cluster:
            zeilen.append(
                f"| {c['name']} | {_zeitraum_text(c['von'], c['bis'])} | "
                f"{c['massnahmen']} | {formatiere_zahl(c['mittlere_leistung_mw'])} | "
                f"{formatiere_zahl(c['arbeit_mwh'])} |"
            )
        zeilen += [
            f"| **Summe** | | **{k['ee_massnahmen']}** | "
            f"**{formatiere_zahl(k['summe_mittlere_leistung_mw'])}** | "
            f"**{formatiere_zahl(k['summe_arbeit_mwh'])}** |",
            "",
        ]

    alle = ergebnis.get("alle_kategorien") or []
    if alle:
        anzahl_gesamt = sum(g["massnahmen"] for g in alle)
        zeilen += [
            "## Alle Redispatch-Kategorien",
            "",
            f"Vollständiger Überblick über alle Primärenergiearten und Richtungen "
            f"(ohne Probefahrten): insgesamt **{anzahl_gesamt}** Maßnahmen. "
            "Die Clusterzahlen je Gruppe können sich überschneiden.",
            "",
            "| Energieart | Richtung | Maßnahmen | Cluster | Summe mittlere Leistung (MW) | Arbeit (MWh) |",
            "|---|---|---:|---:|---:|---:|",
        ]
        for g in alle:
            zeilen.append(
                f"| {g['primaerenergieart']} | {g['richtung']} | {g['massnahmen']} | "
                f"{g['cluster']} | {formatiere_zahl(g['summe_mittlere_leistung_mw'])} | "
                f"{formatiere_zahl(g['summe_arbeit_mwh'])} |"
            )
        zeilen.append("")

    kosten = ergebnis.get("kostenschaetzung")
    if kosten:
        ee_k = kosten["ee_abregelung"]
        konv_k = kosten["konventionelle_erhoehung"]
        gesamt_menge = ee_k["menge_mwh"] + konv_k["menge_mwh"]
        zeilen += [
            "## Was kostet das? (Schätzung)",
            "",
            "**Wichtig: Das ist eine Schätzung, keine Abrechnung.** Die "
            "Redispatch-CSV enthält keine Preise. Für die Größenordnung werden "
            "die veröffentlichten Energiemengen mit den stündlichen "
            "Day-Ahead-Preisen von SMARD (Marktgebiet DE-LU) bewertet.",
            "",
            "| Baustein | Menge (MWh) | Stundengewichteter Börsenpreis | Marktwert |",
            "|---|---:|---:|---:|",
            f"| EE-Erzeugung gedrosselt (entgangener Marktwert) | "
            f"{formatiere_zahl(ee_k['menge_mwh'])} | "
            f"{formatiere_zahl(ee_k['gewichteter_preis_eur_mwh'])} €/MWh | "
            f"{_mio_euro(ee_k['marktwert_eur'])} |",
            f"| Konventionelle Mehreinspeisung | "
            f"{formatiere_zahl(konv_k['menge_mwh'])} | "
            f"{formatiere_zahl(konv_k['gewichteter_preis_eur_mwh'])} €/MWh | "
            f"{_mio_euro(konv_k['marktwert_eur'])} |",
            f"| **Summe der Marktwerte** | **{formatiere_zahl(gesamt_menge)}** | | "
            f"**{_mio_euro(kosten['summe_marktwert_eur'])}** |",
            "",
            f"Der einfache Tagesdurchschnittspreis betrug "
            f"{formatiere_zahl(kosten['tagesmittelpreis_eur_mwh'])} €/MWh. Daraus "
            f"ergäbe sich ein Vergleichswert von "
            f"{_mio_euro(kosten['vergleich_tagesmittel_eur'])}; die stundengewichtete "
            "Schätzung ist niedriger, weil die Maßnahmen überwiegend in den "
            "Nachtstunden mit niedrigen Preisen stattfanden.",
            "",
            "*Methode: Die Arbeit jeder Maßnahme wird gleichmäßig über ihr "
            "veröffentlichtes Zeitfenster verteilt und je Stunde mit dem "
            "Day-Ahead-Preis bewertet. Es werden keine tatsächlichen "
            "Redispatchkosten, Entschädigungen, Importe oder Lastmaßnahmen "
            "abgebildet.*",
            "",
            f"*Preisquelle: [SMARD – Marktpreise DE-LU]({kosten['quelle_url']}) · "
            f"Preisabruf: {_abruf_kurz(kosten.get('preis_abgerufen_am'))} · "
            f"{kosten['preisstunden']} Stunden*",
            "",
            "**Jahreskontext (2025, vorläufig):** Laut SMARD betrug das gesamte "
            "Netzengpassmanagement 3,071 Mrd. €. Davon entfielen 433 Mio. € auf "
            "den finanziellen Ausgleich für abgeregelte EE (9,379 TWh; rund "
            "46 €/MWh) und 1,176 Mrd. € auf Redispatch mit konventionellen "
            f"Marktkraftwerken. [SMARD-Jahresartikel]({SMARD_JAHRESKONTEXT})",
            "",
        ]

    zeilen += [
        "## Methodik",
        "",
        f"- Ausgewertet wurden Maßnahmen, deren Zeitraum den {datum} "
        "(Europe/Berlin) überlappt.",
        "- **Erneuerbare Reduktion:** `RICHTUNG` = „Wirkleistungseinspeisung "
        "reduzieren“, `PRIMAERENERGIEART` = „Erneuerbar“; `GRUND_DER_MASSNAHME` "
        "„Probefahrt“ ist ausgeschlossen.",
        "- **Cluster:** verschiedene `BETROFFENE_ANLAGE`-Werte; mehrere Maßnahmen "
        "desselben Clusters sind in der Tabelle addiert.",
        "- **Aktiv:** Das veröffentlichte Zeitfenster enthält den Abrufzeitpunkt; "
        "der Leistungswert ist die Summe der Maßnahmen-Mittelwerte.",
        "- Die Werte sind eine Momentaufnahme. Die Quelle wird im Tagesverlauf "
        "fortgeschrieben; erneutes Ausführen des Tasks aktualisiert Bericht und "
        "Rohdaten.",
        "",
        "## Dateien",
        "",
        f"- Rohdaten: [{dateiname}](../data/raw/{dateiname})",
        f"- Kennzahlen als JSON: [{jsonname}](../data/raw/{jsonname})",
        f"- Meta: [redispatch_{ergebnis['datum']}.meta.json]"
        f"(../data/raw/redispatch_{ergebnis['datum']}.meta.json)",
        "",
    ]
    return "\n".join(zeilen)


def oeffne_markdown(pfad: Path) -> None:
    """Öffnet den Bericht in VS Code, sofern eine CLI verfügbar ist."""
    for programm in ("code-insiders", "code"):
        exe = shutil.which(programm)
        if not exe:
            continue
        try:
            subprocess.Popen([exe, "--reuse-window", str(pfad)])
            return
        except OSError:
            continue
    print("Hinweis: VS-Code-CLI nicht gefunden. Bericht bitte manuell öffnen:")
    print(pfad)


def drucke_text(ergebnis: dict[str, Any]) -> None:
    k = ergebnis["kennzahlen"]
    print(f"Netztransparenz Redispatch - {ergebnis['datum']} (Europe/Berlin)")
    print(f"Abgerufen: {ergebnis['abgerufen_am']}")
    print()
    print(
        "Erneuerbare Reduktionen (ohne Probefahrt): "
        f"{k['ee_massnahmen']} Massnahmen an {k['ee_cluster']} Clustern"
    )
    print(
        "Summe der mittleren Leistungen: "
        f"{formatiere_zahl(k['summe_mittlere_leistung_mw'])} MW"
    )
    print(f"Summe der Arbeit: {formatiere_zahl(k['summe_arbeit_mwh'])} MWh")
    print(
        "Rechnerisches Tagesmittel: "
        f"{formatiere_zahl(k['rechnerisches_tagesmittel_mw'])} MW"
    )
    if "aktive_ee_cluster_zum_abrufzeitpunkt" in k:
        print()
        print(
            f"Zum Abrufzeitpunkt aktiv: {k['aktive_ee_cluster_zum_abrufzeitpunkt']} "
            f"Cluster, {formatiere_zahl(k['aktive_summe_mittlere_leistung_mw'])} MW "
            "(Summe der mittleren Leistungen)"
        )
    kosten = ergebnis.get("kostenschaetzung")
    if kosten:
        print()
        print(
            "Kostenschaetzung (Marktwert, keine Abrechnung): "
            f"{_mio_euro(kosten['summe_marktwert_eur'])}"
        )
    print()
    print("Hinweis: Das sind Anlagen-/Cluster-Bezeichnungen, keine Anzahl")
    print("einzelner Windraeder. Die publizierte Energieart ist 'Erneuerbar'.")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--datum",
        default=datetime.now(BERLIN).date().isoformat(),
        help="Tag im Format JJJJ-MM-TT (Standard: heute in Europe/Berlin)",
    )
    p.add_argument(
        "--input",
        type=Path,
        help="Vorhandene CSV verwenden, nicht erneut herunterladen",
    )
    p.add_argument("--json", action="store_true", help="Ergebnis als JSON ausgeben")
    p.add_argument(
        "--bericht",
        type=Path,
        help="Zielpfad für den Markdown-Bericht (Standard: reports/redispatch_<Datum>.md)",
    )
    p.add_argument(
        "--oeffnen",
        "--open",
        dest="oeffnen",
        action="store_true",
        help="Markdown-Bericht nach dem Erstellen in VS Code öffnen",
    )
    args = p.parse_args(argv)

    datum = date.fromisoformat(args.datum).isoformat()
    abgerufen: datetime | None

    if args.input:
        text = args.input.read_bytes()
        df = lade_csv(io.BytesIO(text))
        meta = args.input.with_suffix(".meta.json")
        abgerufen = None
        if meta.exists():
            try:
                abgerufen = datetime.fromisoformat(json.loads(meta.read_text())["abgerufen_am"])
            except (KeyError, ValueError):
                pass
    else:
        content, abgerufen = hole_csv(datum)
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        ziel = RAW_DIR / f"redispatch_{datum}.csv"
        ziel.write_bytes(content)
        df = lade_csv(io.BytesIO(content))

        meta = {
            "quelle": URL,
            "datum": datum,
            "abgerufen_am": abgerufen.isoformat(timespec="seconds"),
            "datei": ziel.name,
            "bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "zeilen": int(len(df)),
            "erster_beginn": df["start"].min().strftime("%d.%m.%Y %H:%M"),
            "letzter_beginn": df["start"].max().strftime("%d.%m.%Y %H:%M"),
        }
        (RAW_DIR / f"redispatch_{datum}.meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    ergebnis = werte_aus(df, datum, abgerufen)

    # Tagesaktuelle SMARD-Day-Ahead-Preise für die Kostenschätzung.
    preis_datei = RAW_DIR / f"smard_preise_{datum}.json"
    preise: dict[str, Any] | None = None
    try:
        preise = hole_smard_preise(datum)
        preis_datei.write_text(
            json.dumps(preise, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except Exception as exc:  # Preisoption darf den Bericht nicht verhindern.
        print(f"Warnung: SMARD-Preise nicht abrufbar: {exc}", file=sys.stderr)
        if preis_datei.exists():
            try:
                preise = json.loads(preis_datei.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                preise = None
    if preise is not None:
        kosten = berechne_kostenschaetzung(df, datum, preise)
        if kosten is not None:
            ergebnis["kostenschaetzung"] = kosten
        else:
            print(
                "Hinweis: Unvollständige SMARD-Preise; keine Kostenschätzung erstellt.",
                file=sys.stderr,
            )

    ziel_json = RAW_DIR / f"auswertung_{datum}.json"
    ziel_json.write_text(
        json.dumps(ergebnis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    if args.bericht:
        bericht_pfad = args.bericht.expanduser()
        if not bericht_pfad.is_absolute():
            bericht_pfad = Path.cwd() / bericht_pfad
    else:
        bericht_pfad = REPORT_DIR / f"redispatch_{datum}.md"
    bericht_pfad.parent.mkdir(parents=True, exist_ok=True)
    svg_datei: str | None = None
    svg_text = erzeuge_vergleich_svg(ergebnis)
    if svg_text is not None:
        svg_datei = f"redispatch_{datum}_vergleich.svg"
        (bericht_pfad.parent / svg_datei).write_text(svg_text, encoding="utf-8")
    bericht_pfad.write_text(erzeuge_markdown(ergebnis, svg_datei), encoding="utf-8")

    if args.json:
        print(json.dumps(ergebnis, ensure_ascii=False, indent=2))
    else:
        drucke_text(ergebnis)
        print()
        print(f"Markdown-Bericht: {bericht_pfad}")
        if svg_datei:
            print(f"Vergleichsgrafik: {bericht_pfad.parent / svg_datei}")
    if args.oeffnen:
        oeffne_markdown(bericht_pfad)
    return 0


if __name__ == "__main__":
    sys.exit(main())
