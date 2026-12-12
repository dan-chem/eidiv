"""Jahresstatistik für die Startseite: Einsätze nach Kategorie und Helferstunden.

Gezählt werden nur nicht stornierte Berichte. Helferstunden = Dauer x Anzahl Teilnehmer
(dieselbe Metrik wie ``gesamtstunden`` an Einsatz und Dienst).
"""
import math

from django.db.models import Count

from core.models import Einsatzstichwort

# Farben je Kategorie (Farbton wie die kat-*-Badges; mit validate_palette geprüft,
# "Sonstige" bewusst grau als neutrale Restklasse)
KATEGORIE_FARBEN = {
    Einsatzstichwort.KAT_BRAND: "#dc2626",
    Einsatzstichwort.KAT_THL: "#1d4ed8",
    Einsatzstichwort.KAT_ABC: "#f59e0b",
    Einsatzstichwort.KAT_INFO: "#38bdf8",
    Einsatzstichwort.KAT_SONST: "#475569",
}

# Geometrie des Ringdiagramms (viewBox 0 0 200 200)
_MITTE = 100.0
_RADIUS_AUSSEN = 96.0
_RADIUS_INNEN = 58.0


def _helferstunden(qs, teilnahme_relation):
    """Summe aus Dauer (h) x Teilnehmerzahl über alle Berichte des QuerySets."""
    summe = 0.0
    zeilen = qs.annotate(n=Count(teilnahme_relation)).values_list("start_dt", "ende_dt", "n")
    for start, ende, n in zeilen:
        if start and ende and ende > start:
            summe += (ende - start).total_seconds() / 3600.0 * n
    return round(summe, 1)


def _punkt(winkel, radius):
    # 0 Grad = oben, im Uhrzeigersinn
    return (
        _MITTE + radius * math.sin(winkel),
        _MITTE - radius * math.cos(winkel),
    )


def _segment_pfad(start, ende):
    """SVG-Pfad eines Ringsegments von Winkel start bis ende (Bogenmaß)."""
    if ende - start >= 2 * math.pi - 1e-9:
        # Vollkreis: zwei Halbbögen, sonst zeichnet SVG nichts
        r, ri = _RADIUS_AUSSEN, _RADIUS_INNEN
        return (
            f"M {_MITTE} {_MITTE - r:.3f} A {r} {r} 0 1 1 {_MITTE} {_MITTE + r:.3f} "
            f"A {r} {r} 0 1 1 {_MITTE} {_MITTE - r:.3f} Z "
            f"M {_MITTE} {_MITTE - ri:.3f} A {ri} {ri} 0 1 0 {_MITTE} {_MITTE + ri:.3f} "
            f"A {ri} {ri} 0 1 0 {_MITTE} {_MITTE - ri:.3f} Z"
        )
    gross = 1 if ende - start > math.pi else 0
    ax, ay = _punkt(start, _RADIUS_AUSSEN)
    bx, by = _punkt(ende, _RADIUS_AUSSEN)
    cx, cy = _punkt(ende, _RADIUS_INNEN)
    dx, dy = _punkt(start, _RADIUS_INNEN)
    return (
        f"M {ax:.3f} {ay:.3f} "
        f"A {_RADIUS_AUSSEN} {_RADIUS_AUSSEN} 0 {gross} 1 {bx:.3f} {by:.3f} "
        f"L {cx:.3f} {cy:.3f} "
        f"A {_RADIUS_INNEN} {_RADIUS_INNEN} 0 {gross} 0 {dx:.3f} {dy:.3f} Z"
    )


def einsaetze_nach_kategorie(einsaetze):
    """Liste je Kategorie (feste Reihenfolge) mit Anzahl, Anteil, Farbe und SVG-Pfad.

    Kategorien ohne Einsätze bleiben in der Liste (Anzahl 0, kein Pfad), damit die
    Legende immer gleich aussieht und eine Farbe immer dieselbe Kategorie bedeutet.
    """
    zaehler = {
        zeile["stichwort__kategorie"]: zeile["n"]
        for zeile in einsaetze.order_by().values("stichwort__kategorie").annotate(n=Count("id"))
    }
    gesamt = sum(zaehler.values())
    ergebnis = []
    winkel = 0.0
    for schluessel, bezeichnung in Einsatzstichwort.KATEGORIE_CHOICES:
        anzahl = zaehler.get(schluessel, 0)
        anteil = anzahl / gesamt if gesamt else 0.0
        eintrag = {
            "schluessel": schluessel,
            "bezeichnung": bezeichnung,
            "anzahl": anzahl,
            "prozent": round(anteil * 100),
            "farbe": KATEGORIE_FARBEN[schluessel],
            "pfad": "",
        }
        if anzahl:
            ende = winkel + anteil * 2 * math.pi
            eintrag["pfad"] = _segment_pfad(winkel, ende)
            winkel = ende
        ergebnis.append(eintrag)
    return ergebnis


def jahresstatistik(jahr):
    from dienst.models import Dienst
    from einsatz.models import Einsatz

    einsaetze = Einsatz.objects.nicht_storniert().filter(year=jahr)
    dienste = Dienst.objects.nicht_storniert().filter(year=jahr)
    jugend = dienste.filter(jugenddienst=True)

    return {
        "kategorien": einsaetze_nach_kategorie(einsaetze),
        "helferstunden_einsaetze": _helferstunden(einsaetze, "einsatzteilnahme"),
        "helferstunden_dienste": _helferstunden(dienste, "dienstteilnahme"),
        "helferstunden_jugend": _helferstunden(jugend, "dienstteilnahme"),
        "jugenddienst_count": jugend.count(),
    }
