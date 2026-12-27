"""Pfeil, Farbe und ein Satz in Alltagssprache je Kennzahl (Konzeption Kap. 3.3).

Feste Textbausteine, die nur mit den Werten des hochgeladenen Berichts gefüllt werden (kein Sprachmodell).
Die Formulierungen sind ein ENTWURF und werden vom Team überarbeitet; Platzhalter:
{kennzahl} {unternehmen} {jahr_t} {jahr_t1} {wert_t} {wert_t1} {branche_wert}.
Die Farbe richtet sich nur nach der Arbeitshypothese (grün = verbessert bzw. besser als die Branche, rot = das
Gegenteil, ohne Farbe = keine eindeutige Hypothese/kein Vergleich). Keine Schwellen, kein Kreditvotum.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .calc.ratios import METRIC_BY_ID
from .fmt import growth_text, metric_value, ref_value

TEXT_STATUS = "Entwurf – Formulierungen werden vom Team geprüft"

GREEN, RED, GREY = "#1b7f3b", "#b00020", "#8a94a6"

T_BETTER = "verbessert"
T_WORSE = "verschlechtert"
T_SAME = "unverändert"
T_NEUTRAL = "ohne Hypothese"
T_NONE = "keine Aussage"

# Je Kennzahl: Bedeutung und Satzbausteine für den Zeit- und Branchenvergleich
TEMPLATES: dict[str, dict[str, str]] = {
    "eigenkapitalquote_bereinigt": {
        "bedeutung": "Anteil des eigenen Geldes am gesamten Kapital.",
        T_BETTER: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gestiegen. Das Unternehmen finanziert sich stärker "
                  "mit eigenem Geld – für Kreditgeber günstig.",
        T_WORSE: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gesunken. Das Unternehmen finanziert sich stärker mit "
                 "fremdem Geld – für Kreditgeber ungünstiger.",
        "branche_besser": "Mit {wert_t} liegt sie über dem Branchenwert von {branche_wert}.",
        "branche_schlechter": "Mit {wert_t} liegt sie unter dem Branchenwert von {branche_wert}.",
    },
    "liquiditaet_2_formelblatt": {
        "bedeutung": "Wie gut kurzfristige Schulden mit schnell verfügbarem Geld und Forderungen gedeckt sind.",
        T_BETTER: "Der {kennzahl} ist von {wert_t1} auf {wert_t} gestiegen. Kurzfristige Schulden sind besser durch "
                  "Geld und Forderungen gedeckt.",
        T_WORSE: "Der {kennzahl} ist von {wert_t1} auf {wert_t} gesunken. Kurzfristige Schulden sind schlechter durch "
                 "Geld und Forderungen gedeckt.",
        "branche_besser": "Mit {wert_t} liegt er über dem Branchenwert von {branche_wert}.",
        "branche_schlechter": "Mit {wert_t} liegt er unter dem Branchenwert von {branche_wert}.",
    },
    "schuldentilgungsfaehigkeit": {
        "bedeutung": "Welcher Teil der Nettoschulden aus dem Jahresüberschuss vor Abschreibungen getilgt werden könnte.",
        T_BETTER: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gestiegen. Das Unternehmen könnte seine Schulden "
                  "schneller aus eigener Kraft zurückzahlen.",
        T_WORSE: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gesunken. Das Unternehmen bräuchte länger, um seine "
                 "Schulden aus eigener Kraft zurückzuzahlen.",
        "branche_besser": "Mit {wert_t} liegt sie über dem Branchenwert von {branche_wert}.",
        "branche_schlechter": "Mit {wert_t} liegt sie unter dem Branchenwert von {branche_wert}.",
    },
    "kundenziel": {
        "bedeutung": "Offene Kundenforderungen am Jahresende im Verhältnis zum Umsatz.",
        T_BETTER: "Das {kennzahl} ist von {wert_t1} auf {wert_t} gesunken. Kunden bezahlen im Verhältnis zum Umsatz "
                  "schneller – weniger Geld ist in Forderungen gebunden.",
        T_WORSE: "Das {kennzahl} ist von {wert_t1} auf {wert_t} gestiegen. Mehr Geld ist in offenen Kundenforderungen "
                 "gebunden.",
        "branche_besser": "Mit {wert_t} liegt es unter dem Branchenwert von {branche_wert}.",
        "branche_schlechter": "Mit {wert_t} liegt es über dem Branchenwert von {branche_wert}.",
    },
    "anlagedeckung": {
        "bedeutung": "Ob das langfristig gebundene Vermögen durch langfristiges Kapital finanziert ist.",
        T_BETTER: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gestiegen. Langfristiges Vermögen ist solider mit "
                  "langfristigem Kapital finanziert.",
        T_WORSE: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gesunken. Langfristiges Vermögen ist weniger mit "
                 "langfristigem Kapital finanziert.",
        "branche_besser": "Mit {wert_t} liegt sie über dem Branchenwert von {branche_wert}.",
        "branche_schlechter": "Mit {wert_t} liegt sie unter dem Branchenwert von {branche_wert}.",
    },
    "umsatzveraenderung": {   # Sätze bildet `_growth_sentence` (Wachstum/Rückgang in %)
        "bedeutung": "Wie stark der Umsatz gegenüber dem Vorjahr gewachsen oder gesunken ist.",
        "branche_besser": "In der Branche waren es {branche_wert}; das Unternehmen entwickelt sich besser.",
        "branche_schlechter": "In der Branche waren es {branche_wert}; das Unternehmen entwickelt sich schlechter.",
    },
    "zinsaufwandsquote": {
        "bedeutung": "Welcher Teil des Umsatzes für Zinsen ausgegeben wird.",
        T_BETTER: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gesunken. Zinsen belasten den Umsatz weniger.",
        T_WORSE: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gestiegen. Zinsen belasten den Umsatz stärker.",
        "branche_besser": "Mit {wert_t} liegt sie unter dem Branchenwert von {branche_wert}.",
        "branche_schlechter": "Mit {wert_t} liegt sie über dem Branchenwert von {branche_wert}.",
    },
    "gesamtkapitalrentabilitaet": {
        "bedeutung": "Wie viel Gewinn und Zinsen das gesamte eingesetzte Kapital erwirtschaftet.",
        T_BETTER: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gestiegen. Das eingesetzte Kapital arbeitet "
                  "ertragreicher.",
        T_WORSE: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gesunken. Das eingesetzte Kapital arbeitet weniger "
                 "ertragreich.",
        "branche_besser": "Mit {wert_t} liegt sie über dem Branchenwert von {branche_wert}.",
        "branche_schlechter": "Mit {wert_t} liegt sie unter dem Branchenwert von {branche_wert}.",
    },
    "umsatzrentabilitaet_vereinfacht": {
        "bedeutung": "Wie viel Gewinn vor Steuern von jedem Euro Umsatz bleibt.",
        T_BETTER: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gestiegen. Von jedem Euro Umsatz bleibt mehr Gewinn.",
        T_WORSE: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gesunken. Von jedem Euro Umsatz bleibt weniger Gewinn.",
        "branche_besser": "Mit {wert_t} liegt sie über dem Branchenwert von {branche_wert}.",
        "branche_schlechter": "Mit {wert_t} liegt sie unter dem Branchenwert von {branche_wert}.",
    },
    "umsatzrentabilitaet_bereinigt": {
        "bedeutung": "Wie viel ordentlicher Betriebserfolg (ohne Sondereffekte) von jedem Euro Umsatz bleibt.",
        T_BETTER: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gestiegen. Das normale Geschäft ist ertragreicher "
                  "geworden.",
        T_WORSE: "Die {kennzahl} ist von {wert_t1} auf {wert_t} gesunken. Das normale Geschäft ist weniger ertragreich "
                 "geworden.",
    },
    "roi": {
        "bedeutung": "Wie viel ordentlicher Betriebserfolg mit dem gesamten Kapital erwirtschaftet wird.",
        T_BETTER: "Der {kennzahl} ist von {wert_t1} auf {wert_t} gestiegen. Das Kapital wird im normalen Geschäft "
                  "ertragreicher eingesetzt.",
        T_WORSE: "Der {kennzahl} ist von {wert_t1} auf {wert_t} gesunken. Das Kapital wird im normalen Geschäft weniger "
                 "ertragreich eingesetzt.",
    },
}
# Bezeichnung im Satz (nach Artikel) und Kurzname ohne Kennungscode
SENTENCE_NAMES = {
    "eigenkapitalquote_bereinigt": "bereinigte Eigenkapitalquote",
    "kundenziel": "Kundenziel",
    "umsatzrentabilitaet_vereinfacht": "vereinfachte Umsatzrentabilität",
    "umsatzrentabilitaet_bereinigt": "bereinigte Umsatzrentabilität",
}
LIMITED_SENTENCE = " Der Vergleich ist nur eingeschränkt aussagekräftig, weil die Bundesbank anders abgrenzt."
DEFAULT_SENTENCES = {
    T_SAME: "Die Kennzahl „{kennzahl}“ ist mit {wert_t} gegenüber dem Vorjahr unverändert.",
    T_NEUTRAL: "Die Kennzahl „{kennzahl}“ hat sich von {wert_t1} auf {wert_t} verändert; eine Richtung „besser/schlechter“ "
               "ist hier nicht festgelegt.",
    T_NONE: "Für die Kennzahl „{kennzahl}“ ist kein Vergleich mit dem Vorjahr möglich (Wert fehlt oder ist nicht vergleichbar).",
}


@dataclass
class LayView:
    tendency: str            # verbessert / verschlechtert / unverändert / ohne Hypothese / keine Aussage
    arrow: str               # ↑ ↓ → oder –
    color: str
    sentence: str
    meaning: str
    branch_judgement: Optional[str] = None
    branch_color: str = GREY


def sentence_name(metric_id: str) -> str:
    return SENTENCE_NAMES.get(metric_id, METRIC_BY_ID[metric_id].name)


def _growth_sentence(cur, prev) -> str:
    """„Der Umsatz ist um 10,5 % gestiegen (Vorjahr: −4,8 %).“ – fester Text aus den beiden Wachstumsraten."""
    if cur is None or not cur.available:
        return ""
    g = cur.value - 1
    head = ("Der Umsatz ist gegenüber dem Vorjahr unverändert" if round(g * 100, 1) == 0 else
            f"Der Umsatz ist um {growth_text(1 + abs(g)).lstrip('+')} {'gestiegen' if g > 0 else 'gesunken'}")
    if prev is None or not prev.available:
        return head + ". Eine Vergleichsrate für das Vorjahr fehlt."
    head += f" (Vorjahr: {growth_text(prev.value)})."
    d = cur.value - prev.value
    if abs(d) < 1e-12:
        return head
    if d > 0:
        return head + (" Er wächst stärker als im Vorjahr." if g > 0 and prev.value > 1 else
                       " Er wächst wieder." if g > 0 else " Der Rückgang ist kleiner als im Vorjahr.")
    return head + (" Er wächst schwächer als im Vorjahr." if g > 0 else
                   " Nach Wachstum im Vorjahr schrumpft er." if prev.value > 1 else
                   " Der Rückgang ist größer als im Vorjahr.")


def tendency_key(cur, prev, hypothesis: str) -> str:
    if cur is None or prev is None or not cur.available or not prev.available or not cur.interpretable \
            or not prev.interpretable or cur.variant != prev.variant:
        return T_NONE
    d = cur.value - prev.value
    if abs(d) < 1e-12:
        return T_SAME
    if hypothesis not in ("↑", "↓"):
        return T_NEUTRAL
    return T_BETTER if (d > 0) == (hypothesis == "↑") else T_WORSE


def arrow_for(cur, prev) -> str:
    if cur is None or prev is None or not cur.available or not prev.available:
        return "–"
    d = cur.value - prev.value
    return "→" if abs(d) < 1e-12 else ("↑" if d > 0 else "↓")


def lay_view(metric_id: str, res, company: str = "", comparison=None) -> LayView:
    md = METRIC_BY_ID[metric_id]
    cur = res.metric(metric_id, res.t)
    prev = res.metric(metric_id, res.t1) if res.t1 else None
    key = tendency_key(cur, prev, md.hypothesis)
    tpl = TEMPLATES.get(metric_id, {})
    values = {"kennzahl": sentence_name(metric_id), "unternehmen": company or "Das Unternehmen", "jahr_t": res.t, "jahr_t1": res.t1,
              "wert_t": metric_value(cur, short=True), "wert_t1": metric_value(prev, short=True),
              "branche_wert": ""}
    sentence = (tpl.get(key) or DEFAULT_SENTENCES.get(key, "")).format(**values)
    if metric_id == "umsatzveraenderung":
        sentence = _growth_sentence(cur, prev) or sentence
    color = {T_BETTER: GREEN, T_WORSE: RED}.get(key, GREY)
    view = LayView(key, arrow_for(cur, prev), color, sentence, tpl.get("bedeutung", md.explanation))
    if comparison is not None and comparison.judgement and comparison.ref is not None:
        values["branche_wert"] = ref_value(comparison.ref)
        better = comparison.judgement.startswith("besser")
        extra = tpl.get("branche_besser" if better else "branche_schlechter", "")
        if extra:
            view.sentence = (view.sentence + " " + extra.format(**values)).strip() \
                + (LIMITED_SENTENCE if comparison.limited else "")
        view.branch_judgement = comparison.judgement
        view.branch_color = GREEN if better else RED
    return view
