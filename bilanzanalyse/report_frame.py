"""Berichtsrahmen erkennen und relevante Seiten auswählen (ohne KI, regelbasiert).

Alle Seiten werden per Textsuche bewertet. Für die KI-Extraktion werden nur die
am höchsten bewerteten Abschlussseiten (plus Nachbarseiten) übertragen. Welche
Seiten mit welcher Begründung gewählt wurden, wird im Analysefall gespeichert.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from typing import Optional

from .models import MetaField, empty_meta

# Titel der Konzern-Abschlussbestandteile (IFRS-Konzern)
GROUP_TITLES = {
    "Bilanz": [
        r"konzernbilanz", r"konzern-bilanz", r"consolidated (statement of financial position|balance sheet)",
        r"bilanz des konzerns",
    ],
    "GuV": [
        r"konzern-?\s*gewinn-?\s*und\s*-?\s*verlustrechnung", r"konzern-guv",
        r"consolidated (income statement|statement of (profit or loss|income))",
        r"gewinn- und verlustrechnung des konzerns",
    ],
    "Kapitalflussrechnung": [
        r"konzern-?\s*kapitalflussrechnung", r"konzern-cashflow-?rechnung",
        r"consolidated (statement of cash ?flows|cash ?flow statement)", r"kapitalflussrechnung des konzerns",
    ],
}
# Zeilenbezeichnungen, die auf eine Abschlusstabelle hindeuten
ROW_HINTS = {
    "Bilanz": [r"kurzfristige vermögenswerte", r"langfristige vermögenswerte", r"aktiva insgesamt",
               r"summe aktiva", r"bilanzsumme", r"passiva insgesamt", r"summe passiva", r"eigenkapital",
               r"kurzfristige (schulden|verbindlichkeiten)", r"total assets", r"current assets", r"total equity"],
    "GuV": [r"umsatzerlöse", r"kosten der umgesetzten leistungen", r"umsatzkosten", r"bruttoergebnis",
            r"betriebliches ergebnis", r"ebit", r"ergebnis vor steuern", r"jahresüberschuss", r"revenue",
            r"materialaufwand", r"personalaufwand"],
    "Kapitalflussrechnung": [r"cashflow aus (laufender|betrieblicher)", r"mittelzufluss", r"investitionstätigkeit",
                             r"finanzierungstätigkeit", r"zahlungsmittel", r"operating activities", r"abschreibungen"],
}
# Hinweise auf einen HGB-Einzelabschluss
SINGLE_ENTITY_PATTERNS = [
    r"jahresabschluss\s+(\d{4}\s+)?der\s+[\w&.\- ]+(ag|se|kgaa|gmbh)",
    r"\bbilanz der [\w&.\- ]+(ag|se|kgaa|gmbh)\b",
    r"gewinn- und verlustrechnung der [\w&.\- ]+(ag|se|kgaa|gmbh)",
    r"nach den vorschriften des handelsgesetzbuch",
    r"§\s*2(42|64|66|75)\s*(abs\.\s*\d\s*)?hgb",
]


def _count(patterns: list[str], text: str) -> int:
    return sum(len(re.findall(p, text)) for p in patterns)


def _number_density(text: str) -> int:
    """Anzahl tabellentypischer Zahlen (ohne Jahreszahlen)."""
    tokens = re.findall(r"(?<![\w.,])[-\u2013\u2212(]?\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?\)?(?![\w])", text)
    return sum(1 for t in tokens if not re.fullmatch(r"(19|20)\d{2}", t.strip("()-\u2013\u2212")))


def _join_hyphenated(text: str) -> str:
    """Silbentrennung über Zeilenumbrüche entfernen ("KAPITALFLUSS-\nRECHNUNG")."""
    return re.sub(r"(\w)-\s*\n\s*(?=[a-zäöüß])", r"\1", text)


AUDIT_START = re.compile(r"bestätigungsvermerk\s+des\s+unabhängigen\s+abschlussprüfers", re.I)
AUDIT_END = re.compile(r"verantwortliche[rn]?\s+(wirtschafts|abschluss)prüfer", re.I)
AUDIT_MAX_PAGES = 14


def audit_pages(pages: list[str]) -> set[int]:
    """Seiten des Bestätigungsvermerks: nennen Titel und Teilbeträge des Abschlusses, sind aber keine Abschlusstabellen."""
    out: set[int] = set()
    for i, text in enumerate(pages, start=1):
        if i in out or not AUDIT_START.search("\n".join(text.splitlines()[:6])) or _number_density(text) > 40:
            continue
        for p in range(i, min(i + AUDIT_MAX_PAGES, len(pages)) + 1):
            out.add(p)
            if AUDIT_END.search(pages[p - 1]):
                break
    return out


def score_pages(pages: list[str]) -> list[dict]:
    """Bewertung jeder Seite für jeden Abschlussbestandteil."""
    results = []
    audit = audit_pages(pages)
    for i, text in enumerate(pages):
        if i + 1 in audit:
            continue
        low = _join_hyphenated(text.lower())
        head = "\n".join(low.splitlines()[:25])
        density = _number_density(text)
        single = _count(SINGLE_ENTITY_PATTERNS, head)
        for stmt in GROUP_TITLES:
            title_hits = _count(GROUP_TITLES[stmt], head)
            row_hits = sum(1 for p in ROW_HINTS[stmt] if re.search(p, low))
            if title_hits == 0 and row_hits < 3:
                continue
            # Inhaltsverzeichnisse enthalten Titel, aber kaum Zahlenreihen
            score = title_hits * 6 + row_hits * 2 + min(density, 60) / 6
            if density < 15:
                score -= 8
            if single:
                score -= 12  # Einzelabschluss nicht mit Konzern vermischen
            if score > 6:
                results.append({"pdf_page": i + 1, "statement": stmt, "score": round(score, 1),
                                "title_hit": title_hits > 0, "single_entity_hint": single > 0})
    return results


def select_pages(pages: list[str], per_statement: int = 3, max_pages: int = 14) -> tuple[list[int], list[dict]]:
    """Beste Seiten je Abschlussbestandteil plus jeweils die Folgeseite (Tabellen gehen oft weiter)."""
    scored = score_pages(pages)
    chosen: dict[int, str] = {}
    info: list[dict] = []
    ranked = {stmt: sorted((r for r in scored if r["statement"] == stmt), key=lambda r: -r["score"])[:per_statement]
              for stmt in GROUP_TITLES}
    for rank in range(per_statement):  # reihum, damit die Kapitalflussrechnung nicht am Seitenlimit scheitert
        for stmt in GROUP_TITLES:
            if rank >= len(ranked[stmt]):
                continue
            r = ranked[stmt][rank]
            for p in (r["pdf_page"], r["pdf_page"] + 1):
                if 1 <= p <= len(pages) and p not in chosen and len(chosen) < max_pages:
                    chosen[p] = stmt if p == r["pdf_page"] else f"{stmt} (Folgeseite)"
            info.append(r)
    selected = sorted(chosen)
    for p in selected:
        if not any(r["pdf_page"] == p for r in info):
            info.append({"pdf_page": p, "statement": chosen[p], "score": None, "title_hit": False,
                         "single_entity_hint": False})
    info.sort(key=lambda r: r["pdf_page"])
    return selected, info


# --------------------------------------------------------------------------
# Berichtsrahmen
# --------------------------------------------------------------------------
LEGAL_FORM = r"(?:AG\s*&\s*Co\.\s*KGaA|SE\s*&\s*Co\.\s*KGaA|KGaA|SE|AG|GmbH\s*&\s*Co\.\s*KG|GmbH)"
COMPANY_RE = re.compile(r"\b([A-ZÄÖÜ][\w\-.]*(?:\s+[A-ZÄÖÜ][\w\-.]*){0,3})\s+" + LEGAL_FORM + r"\b")


def detect_frame(pages: list[str], selected: list[int]) -> dict[str, MetaField]:
    meta = empty_meta()
    full = "\n".join(pages)
    low = full.lower()
    sel_text = "\n".join(pages[p - 1] for p in selected) if selected else full[:200000]
    sel_low = sel_text.lower()

    # Standard: IFRS-Hinweise werden gegen ausdrückliche HGB-Einzelabschluss-Hinweise abgewogen.
    ifrs = len(re.findall(r"\bifrs\b|international financial reporting standards", low))
    hgb_315e = len(re.findall(r"§\s*315e", low))
    hgb_any = len(re.findall(r"\bhgb\b|handelsgesetzbuch", low))
    hgb_single = _count(SINGLE_ENTITY_PATTERNS, low)
    group_titles = sum(_count(v, low) for v in GROUP_TITLES.values())

    std = meta["standard"]
    std.source = "Heuristik (Textsuche)"
    if ifrs >= 5 and (ifrs >= hgb_single * 2 or hgb_315e):
        std.value = "IFRS"
        std.uncertain = ifrs < 15
        std.note = f"{ifrs} IFRS-Erwähnungen, {hgb_any} HGB-Erwähnungen (u. a. § 315e: {hgb_315e})."
        if hgb_single:
            std.note += " Der Bericht enthält zusätzlich Hinweise auf einen HGB-Einzelabschluss; diese Teile werden nicht verwendet."
    elif hgb_single >= 2 and ifrs < 5:
        std.value = "HGB"
        std.uncertain = False
        std.note = "Ausdrückliche HGB-Jahresabschluss-Hinweise, kaum IFRS-Erwähnungen. HGB wird in dieser Version nicht unterstützt."
    else:
        std.value = None
        std.note = f"Nicht eindeutig ({ifrs} IFRS-, {hgb_any} HGB-Erwähnungen)."

    st = meta["statement_type"]
    st.source = "Heuristik (Textsuche)"
    if group_titles >= 2 and (std.value == "IFRS" or group_titles > hgb_single):
        st.value = "Konzernabschluss"
        st.uncertain = group_titles < 4
        st.note = f"{group_titles} Titel von Konzern-Abschlussbestandteilen gefunden."
    elif hgb_single >= 2:
        st.value = "Einzelabschluss"
        st.uncertain = False
        st.note = "Titel wie 'Bilanz der … AG' / 'Jahresabschluss der …' gefunden."
    else:
        st.note = "Keine eindeutigen Abschlusstitel gefunden."

    # Unternehmen: häufigster Name mit Rechtsformzusatz in den ersten Seiten und Abschlussseiten
    name_text = "\n".join(pages[:6]) + "\n" + sel_text
    names = Counter(m.group(0).strip() for m in COMPANY_RE.finditer(name_text))
    comp = meta["company"]
    comp.source = "Heuristik (Textsuche)"
    if names:
        best, cnt = names.most_common(1)[0]
        comp.value = re.sub(r"\s+", " ", best)
        comp.uncertain = True
        comp.note = f"Häufigste Firmenbezeichnung mit Rechtsform ({cnt}×). Bitte prüfen."

    # Geschäftsjahr / Vergleichsjahre aus Spaltenköpfen der Abschlussseiten
    this_year = datetime.now().year
    if selected:
        year_src = sel_text
        fy_source = "Heuristik (Spaltenköpfe der Abschlussseiten)"
    else:  # ohne Abschlussseiten nur ausdrückliche Stichtags-/Geschäftsjahresangaben
        year_src = "\n".join(re.findall(r"(?:31\.\s?12\.\s?|31\. dezember |geschäftsjahr |fiscal year )20\d{2}", low))
        fy_source = "Heuristik (Stichtags-/Geschäftsjahresangaben)"
    years = Counter(int(y) for y in re.findall(r"(?:31\.12\.|\b)(20\d{2})\b", year_src) if int(y) <= this_year)
    fy = meta["fiscal_year"]
    fy.source = fy_source
    if years:
        top = years.most_common(1)[0][1]
        frequent = [y for y, c in years.items() if c >= max(2, top * 0.3)]
        if frequent:
            latest = max(frequent)
            fy.value = str(latest)
            fy.uncertain = True
            fy.note = "Jüngstes häufig genanntes Jahr auf den Abschlussseiten."
            comps = sorted({y for y in frequent if latest - 3 <= y < latest}, reverse=True)
            cy = meta["comparison_years"]
            cy.source = fy.source
            if comps:
                cy.value = ", ".join(str(y) for y in comps[:1])
                cy.uncertain = True
                cy.note = "Vorjahresspalte vermutet; endgültig durch die Extraktion bestimmt."

    # Währung und Einheit
    unit_patterns = {
        ("Mio.", "EUR"): r"(in\s+)?mio\.?\s*(euro|eur|€)|millionen\s+euro|€\s*m(io)?\b|eur\s*m(io|illion)",
        ("Tsd.", "EUR"): r"(in\s+)?(tsd\.?|tausend)\s*(euro|eur|€)|\bteur\b|t€",
        ("Mrd.", "EUR"): r"(in\s+)?mrd\.?\s*(euro|eur|€)",
        ("Mio.", "USD"): r"(in\s+)?(mio\.?|millions? of)\s*(usd|us-dollar|\$)|\$\s*million",
        ("EUR", "EUR"): r"\bin\s+(euro|eur|€)\b",
    }
    hits = {k: len(re.findall(p, sel_low)) for k, p in unit_patterns.items()}
    best = max(hits, key=hits.get)
    cur, unit = meta["currency"], meta["unit"]
    cur.source = unit.source = "Heuristik (Abschlussseiten)"
    if hits[best] > 0:
        unit_value, currency_value = best
        cur.value = currency_value
        unit.value = "Einheiten" if unit_value == "EUR" else unit_value
        others = [k for k, v in hits.items() if v and k != best]
        cur.uncertain = unit.uncertain = bool(others)
        unit.note = f"{hits[best]} Treffer auf den Abschlussseiten." + (
            f" Weitere Einheiten gefunden: {', '.join(' '.join(o) for o in others)}." if others else "")

    # GuV-Verfahren
    pl = meta["pl_method"]
    pl.source = "Heuristik (GuV-Seiten)"
    ukv = len(re.findall(r"kosten der umgesetzten leistungen|umsatzkosten|herstellungskosten der zur erzielung|cost of sales", sel_low))
    gkv = len(re.findall(r"materialaufwand|bestandsveränderung|andere aktivierte eigenleistungen", sel_low))
    if ukv and not gkv:
        pl.value, pl.uncertain = "Umsatzkostenverfahren", False
        pl.note = "GuV enthält Umsatzkosten-Zeile, keine Materialaufwands-Zeile."
    elif gkv and not ukv:
        pl.value, pl.uncertain = "Gesamtkostenverfahren", False
        pl.note = "GuV enthält Materialaufwand/Bestandsveränderungen, keine Umsatzkosten-Zeile."
    elif ukv or gkv:
        pl.value = "Umsatzkostenverfahren" if ukv > gkv else "Gesamtkostenverfahren"
        pl.uncertain = True
        pl.note = f"Gemischte Hinweise (Umsatzkosten {ukv}×, Materialaufwand/Bestandsveränderung {gkv}×)."
    else:
        pl.note = "Auf den ausgewählten Seiten nicht erkennbar."
    return meta


def is_supported(meta: dict[str, MetaField]) -> tuple[bool, Optional[str]]:
    std = meta["standard"].value
    st = meta["statement_type"].value
    if std == "HGB" or st == "Einzelabschluss":
        return False, ("Das Dokument wurde als HGB-/Einzelabschluss erkannt. Diese Version unterstützt nur "
                       "IFRS-Konzernabschlüsse. Falls die Erkennung falsch ist, korrigieren Sie den Berichtsrahmen.")
    return True, None
