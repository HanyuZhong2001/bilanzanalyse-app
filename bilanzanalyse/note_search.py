"""Gezielte Suche im Konzernanhang nach Themen (regelbasiert, ohne KI).

Je Thema werden alle Berichtsseiten bewertet. Die besten Seiten gehen in einen eigenen, kleinen KI-Aufruf; Seiten dürfen
in mehreren Aufrufen vorkommen (z. B. die Kapitalflussrechnung für die Abschreibungen). Dieselbe Bewertung liefert für
fehlende Angaben Seitenhinweise aus der tatsächlich hochgeladenen Datei.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .report_frame import _count, _join_hyphenated, _number_density, audit_pages, score_pages, SINGLE_ENTITY_PATTERNS

PAGES_PER_CALL = 6
MIN_SCORE = 8.0


@dataclass(frozen=True)
class Topic:
    key: str
    label: str
    where: str                                  # Suchhilfe für den Menschen (Note/Tabelle)
    fields: tuple[str, ...]
    patterns: tuple[tuple[str, int], ...]
    statements: tuple[str, ...] = ()            # Haupttabellen, die zusätzlich mitgeschickt werden


TOPICS: list[Topic] = [
    Topic("ergebnis", "Aufwendungen, Abschreibungen, Finanzergebnis",
          "Konzernkapitalflussrechnung sowie Anhangangaben zu Kostenarten, sonstigen betrieblichen Erträgen/Aufwendungen "
          "und Finanzergebnis",
          ("zinsaufwand", "abschreibungen_netto", "abschreibungen_brutto", "wertaufholungen_brutto", "materialaufwand",
           "personalaufwand", "planmaessige_afa", "wertminderungen_av", "wertaufholungen_av", "wertminderung_vorraete",
           "wertminderung_ford_netto", "ertrag_aufloesung_rst", "ertrag_anlagenabgang", "ertrag_einmalig",
           "aufwand_einmalig", "ergebnis_hyperinflation"),
          ((r"abschreibungen|depreciation", 2), (r"kostenarten|aufwand nach arten|expenses by nature", 4),
           (r"zinsaufwand|zinsaufwendungen|interest expense", 4), (r"sonstige betriebliche erträge|other operating income", 3),
           (r"auflösung von", 2), (r"abgang von|anlagenabg", 2), (r"wertminderung|impairment", 1),
           (r"wertaufholung|zuschreibung|reversal", 3), (r"personalaufwand|materialaufwand", 2),
           (r"finanzergebnis|finanzaufwendungen", 2), (r"ebitda", 1), (r"hyperinflation|ias 29", 1)),
          ("Kapitalflussrechnung",)),
    Topic("immaterielle", "Goodwill und immaterielle Vermögenswerte",
          "Anhangangabe „Immaterielle Vermögenswerte“ bzw. „Geschäfts- oder Firmenwerte“: Tabelle mit den Buchwerten zum "
          "Stichtag, Spalte oder Zeile „Geschäfts- oder Firmenwerte“",
          ("goodwill", "immat_vw_gesamt", "sonst_immat_vw"),
          ((r"geschäfts-\s*(oder|und)\s*firmenwert|goodwill", 3), (r"immaterielle\s+vermögenswerte|intangible assets", 2),
           (r"kumulierte (abschreibungen|wertminderung)", 3), (r"buchwerte?\s*(am\s*)?31\.|stand (am )?31\.|31\.12\.20\d\d", 1),
           (r"anschaffungs- (oder|und|bzw\.) herstellungskosten|anschaffungskosten", 1)),
          ("Bilanz",)),
    Topic("instrumente", "Buchwerte und beizulegende Zeitwerte der Finanzinstrumente",
          "Anhangangabe „Finanzinstrumente“ (IFRS 7): Tabelle „Buchwerte und beizulegende Zeitwerte“ bzw. „Zusätzliche "
          "Angaben zu Finanzinstrumenten“ – je Jahr oft eine eigene Tabelle",
          ("finverb_lang_buchwert", "finverb_lang_zeitwert", "finverb_kurz_buchwert", "finverb_kurz_zeitwert",
           "finverm_ac_buchwert", "finverm_ac_zeitwert"),
          ((r"beizulegende[rnm]? zeitwert|fair value", 2), (r"buchwert|carrying amount", 2),
           (r"fortge-?\s*führte[nr]?\s+anschaf-?\s*fungskosten|amortized cost", 3),
           (r"anleihe|eurobond|schuldschein|commercial paper", 1),
           (r"finanzielle (verbindlichkeiten|vermögenswerte)", 2),
           (r"zeitwert-?hierarchie|fair-?value-?hierarchie|stufe [123]", 1), (r"wertpapiere", 1))),
    Topic("dividende", "Dividende und Aktien",
          "Gewinnverwendungsvorschlag bzw. Anhangangabe „Eigenkapital/Dividenden“",
          ("dividendensumme", "dividende_je_aktie", "aktienanzahl_mio", "dividende_je_vorzugsaktie",
           "aktienanzahl_vorzug_mio"),
          ((r"dividende|dividend", 2), (r"gewinnverwendung|bilanzgewinn", 3), (r"je (stamm|vorzugs)?-?aktie", 2),
           (r"eigene aktien|treasury shares", 2), (r"dividendenberechtigt", 4), (r"vorgeschlagen|vorschlag|vorzuschlagen", 2),
           (r"grundkapital", 1))),
]
TOPIC_BY_FIELD = {f: t for t in TOPICS for f in t.fields}


def rank_pages(pages: list[str], topic: Topic) -> list[tuple[int, float]]:
    """(PDF-Seite, Punktzahl), beste zuerst. Lagebericht und Einzelabschluss werden abgewertet."""
    if topic.key != "dividende":
        main = [r["pdf_page"] for r in score_pages(pages) if r["title_hit"]]
        start = min(main) if main else 1
    else:
        start = 1   # Vorschläge stehen auch außerhalb des Konzernanhangs
    out = []
    audit = audit_pages(pages)
    for i, text in enumerate(pages, start=1):
        if i in audit:
            continue
        low = _join_hyphenated(text.lower())
        density = _number_density(text)
        if density < 12:
            continue
        hits = [min(len(re.findall(p, low)), 3) * w for p, w in topic.patterns]
        if sum(1 for h in hits if h) < 2:
            continue
        score = sum(hits) + min(density, 80) / 8 - (8 if i < start else 0)
        if topic.key != "dividende" and _count(SINGLE_ENTITY_PATTERNS, "\n".join(low.splitlines()[:25])):
            score -= 12
        if score >= MIN_SCORE:
            out.append((i, round(score, 1)))
    return sorted(out, key=lambda x: (-x[1], x[0]))


def main_pages(pages: list[str], topic: Topic) -> list[int]:
    """Beste Seite je zusätzlich benötigter Haupttabelle."""
    out = []
    scored = score_pages(pages)
    for stmt in topic.statements:
        cands = [r for r in scored if r["statement"] == stmt]
        if cands:
            out.append(max(cands, key=lambda r: r["score"])["pdf_page"])
    return out


def topic_pages(pages: list[str], topic: Topic, limit: int = PAGES_PER_CALL, skip: tuple[int, ...] = ()) -> list[int]:
    """Seiten eines Themenaufrufs: Haupttabelle + beste Anhangseiten; `skip` nur bei der Nachsuche."""
    chosen = [p for p in main_pages(pages, topic) if p not in skip]
    for p, _ in rank_pages(pages, topic):
        if len(chosen) >= limit:
            break
        if p not in chosen and p not in skip:
            chosen.append(p)
    return sorted(chosen)


def search_hint(field_id: str, ranked: list[int] | None = None, printed=None) -> str:
    """Suchhilfe für eine fehlende Angabe; Seiten nur, wenn sie aus der hochgeladenen Datei stammen."""
    topic = TOPIC_BY_FIELD.get(field_id)
    if topic is None:
        return ""
    text = topic.where
    if ranked:
        def lab(p: int) -> str:
            g = printed(p) if printed else None
            return f"{p} (gedruckt {g})" if g and str(g) != str(p) else str(p)
        text += ". Vermutliche Fundstellen in dieser Datei: PDF-Seite " + ", ".join(lab(p) for p in ranked[:4])
    return text + "."


def search_hint_for(case, field_ids: tuple[str, ...]) -> str:
    """Suchhilfe aus dem Fall (mit Seiten der Datei), sonst die allgemeine Beschreibung ohne Seitenangabe."""
    for f in field_ids:
        text = (case.search_hints or {}).get(f) or search_hint(f)
        if text:
            return text
    return ""
