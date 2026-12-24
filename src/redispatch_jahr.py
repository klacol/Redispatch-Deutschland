#!/usr/bin/env python3
"""Jahresauswertung der Netztransparenz-Redispatchdaten.

Erzeugt einen Markdown-Jahresbericht mit Monatsliste und SVG-Grafiken. Die
Monatswerte werden nach dem Beginn der jeweiligen Maßnahme zugeordnet und
enthalten die vollständig veröffentlichte Arbeit der Maßnahme
(``GESAMTE_ARBEIT_MWH``). Dadurch sind die Monatswerte ohne Doppelzählung
addierbar.

Beispiel:
    uv run src/redispatch_jahr.py --jahr 2026 --oeffnen
    uv run src/redispatch_jahr.py --jahr 2026 --input data/raw/redispatch_2026.csv
"""

from __future__ import annotations

import argparse
import calendar
import hashlib
import io
import json
import math
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from redispatch_heute import (
    BERLIN,
    RAW_DIR,
    REPORT_DIR,
    URL,
    _abruf_text,
    _gwh,
    hole_csv,
    lade_csv,
    oeffne_markdown,
)

MONATSNAMEN = [
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
]
MONATSKURZ = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]


def _zahl_int(wert: float) -> str:
    return f"{wert:,.0f}".replace(",", ".")


def _richtungskurz(text: str) -> str:
    if "reduzieren" in text:
        return "Reduktion"
    if "erhöhen" in text:
        return "Erhöhung"
    return text


def hole_jahresdaten(jahr: int) -> tuple[pd.DataFrame, datetime, Path]:
    """Holt den kompletten Jahres-CSV-Download und speichert ihn als Jahressatz.

    Die Netztransparenz-Seite liefert unabhängig vom gesetzten Datumsfilter den
    gesamten verfügbaren Jahrgang. Für die Jahresauswertung wird dieser Download
    eigenständig als ``redispatch_<Jahr>.csv`` abgelegt.
    """
    content, abgerufen = hole_csv(f"{jahr}-01-01")
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    ziel = RAW_DIR / f"redispatch_{jahr}.csv"
    ziel.write_bytes(content)
    df = lade_csv(io.BytesIO(content))

    meta = {
        "quelle": URL,
        "jahr": jahr,
        "abgerufen_am": abgerufen.isoformat(timespec="seconds"),
        "datei": ziel.name,
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "zeilen": int(len(df)),
        "erster_beginn": df["start"].min().strftime("%d.%m.%Y %H:%M"),
        "letzter_beginn": df["start"].max().strftime("%d.%m.%Y %H:%M"),
    }
    (RAW_DIR / f"redispatch_{jahr}.meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return df, abgerufen, ziel


def werte_jahr_aus(
    df: pd.DataFrame, jahr: int, bis: date, abgerufen: datetime | None
) -> dict[str, Any]:
    """Aggregiert die Redispatchdaten eines Jahres nach Monaten."""
    tag_start = pd.Timestamp(date(jahr, 1, 1))
    tag_ende = pd.Timestamp(bis) + pd.Timedelta(days=1)

    basis = df[
        (df["start"] >= tag_start)
        & (df["start"] < tag_ende)
        & (~df["GRUND_DER_MASSNAHME"].eq("Probefahrt"))
    ].copy()
    basis["monat"] = basis["start"].dt.month

    ee = basis[
        (basis["PRIMAERENERGIEART"] == "Erneuerbar")
        & basis["RICHTUNG"].str.contains("reduzieren", case=False, na=False)
    ]
    konv_erhoehen = basis[
        (basis["PRIMAERENERGIEART"] == "Konventionell")
        & basis["RICHTUNG"].str.contains("erhöhen", case=False, na=False)
    ]

    letzter_monat = bis.month
    monate: list[dict[str, Any]] = []
    for monat in range(1, letzter_monat + 1):
        e = ee[ee["monat"] == monat]
        k = konv_erhoehen[konv_erhoehen["monat"] == monat]
        ee_mwh = float(e["GESAMTE_ARBEIT_MWH"].sum())
        konv_mwh = float(k["GESAMTE_ARBEIT_MWH"].sum())
        monatsende = date(jahr, monat, calendar.monthrange(jahr, monat)[1])
        monate.append(
            {
                "monat": monat,
                "name": MONATSNAMEN[monat - 1],
                "kurz": MONATSKURZ[monat - 1],
                "vollstaendig": monatsende <= bis,
                "ee_reduktion_mwh": round(ee_mwh, 2),
                "ee_massnahmen": int(len(e)),
                "ee_cluster": int(e["BETROFFENE_ANLAGE"].nunique()),
                "konventionelle_erhoehung_mwh": round(konv_mwh, 2),
                "konventionelle_erhoehung_massnahmen": int(len(k)),
                "verhaeltnis_prozent": (
                    round(konv_mwh / ee_mwh * 100.0, 1) if ee_mwh else None
                ),
            }
        )

    ee_gesamt = float(ee["GESAMTE_ARBEIT_MWH"].sum())
    konv_gesamt = float(konv_erhoehen["GESAMTE_ARBEIT_MWH"].sum())

    mit_richtung = basis.assign(Richtungskurz=basis["RICHTUNG"].map(_richtungskurz))
    gruppen = (
        mit_richtung.groupby(["PRIMAERENERGIEART", "Richtungskurz"], sort=False)
        .agg(
            massnahmen=("start", "size"),
            cluster=("BETROFFENE_ANLAGE", "nunique"),
            arbeit=("GESAMTE_ARBEIT_MWH", "sum"),
        )
        .reset_index()
    )
    art_reihenfolge = {"Erneuerbar": 0, "Konventionell": 1, "Sonstiges": 2}
    richtung_reihenfolge = {"Reduktion": 0, "Erhöhung": 1}
    kategorien: list[dict[str, Any]] = []
    for _, r in gruppen.iterrows():
        kategorien.append(
            {
                "primaerenergieart": r["PRIMAERENERGIEART"],
                "richtung": r["Richtungskurz"],
                "massnahmen": int(r["massnahmen"]),
                "cluster": int(r["cluster"]),
                "arbeit_mwh": round(float(r["arbeit"]), 2),
            }
        )
    kategorien.sort(
        key=lambda x: (
            art_reihenfolge.get(x["primaerenergieart"], 99),
            richtung_reihenfolge.get(x["richtung"], 99),
        )
    )

    reduktion = [g["arbeit_mwh"] for g in kategorien if g["richtung"] == "Reduktion"]
    erhoehung = [g["arbeit_mwh"] for g in kategorien if g["richtung"] == "Erhöhung"]

    return {
        "jahr": jahr,
        "von": f"{jahr}-01-01",
        "bis": bis.isoformat(),
        "abgerufen_am": (
            abgerufen.isoformat(timespec="seconds") if abgerufen else None
        ),
        "quelle": URL,
        "monate": monate,
        "summe": {
            "ee_reduktion_mwh": round(ee_gesamt, 2),
            "ee_massnahmen": int(len(ee)),
            "ee_cluster": int(ee["BETROFFENE_ANLAGE"].nunique()),
            "konventionelle_erhoehung_mwh": round(konv_gesamt, 2),
            "konventionelle_erhoehung_massnahmen": int(len(konv_erhoehen)),
            "verhaeltnis_prozent": round(konv_gesamt / ee_gesamt * 100.0, 1)
            if ee_gesamt
            else None,
            "alle_reduktionen_mwh": round(sum(reduktion), 2),
            "alle_erhoehungen_mwh": round(sum(erhoehung), 2),
        },
        "kategorien": kategorien,
    }


def _svg_style() -> str:
    return """
    text { font-family: "Segoe UI", Arial, Helvetica, sans-serif; fill: #0f172a; }
    .kicker { font-size: 14px; font-weight: 700; letter-spacing: 1.4px; fill: #64748b; }
    .title { font-size: 30px; font-weight: 700; }
    .subtitle { font-size: 16px; fill: #475569; }
    .axis { font-size: 13px; fill: #64748b; }
    .month { font-size: 15px; font-weight: 600; fill: #334155; }
    .legend { font-size: 15px; font-weight: 600; fill: #334155; }
    .note { font-size: 12.5px; fill: #64748b; }
    """


def _de_kurz(iso: str | None) -> str:
    if not iso:
        return "unbekannt"
    return date.fromisoformat(iso).strftime("%d.%m.%Y")


def _teilweise_hinweis(auswertung: dict[str, Any]) -> str:
    letzter = auswertung["monate"][-1]
    if letzter["vollstaendig"]:
        return ""
    return (
        f"* {letzter['name']} nur bis {_de_kurz(auswertung['bis'])} "
        "(laufender Monat, unvollständig)."
    )


def erzeuge_monats_svg(auswertung: dict[str, Any]) -> str:
    """Balkendiagramm: EE-Reduktion und konventionelle Erhöhung je Monat."""
    monate = auswertung["monate"]
    s = auswertung["summe"]
    n = max(len(monate), 1)
    max_wert = max(
        max(m["ee_reduktion_mwh"], m["konventionelle_erhoehung_mwh"]) for m in monate
    ) / 1000.0
    schritt = 500
    max_achse = max(schritt, math.ceil(max_wert / schritt) * schritt)

    w, h = 1000, 560
    links, rechts, oben, unten = 74, 964, 178, 470
    plot_b = rechts - links
    plot_h = unten - oben
    gruppe = plot_b / n
    balken = min(24.0, gruppe * 0.30)
    luecke = 5.0

    teile: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" '
        'role="img" aria-labelledby="mtitel mdesc">',
        f'<title id="mtitel">Monatliche EE-Reduktion und konventionelle Erhöhung {auswertung["jahr"]}</title>',
        '<desc id="mdesc">Balkendiagramm mit der monatlichen erneuerbaren Reduktionsarbeit '
        'und der konventionellen Erhöhungsarbeit in Gigawattstunden.</desc>',
        f"<style>{_svg_style()}</style>",
        f'<rect x="0" y="0" width="{w}" height="{h}" rx="18" fill="#f8fafc"/>',
        f'<rect x="0" y="0" width="8" height="{h}" rx="4" fill="#16a34a"/>',
        f'<text x="48" y="46" class="kicker">JAHRESAUSWERTUNG {auswertung["jahr"]} · REDISPATCH</text>',
        f'<text x="48" y="90" class="title">Monatliche EE-Reduktion und konventionelle Erhöhung</text>',
        '<text x="48" y="118" class="subtitle">Veröffentlichte Redispatch-Arbeit in Gigawattstunden (GWh) · ohne Probefahrten</text>',
        f'<rect x="48" y="138" width="13" height="13" rx="3" fill="#16a34a"/>',
        f'<text x="68" y="150" class="legend">EE-Reduktion: {_gwh(s["ee_reduktion_mwh"])} GWh</text>',
        f'<rect x="420" y="138" width="13" height="13" rx="3" fill="#475569"/>',
        f'<text x="440" y="150" class="legend">Konventionelle Erhöhung: {_gwh(s["konventionelle_erhoehung_mwh"])} GWh</text>',
        f'<text x="{rechts}" y="150" text-anchor="end" class="note">{_de_kurz(auswertung["bis"])}</text>',
    ]

    # Horizontale Gitterlinien und Y-Achse
    tick = 0
    while tick <= max_achse:
        y = unten - (tick / max_achse) * plot_h
        teile.append(
            f'<line x1="{links}" y1="{y:.1f}" x2="{rechts}" y2="{y:.1f}" '
            f'stroke="#e2e8f0" stroke-width="1"/>'
        )
        teile.append(
            f'<text x="{links - 10}" y="{y + 4:.1f}" text-anchor="end" class="axis">'
            f"{_zahl_int(tick)}</text>"
        )
        tick += schritt
    teile.append(
        f'<text x="{links}" y="{oben - 12}" class="axis">GWh</text>'
    )

    for i, m in enumerate(monate):
        cx = links + (i + 0.5) * gruppe
        ee_w = m["ee_reduktion_mwh"] / 1000.0 / max_achse * plot_h
        konv_w = m["konventionelle_erhoehung_mwh"] / 1000.0 / max_achse * plot_h
        x_ee = cx - balken - luecke / 2
        x_konv = cx + luecke / 2
        teile.append(
            f'<rect x="{x_ee:.1f}" y="{unten - ee_w:.1f}" width="{balken:.1f}" '
            f'height="{max(ee_w, 0.5):.1f}" rx="4" fill="#16a34a"/>'
        )
        teile.append(
            f'<rect x="{x_konv:.1f}" y="{unten - konv_w:.1f}" width="{balken:.1f}" '
            f'height="{max(konv_w, 0.5):.1f}" rx="4" fill="#475569"/>'
        )
        label = m["kurz"] + ("" if m["vollstaendig"] else "*")
        teile.append(
            f'<text x="{cx:.1f}" y="{unten + 26}" text-anchor="middle" class="month">{label}</text>'
        )

    teile += [
        f'<line x1="{links}" y1="{unten}" x2="{rechts}" y2="{unten}" stroke="#94a3b8" stroke-width="1"/>',
        f'<text x="48" y="530" class="note">Quelle: Netztransparenz – Redispatch · Monatszuordnung nach Maßnahmenbeginn · Stand: {_abruf_text(auswertung.get("abgerufen_am"))}</text>',
    ]
    hinweis = _teilweise_hinweis(auswertung)
    if hinweis:
        teile.append(f'<text x="48" y="548" class="note">{hinweis.lstrip("* ")}</text>')
    teile.append("</svg>")
    return "\n".join(teile)


def erzeuge_kumuliert_svg(auswertung: dict[str, Any]) -> str:
    """Liniendiagramm: kumulierte EE-Reduktion und konventionelle Erhöhung."""
    monate = auswertung["monate"]
    s = auswertung["summe"]
    n = max(len(monate), 1)

    kum_ee: list[float] = []
    kum_konv: list[float] = []
    lauf_ee = lauf_konv = 0.0
    for m in monate:
        lauf_ee += m["ee_reduktion_mwh"] / 1000.0
        lauf_konv += m["konventionelle_erhoehung_mwh"] / 1000.0
        kum_ee.append(lauf_ee)
        kum_konv.append(lauf_konv)

    max_wert = max(max(kum_ee), max(kum_konv), 1.0)
    if max_wert <= 2000:
        schritt = 500
    elif max_wert <= 5000:
        schritt = 1000
    else:
        schritt = 2000
    max_achse = math.ceil(max_wert / schritt) * schritt

    w, h = 1000, 520
    links, rechts, oben, unten = 82, 960, 178, 438
    plot_b = rechts - links
    plot_h = unten - oben
    teile: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" '
        'role="img" aria-labelledby="ktitel kdesc">',
        f'<title id="ktitel">Kumulierte EE-Reduktion und konventionelle Erhöhung {auswertung["jahr"]}</title>',
        '<desc id="kdesc">Liniendiagramm der seit Jahresbeginn kumulierten erneuerbaren '
        'Reduktionsarbeit und konventionellen Erhöhungsarbeit in Gigawattstunden.</desc>',
        f"<style>{_svg_style()}</style>",
        f'<rect x="0" y="0" width="{w}" height="{h}" rx="18" fill="#f8fafc"/>',
        f'<rect x="0" y="0" width="8" height="{h}" rx="4" fill="#16a34a"/>',
        f'<text x="48" y="46" class="kicker">JAHRESAUSWERTUNG {auswertung["jahr"]} · REDISPATCH</text>',
        f'<text x="48" y="90" class="title">Kumulierte Redispatch-Arbeit im Jahresverlauf</text>',
        '<text x="48" y="118" class="subtitle">Summe seit 1. Januar in Gigawattstunden (GWh) · ohne Probefahrten</text>',
        '<line x1="48" y1="143" x2="86" y2="143" stroke="#16a34a" stroke-width="5" stroke-linecap="round"/>',
        f'<text x="94" y="149" class="legend">EE-Reduktion: {_gwh(s["ee_reduktion_mwh"])} GWh</text>',
        '<line x1="430" y1="143" x2="468" y2="143" stroke="#475569" stroke-width="5" stroke-linecap="round"/>',
        f'<text x="476" y="149" class="legend">Konventionelle Erhöhung: {_gwh(s["konventionelle_erhoehung_mwh"])} GWh</text>',
    ]

    tick = 0
    while tick <= max_achse:
        y = unten - (tick / max_achse) * plot_h
        teile.append(
            f'<line x1="{links}" y1="{y:.1f}" x2="{rechts}" y2="{y:.1f}" '
            f'stroke="#e2e8f0" stroke-width="1"/>'
        )
        teile.append(
            f'<text x="{links - 10}" y="{y + 4:.1f}" text-anchor="end" class="axis">'
            f"{_zahl_int(tick)}</text>"
        )
        tick += schritt
    teile.append(f'<text x="{links}" y="{oben - 12}" class="axis">GWh</text>')

    def punkte(werte: list[float]) -> list[str]:
        return [
            f"{links + (i + 0.5) * plot_b / n:.1f},{unten - (wert / max_achse) * plot_h:.1f}"
            for i, wert in enumerate(werte)
        ]

    ee_punkte = punkte(kum_ee)
    konv_punkte = punkte(kum_konv)
    flaeche = (
        f"{links + 0.5 * plot_b / n:.1f},{unten} "
        + " ".join(ee_punkte)
        + f" {links + (n - 0.5) * plot_b / n:.1f},{unten}"
    )
    teile.append(f'<polygon points="{flaeche}" fill="#16a34a" opacity="0.08"/>')
    teile.append(
        f'<polyline points="{" ".join(konv_punkte)}" fill="none" stroke="#475569" '
        'stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>'
    )
    teile.append(
        f'<polyline points="{" ".join(ee_punkte)}" fill="none" stroke="#16a34a" '
        'stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>'
    )

    for i, m in enumerate(monate):
        cx = links + (i + 0.5) * plot_b / n
        for y, farbe in (
            (unten - (kum_ee[i] / max_achse) * plot_h, "#16a34a"),
            (unten - (kum_konv[i] / max_achse) * plot_h, "#475569"),
        ):
            teile.append(
                f'<circle cx="{cx:.1f}" cy="{y:.1f}" r="4" fill="#ffffff" stroke="{farbe}" stroke-width="2"/>'
            )
        label = m["kurz"] + ("" if m["vollstaendig"] else "*")
        teile.append(
            f'<text x="{cx:.1f}" y="{unten + 26}" text-anchor="middle" class="month">{label}</text>'
        )

    teile += [
        f'<line x1="{links}" y1="{unten}" x2="{rechts}" y2="{unten}" stroke="#94a3b8" stroke-width="1"/>',
        f'<text x="48" y="492" class="note">Quelle: Netztransparenz – Redispatch · Kumulierte Monatswerte nach Maßnahmenbeginn · Stand: {_abruf_text(auswertung.get("abgerufen_am"))}</text>',
    ]
    hinweis = _teilweise_hinweis(auswertung)
    if hinweis:
        teile.append(f'<text x="48" y="510" class="note">{hinweis.lstrip("* ")}</text>')
    teile.append("</svg>")
    return "\n".join(teile)


def erzeuge_markdown(
    auswertung: dict[str, Any],
    monatsgrafik: str,
    kumgrafik: str,
    rohdatei: str,
) -> str:
    jahr = auswertung["jahr"]
    s = auswertung["summe"]
    bis = _de_kurz(auswertung["bis"])
    letzter = auswertung["monate"][-1]
    vorlaeufig = not letzter["vollstaendig"]

    zeilen: list[str] = [
        f"# Redispatch-Jahresbericht {jahr}",
        "",
        f"**Datenstand:** {_abruf_text(auswertung.get('abgerufen_am'))}  ",
        f"**Zeitraum:** 01.01.{jahr} – {bis}"
        + (" · **vorläufig**" if vorlaeufig else "")
        + "  ",
        f"**Quelle:** [Netztransparenz – Redispatch]({URL})",
        "",
        "## Auf einen Blick",
        "",
        "| Kennzahl | Wert |",
        "|---|---:|",
        f"| EE-Reduktion (Erneuerbar, ohne Probefahrten) | **{_gwh(s['ee_reduktion_mwh'])} GWh** |",
        f"| EE-Reduktionsmaßnahmen | {_zahl_int(s['ee_massnahmen'])} |",
        f"| Betroffene EE-Cluster (verschiedene Anlagen) | {_zahl_int(s['ee_cluster'])} |",
        f"| Konventionelle Erhöhung | **{_gwh(s['konventionelle_erhoehung_mwh'])} GWh** |",
        f"| Verhältnis konv. Erhöhung / EE-Reduktion | {_prozent(s['verhaeltnis_prozent'])} |",
        f"| Alle Reduktionen (alle Energiearten) | {_gwh(s['alle_reduktionen_mwh'])} GWh |",
        f"| Alle Erhöhungen (alle Energiearten) | {_gwh(s['alle_erhoehungen_mwh'])} GWh |",
        "",
        f"**Kurz gesagt:** Im Jahr {jahr} wurden bis zum {bis} **{_gwh(s['ee_reduktion_mwh'])} GWh** "
        "erneuerbare Erzeugung gedrosselt. Im selben Zeitraum wurden "
        f"**{_gwh(s['konventionelle_erhoehung_mwh'])} GWh** konventionelle Erzeugung "
        "hochgefahren. Das Verhältnis ist rechnerisch und keine 1:1-Zuordnung "
        "einzelner Maßnahmen.",
        "",
    ]
    if vorlaeufig:
        zeilen += [
            f"> **Vorläufig:** {letzter['name']} ist nur bis {bis} enthalten. "
            "Die Monate davor sind vollständig; die Jahressummen sind keine "
            "Hochrechnung auf das Gesamtjahr.",
            "",
        ]

    zeilen += [
        "## Monatsverlauf",
        "",
        f"![Monatliche EE-Reduktion und konventionelle Erhöhung {jahr}]({monatsgrafik})",
        "",
        "*Monatswerte: gesamte veröffentlichte Redispatch-Arbeit, zugeordnet nach "
        "Beginn der Maßnahme. Die Balken sind dieselbe Skala; die genauen Werte "
        "stehen in der Monatsliste.*",
        "",
        "## Monatsliste",
        "",
        "| Monat | EE-Reduktion (GWh) | Konv. Erhöhung (GWh) | Verhältnis | EE-Maßnahmen | EE-Cluster |",
        "|---|---:|---:|---:|---:|---:|",
    ]

    for m in auswertung["monate"]:
        label = m["name"] if m["vollstaendig"] else m["name"] + "*"
        zeilen.append(
            f"| {label} | {_gwh(m['ee_reduktion_mwh'])} | "
            f"{_gwh(m['konventionelle_erhoehung_mwh'])} | "
            f"{_prozent(m['verhaeltnis_prozent'])} | {_zahl_int(m['ee_massnahmen'])} | "
            f"{_zahl_int(m['ee_cluster'])} |"
        )
    zeilen += [
        f"| **{jahr} (bis {bis})** | **{_gwh(s['ee_reduktion_mwh'])}** | "
        f"**{_gwh(s['konventionelle_erhoehung_mwh'])}** | "
        f"**{_prozent(s['verhaeltnis_prozent'])}** | **{_zahl_int(s['ee_massnahmen'])}** | "
        f"**{_zahl_int(s['ee_cluster'])}** |",
        "",
    ]
    if vorlaeufig:
        zeilen += [
            f"*{letzter['name']} nur bis {bis} (unvollständiger Monat). "
            "Die Clusterzahl in der Jahressumme zählt jeden Cluster einmal; die "
            "Monatswerte können denselben Cluster mehrfach enthalten.*",
            "",
        ]
    else:
        zeilen += [
            "*Die Clusterzahl in der Jahressumme zählt jeden Cluster einmal; die "
            "Monatswerte können denselben Cluster mehrfach enthalten.*",
            "",
        ]

    zeilen += [
        "## Kumulierte Entwicklung",
        "",
        f"![Kumulierte EE-Reduktion und konventionelle Erhöhung {jahr}]({kumgrafik})",
        "",
        "*Kumulierte Summe der Monatswerte ab 1. Januar. Die Endpunkte entsprechen "
        "den Jahressummen in der Tabelle oben.*",
        "",
        "## Alle Redispatch-Kategorien im Jahr",
        "",
        f"Vollständiger Überblick über alle Primärenergiearten und Richtungen "
        f"(ohne Probefahrten) für den Zeitraum 01.01.{jahr} – {bis}:",
        "",
        "| Energieart | Richtung | Maßnahmen | Cluster | Arbeit (GWh) |",
        "|---|---|---:|---:|---:|",
    ]
    for g in auswertung["kategorien"]:
        zeilen.append(
            f"| {g['primaerenergieart']} | {g['richtung']} | {_zahl_int(g['massnahmen'])} | "
            f"{_zahl_int(g['cluster'])} | {_gwh(g['arbeit_mwh'])} |"
        )
    zeilen += [
        "",
        "## Methodik",
        "",
        f"- **Zeitraum:** Maßnahmen mit Beginn ab 01.01.{jahr} bis einschließlich {bis} "
        "(Europe/Berlin).",
        "- **Monatszuordnung:** nach dem Beginn der Maßnahme (`BEGINN_DATUM`). Die "
        "gesamte veröffentlichte Arbeit `GESAMTE_ARBEIT_MWH` zählt in diesem Monat, "
        "auch wenn die Maßnahme über den Monatswechsel läuft. Deshalb sind die "
        "Monatswerte ohne Doppelzählung zur Jahressumme addierbar.",
        "- **EE-Reduktion:** `PRIMAERENERGIEART` = „Erneuerbar“ und `RICHTUNG` = "
        "„Wirkleistungseinspeisung reduzieren“; `GRUND_DER_MASSNAHME` „Probefahrt“ "
        "ist ausgeschlossen. „Erneuerbar“ unterscheidet nicht nach Wind und PV.",
        "- **Konventionelle Erhöhung:** `PRIMAERENERGIEART` = „Konventionell“ und "
        "`RICHTUNG` = „Wirkleistungseinspeisung erhöhen“; ohne Probefahrten.",
        "- **Cluster:** verschiedene `BETROFFENE_ANLAGE`-Werte. Das sind veröffentlichte "
        "Anlagen- bzw. Cluster-Bezeichnungen, keine Anzahl einzelner Windräder.",
        "- **Verhältnis:** konventionelle Erhöhung geteilt durch EE-Reduktion. Es ist "
        "ein rechnerischer Vergleich und keine Aussage, welches Kraftwerk welche "
        "Abregelung ersetzt. Konventionelle Reduktion, sonstige Maßnahmen, Importe "
        "und Laständerungen sind nicht gegengerechnet.",
        "- **Datenstand:** Die Netztransparenz-Veröffentlichung wird im Tagesverlauf "
        "fortgeschrieben. Der Bericht ist eine Momentaufnahme; erneutes Ausführen "
        "aktualisiert ihn.",
        "",
        "## Dateien",
        "",
        f"- Rohdaten: [{rohdatei}](../data/raw/{rohdatei})",
        f"- Maschinenlesbare Auswertung: [auswertung_jahr_{jahr}.json](../data/raw/auswertung_jahr_{jahr}.json)",
        "",
    ]
    return "\n".join(zeilen)


def _prozent(wert: float | None) -> str:
    if wert is None:
        return "–"
    return f"{wert:,.0f} %".replace(",", ".")


def drucke_text(auswertung: dict[str, Any]) -> None:
    s = auswertung["summe"]
    print(f"Redispatch-Jahresauswertung {auswertung['jahr']} (bis {_de_kurz(auswertung['bis'])})")
    print(f"Abgerufen: {auswertung.get('abgerufen_am')}")
    print()
    print(f"EE-Reduktion: {_gwh(s['ee_reduktion_mwh'])} GWh "
          f"({s['ee_massnahmen']} Maßnahmen, {s['ee_cluster']} Cluster)")
    print(f"Konventionelle Erhöhung: {_gwh(s['konventionelle_erhoehung_mwh'])} GWh")
    print(f"Verhältnis: {_prozent(s['verhaeltnis_prozent'])}")
    print()
    print("Monat          EE-Reduktion   Konv. Erhöhung   Verhältnis")
    for m in auswertung["monate"]:
        name = m["name"] + ("" if m["vollstaendig"] else "*")
        print(
            f"{name:<13} {_gwh(m['ee_reduktion_mwh']):>12} {_gwh(m['konventionelle_erhoehung_mwh']):>15} "
            f"{_prozent(m['verhaeltnis_prozent']):>12}"
        )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--jahr",
        type=int,
        default=datetime.now(BERLIN).year,
        help="Auswertungsjahr (Standard: aktuelles Jahr in Europe/Berlin)",
    )
    p.add_argument(
        "--bis",
        type=date.fromisoformat,
        help="Letzter Tag im Format JJJJ-MM-TT (Standard: heute bzw. Jahresende)",
    )
    p.add_argument(
        "--input",
        type=Path,
        help="Vorhandene Redispatch-CSV verwenden, nicht erneut herunterladen",
    )
    p.add_argument(
        "--bericht",
        type=Path,
        help="Zielpfad für den Markdown-Bericht (Standard: reports/redispatch_jahr_<Jahr>.md)",
    )
    p.add_argument(
        "--oeffnen",
        "--open",
        dest="oeffnen",
        action="store_true",
        help="Markdown-Bericht nach dem Erstellen in VS Code öffnen",
    )
    args = p.parse_args(argv)

    jahr = args.jahr
    if args.input:
        df = lade_csv(args.input)
        rohdatei = args.input.name
        abgerufen: datetime | None = None
        metadatei = args.input.with_suffix(".meta.json")
        if metadatei.exists():
            try:
                abgerufen = datetime.fromisoformat(
                    json.loads(metadatei.read_text(encoding="utf-8"))["abgerufen_am"]
                )
            except (KeyError, ValueError):
                pass
    else:
        df, abgerufen, ziel = hole_jahresdaten(jahr)
        rohdatei = ziel.name

    # Standardmäßig nur bis heute auswerten; für vergangene Jahre bis 31.12.
    heute_datum = abgerufen.date() if abgerufen else datetime.now(BERLIN).date()
    if args.bis:
        bis = args.bis
    elif jahr < heute_datum.year:
        bis = date(jahr, 12, 31)
    elif jahr == heute_datum.year:
        bis = heute_datum
    else:
        p.error("Das Auswertungsjahr liegt in der Zukunft.")
        return 2
    if not (date(jahr, 1, 1) <= bis <= date(jahr, 12, 31)):
        p.error("--bis muss im Umschlag des Auswertungsjahres liegen.")
    if heute_datum < date(jahr, 1, 1):
        p.error("Für dieses Jahr liegen noch keine Daten vor.")
        return 2

    auswertung = werte_jahr_aus(df, jahr, bis, abgerufen)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    ziel_json = RAW_DIR / f"auswertung_jahr_{jahr}.json"
    ziel_json.write_text(
        json.dumps(auswertung, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    if args.bericht:
        bericht_pfad = args.bericht.expanduser()
        if not bericht_pfad.is_absolute():
            bericht_pfad = Path.cwd() / bericht_pfad
    else:
        bericht_pfad = REPORT_DIR / f"redispatch_jahr_{jahr}.md"
    bericht_pfad.parent.mkdir(parents=True, exist_ok=True)

    monatsname = f"redispatch_jahr_{jahr}_monat.svg"
    kumname = f"redispatch_jahr_{jahr}_kumuliert.svg"
    (bericht_pfad.parent / monatsname).write_text(
        erzeuge_monats_svg(auswertung), encoding="utf-8"
    )
    (bericht_pfad.parent / kumname).write_text(
        erzeuge_kumuliert_svg(auswertung), encoding="utf-8"
    )
    bericht_pfad.write_text(
        erzeuge_markdown(auswertung, monatsname, kumname, rohdatei),
        encoding="utf-8",
    )

    drucke_text(auswertung)
    print()
    print(f"Markdown-Bericht: {bericht_pfad}")
    print(f"Grafiken: {bericht_pfad.parent / monatsname} und {bericht_pfad.parent / kumname}")
    if args.oeffnen:
        oeffne_markdown(bericht_pfad)
    return 0


if __name__ == "__main__":
    sys.exit(main())
