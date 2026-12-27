"""Geführte Ergänzung fehlender Angaben (ohne Oberfläche, ohne KI).

Je Lücke: was fehlt, wo es im Bericht steht und – falls ableitbar – ein Vorschlag mit Rechenweg. Gespeichert wird nur, was
der Mensch auswählt; der Originalwert bleibt erhalten und die Fundstelle wird festgehalten.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .calc.inputs import Inputs
from .fields import FIELD_BY_ID
from .fmt import amount
from .models import AV_NOT_APPLICABLE, AnalysisCase, ExtractedValue
from .note_search import search_hint_for
from .numbers import DASHES
from .state import apply_correction, set_availability, value_for
from .workflow import FINANCE_FIELDS, RULE_FIELDS, Gap, confirm_values

OPT_AMOUNT = "Betrag steht im Bericht – eintragen"
OPT_ZERO = "Im Bericht steht „–“ oder 0 (kein Betrag)"
OPT_EQUAL = "Laut Bericht entspricht der Zeitwert dem Buchwert"
OPT_NONE = "Gibt es laut Bericht nicht"
OPT_LATER = "Noch nicht gefunden – offen lassen"

EXPLAIN = {
    "finanzergebnis": "Das Finanzergebnis steht in der Gewinn- und Verlustrechnung zwischen dem Betriebsergebnis (EBIT) und "
                      "dem Ergebnis vor Steuern. Die App braucht es für Topf B der Erfolgsspaltung.",
    "goodwill": "Der Geschäfts- oder Firmenwert zum 31.12. steht in der Bilanz oder im Anhang zu den immateriellen "
                "Vermögenswerten. Bitte den Konzernbetrag nehmen, nicht den einer einzelnen Einheit.",
    "abschreibungen_netto": "Die Abschreibungen des Jahres stehen meist in der Kapitalflussrechnung.",
    "dividende": "Gesucht ist die für das Geschäftsjahr vorgeschlagene Gesamtdividende in Mio. (oder Dividende je Aktie und "
                 "Anzahl der dividendenberechtigten Aktien).",
}
RESERVE_TEXT = ("Die App vergleicht Buchwert und beizulegenden Zeitwert; die Differenz ist die stille Reserve oder Last. Im "
                "Anhang steht dazu eine Tabelle „Buchwerte und beizulegende Zeitwerte der Finanzinstrumente“. ")
RESERVE_WHICH = {
    "reserve_verm_ac": "Gesucht sind finanzielle Vermögenswerte der Kategorie „zu fortgeführten Anschaffungskosten“, z. B. "
                       "Wertpapiere. Nennt die Tabelle für sie keinen Zeitwert, steht im Text darunter oft, dass er wegen "
                       "kurzer Laufzeit dem Buchwert entspricht.",
    "reserve_verb_lang": "Gesucht sind langfristige Anleihen und Bankschulden (ohne Leasing).",
    "reserve_verb_kurz": "Gesucht sind kurzfristige Anleihen und Bankschulden (ohne Leasing und Lieferantenverbindlichkeiten).",
}


@dataclass
class Suggestion:
    value: float
    text: str


def is_reserve(gap: Gap) -> bool:
    return gap.key.startswith("reserve_")


def explain(gap: Gap) -> str:
    if is_reserve(gap):
        return RESERVE_TEXT + RESERVE_WHICH.get(gap.key, "")
    if gap.key in EXPLAIN:
        return EXPLAIN[gap.key]
    f = FIELD_BY_ID.get(gap.key)
    return f.description if f else ""


def where(case: AnalysisCase, gap: Gap) -> str:
    return search_hint_for(case, gap.fields)


def open_fields(case: AnalysisCase, gap: Gap, year: int) -> list[str]:
    """Felder, die für dieses Jahr einzugeben sind."""
    gross = case.get("abschreibungen_brutto", year)
    if gap.key == "abschreibungen_netto" and gross is not None and gross.effective_value is not None:
        return ["wertaufholungen_brutto"]        # netto = brutto − Zuschreibungen (feste Ableitung)
    inp = Inputs(case)
    return [f for f in gap.fields if inp.get(f, year).value is None]


def options(gap: Gap) -> list[str]:
    if is_reserve(gap):
        return [OPT_AMOUNT, OPT_ZERO, OPT_EQUAL, OPT_NONE, OPT_LATER]
    if gap.key == "goodwill" or gap.key in RULE_FIELDS or not gap.affected:
        return [OPT_AMOUNT, OPT_ZERO, OPT_NONE, OPT_LATER]
    return [OPT_AMOUNT, OPT_ZERO, OPT_LATER]


def _dash(v: Optional[ExtractedValue]) -> bool:
    text = (v.value_as_printed or "").strip() if v else ""
    return bool(text) and all(c in DASHES + "-" for c in text)


def suggest(case: AnalysisCase, gap: Gap, year: int) -> Optional[Suggestion]:
    """Vorschlag nur aus dem Bericht selbst: gedruckter Strich bzw. Differenz zweier vorhandener GuV-Zeilen."""
    fields = open_fields(case, gap, year)
    dash = bool(fields) and all(_dash(case.get(f, year)) for f in fields)
    inp = Inputs(case)
    if gap.key in FINANCE_FIELDS and gap.key == "finanzergebnis":
        ebt, ebit = inp.get("ergebnis_vor_steuern", year).value, inp.get("betriebsergebnis", year).value
        if ebt is None or ebit is None:
            return Suggestion(0.0, "Im Bericht ist „—“ gedruckt, also kein Betrag (0).") if dash else None
        diff = round(ebt - ebit, 6)
        calc = f"Ergebnis vor Steuern {amount(ebt)} − Betriebsergebnis {amount(ebit)} = {amount(diff)}"
        if dash and abs(diff) > 1:
            return None                          # Strich und Rechnung widersprechen sich: kein Vorschlag
        return Suggestion(0.0 if dash else diff, f"Im Bericht ist „—“ gedruckt. Gegenprobe: {calc}." if dash
                          else f"Rechnerisch: {calc}. Bitte mit der Zeile „Finanzergebnis“ vergleichen.")
    return Suggestion(0.0, "Im Bericht ist „—“ gedruckt, also kein Betrag (0).") if dash else None


def default_ref(case: AnalysisCase, gap: Gap) -> str:
    for y in gap.years:
        for f in gap.fields:
            v = case.get(f, y)
            if v is not None and v.pdf_page:
                return f"PDF-S. {v.pdf_page}"
    return ""


def save(case: AnalysisCase, gap: Gap, answers: dict[int, tuple[str, dict[str, Optional[float]]]], ref: str,
         name: str = "") -> list[str]:
    """Antworten übernehmen. Rückgabe: Hinweise zu fehlenden Eingaben; dann wurde nichts gespeichert."""
    ref, problems = ref.strip(), []
    todo = {y: a for y, a in answers.items() if a[0] != OPT_LATER}
    if not todo:
        return ["Es wurde noch nichts ausgewählt. Bitte einen Betrag eintragen oder eine andere Antwort wählen."]
    if not ref:
        problems.append("Bitte die Seite im Bericht angeben (z. B. „PDF-S. 256“).")
    for y, (opt, vals) in todo.items():
        given = [f for f, x in vals.items() if x is not None]
        need = open_fields(case, gap, y)
        if opt == OPT_AMOUNT and (not given or (gap.key != "dividende" and set(need) - set(given))):
            names = ", ".join(FIELD_BY_ID[f].name for f in need if f not in given)
            problems.append(f"{y}: Bitte den Betrag eintragen" + (f" ({names})." if gap.key != "dividende" else "."))
    if problems:
        return problems
    done: list[ExtractedValue] = []
    for y, (opt, vals) in todo.items():
        fields = open_fields(case, gap, y)
        if opt == OPT_AMOUNT:
            values = {f: x for f, x in vals.items() if x is not None}
            reason = "manuell aus dem Bericht ergänzt"
        elif opt == OPT_ZERO:
            values = {f: 0.0 for f in (fields[:1] if gap.key == "dividende" else fields)}
            reason = "im Bericht „–“ bzw. 0 ausgewiesen"
        elif opt == OPT_EQUAL:
            known = [x for x in (Inputs(case).get(f, y).value for f in gap.fields) if x is not None]
            values = {f: known[0] for f in fields} if known else {}
            reason = "laut Bericht entspricht der beizulegende Zeitwert dem Buchwert"
        else:
            values, reason = {}, "laut Bericht nicht vorhanden"
        for f in (values or fields):
            v = value_for(case, f, y)
            v.correction_ref = ref
            if values:
                apply_correction(case, v, float(values[f]), reason)
            else:
                set_availability(case, v, AV_NOT_APPLICABLE, reason)
            done.append(v)
    if name.strip():
        confirm_values(case, done, name)         # ohne Namen bleibt die Eingabe ungeprüft
    return []
