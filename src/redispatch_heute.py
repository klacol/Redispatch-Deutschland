#!/usr/bin/env python3
"""Tagesauswertung der Netztransparenz-Redispatchdaten.

Der CSV-Download der Netztransparenz-Redispatchseite ist ein ASP.NET-WebForms-
Postback. Dieses Skript holt die Seite, baut den Postback mit den Formularfeldern
der Seite nach und filtert die gelieferte CSV anschließend lokal auf den
gewünschten Tag (Europe/Berlin). Zusätzlich entsteht ein lesbarer
Markdown-Tagesbericht unter reports/redispatch_<Datum>.md.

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


def hole_csv(datum: str, timeout: int = 180) -> tuple[bytes, datetime]:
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


def erzeuge_markdown(ergebnis: dict[str, Any]) -> str:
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
    bericht_pfad.write_text(erzeuge_markdown(ergebnis), encoding="utf-8")

    if args.json:
        print(json.dumps(ergebnis, ensure_ascii=False, indent=2))
    else:
        drucke_text(ergebnis)
        print()
        print(f"Markdown-Bericht: {bericht_pfad}")
    if args.oeffnen:
        oeffne_markdown(bericht_pfad)
    return 0


if __name__ == "__main__":
    sys.exit(main())
