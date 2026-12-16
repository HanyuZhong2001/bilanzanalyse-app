"""Zentrale fachliche Definitionen für die Nachvollziehbarkeit (keine Rechenlogik, keine KI-Texte).

Die Definitionen geben das Formelblatt (Stand 10.12.2026) bzw. die Entscheidungen O-1 bis O-8 und dokumentierte
App-Arbeitsregeln wieder. Sie werden nur angezeigt; gerechnet wird ausschließlich im Rechenkern (`calc/`).
Jede Angabe nennt Quelle/Abschnitt und Bestätigungsstatus. Widersprüche stehen als offene Punkte (`OPEN_POINTS`);
deren IDs sind dieselben wie in `docs/decisions.md` und in der Teamdatei.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# --------------------------------------------------------------------------- Bestätigungsstatus
ST_FB = "Formelblatt 10.12.2026 – Status „proposed“ (noch nicht von Emma/Maik freigegeben)"
ST_CONFIRMED = "Entscheidung vom 10.12.2026 (Formelblatt Abschn. 8) – „confirmed“"
ST_RULE = "App-Arbeitsregel – „proposed“ (docs/decisions.md), nicht fachlich freigegeben"
ST_OPEN = "offene fachliche Frage"
ST_REPORTED = "berichteter Rohwert (keine Definition der App)"

FB = "Formelblatt 10.12.2026"


@dataclass(frozen=True)
class OpenPoint:
    point_id: str
    title: str
    summary: str
    sources: str


OPEN_POINTS: dict[str, OpenPoint] = {p.point_id: p for p in [
    OpenPoint("OP-F01", "Freigabe des Methodenprofils",
              "Abschnitte 2–7 des Formelblatts haben den Status „proposed“. Alle darauf beruhenden Ergebnisse sind "
              "technisch umgesetzt, aber fachlich nicht freigegeben.",
              f"{FB}, Kopf „Status“ und Abschn. 2–7"),
    OpenPoint("OP-F02", "F2-Zähler: kurzfristige Finanzanlagen und sonstige kurzfristige Vermögenswerte",
              "Das Formelblatt zählt kurzfristige Finanzanlagen und sonstige kurzfristige Vermögenswerte zum monetären "
              "UV. Q&A Nr. 22c: Wertpapiere des UV gehören nicht in den 2. Liquiditätsgrad (erst in den 3.). Die "
              "Henkel-Excel rechnet ohne Wertpapiere und ohne Vorauszahlungen/RAP. Die App rechnet nach Formelblatt.",
              f"{FB} Abschn. 2 (monetäres UV), 4.1 F2; Q&A Bilanzanalyse 28.11.2025 Nr. 22c; Henkel-Excel, Blatt "
              "Analytischebilanz"),
    OpenPoint("OP-F03", "F2-Nenner: kurzfristige Rückstellungen",
              "Das Formelblatt verwendet das gesamte kurzfristige FK (einschließlich Rückstellungen). Die "
              "Bundesbank-Definition (Formelblatt Abschn. 6) zählt Rückstellungen nicht zum Nenner. Die App zeigt "
              "zusätzlich die Variante F2-BBk (Arbeitsvorschlag).",
              f"{FB} Abschn. 4.1 F2 und Abschn. 6 F2; Henkel-Excel, Blatt Zeitvergleich F2"),
    OpenPoint("OP-F04", "F4: Durchschnitt oder Stichtag",
              "O-3: Durchschnitt, wenn der Bestand t−2 vorliegt, sonst Stichtag. Q&A Nr. 6 (2016): Durchschnitt nur "
              "für das aktuelle Jahr, Vorjahr mit Stichtagswert. Q&A Nr. 12 (2020): keine Durchschnittswerte. Die App "
              "folgt O-3 und zeigt F4-S (Stichtag) immer zusätzlich.",
              f"{FB} Abschn. 0 und 8 (O-3); Q&A Nr. 6 und Nr. 12"),
    OpenPoint("OP-F05", "IFRS-5-Vermögenswerte und -Schulden",
              "Das Formelblatt (Abschn. 2) nennt zur Veräußerung gehaltene Vermögenswerte nicht. Q&A Nr. 5 verlangt "
              "ihre Berücksichtigung. App-Arbeitsregel: im UV und in der SBS, nicht im monetären UV der F2; Schulden "
              "aus Veräußerungsgruppen bleiben im kurzfristigen FK.",
              f"{FB} Abschn. 2; Q&A Nr. 5; docs/decisions.md"),
    OpenPoint("OP-F06", "Wertung im Branchenvergleich",
              "Das Formelblatt sieht „besser/schlechter“ je Arbeitshypothese vor. P-0002 und CLAUDE.md verlangen "
              "einen neutralen Abstand ohne unbegründete Ampeln. Die App zeigt nur den rechnerischen Abstand.",
              f"{FB} Abschn. 0 „Branchenvergleich“; docs/prompt-records/P-0002.md; CLAUDE.md"),
    OpenPoint("OP-F07", "Branchendatensätze",
              "Textil: Formelblatt-Werte (Ausgabe Mai 2025, Bezugsjahr 2022) sind nicht gegen das Original geprüft; "
              "zusätzlich liegt die Ausgabe Mai 2026 (2022/2023) vor. Henkel: Chemie Mai 2026. Beiersdorf: keine "
              "Branchenwerte. Welcher Datensatz gilt je Fall?",
              f"{FB} Abschn. 6; bilanzanalyse/referenzdaten/branchen_bundesbank_v1.csv"),
    OpenPoint("OP-F08", "Wertminderungen auf AV: Topf C oder D",
              "Formelblatt: C. Henkel-Excel: D. Laut Formelblatt lässt der Dozent hier Spielraum; A ändert sich nicht.",
              f"{FB} Abschn. 3; Henkel-Excel, Blatt Erfolgsspaltung"),
    OpenPoint("OP-F09", "Hyperinflation (IAS 29) in der Erfolgsspaltung",
              "Das Formelblatt enthält keine Regel. Die Henkel-Excel bucht den IAS-29-Nettoverlust aus B nach D. Die "
              "App hat keine Standardregel; eine manuelle Umbuchung aus B wird als Methodenabweichung markiert.",
              f"{FB} Abschn. 3 (Topf B „ohne Korrekturen“); Henkel-Excel, Blatt Erfolgsspaltung"),
    OpenPoint("OP-F10", "Plausibilitätswarnungen mit Schwellen",
              "Formelblatt Abschn. 7 Nr. 7 schlägt Warnungen vor (u. a. Quotensprung > 50 PP, „Grenze ist ein "
              "Vorschlag“). Die App setzt diese Schwellen nicht um, solange sie nicht bestätigt sind.",
              f"{FB} Abschn. 7 Nr. 7"),
    OpenPoint("OP-F11", "ROI-Baum: Betriebsaufwand bei Umsatzkostenverfahren",
              "Das Formelblatt gliedert den Betriebsaufwand nach Kostenarten (Material, Personal, Abschreibungen). "
              "Fehlen diese Angaben, zeigt die App die Funktionskosten der UKV-GuV mit einer gekennzeichneten "
              "Restgröße (Arbeitsregel).",
              f"{FB} Abschn. 5; docs/decisions.md"),
    OpenPoint("OP-F12", "Restgrößen in der Strukturbilanz",
              "Das Formelblatt verlangt nur die Kontrolle ±2 Mio. Die App bildet bei größeren Abweichungen zwischen "
              "Einzelposten und Zwischensumme eine gekennzeichnete Restgröße (Arbeitsregel).",
              f"{FB} Abschn. 0 und 7; docs/decisions.md"),
]}


@dataclass(frozen=True)
class Component:
    sign: str        # "+", "−", "×", "info"
    ref: str         # field_id (Rohwert) oder term_id (abgeleitete Größe)
    note: str = ""


@dataclass(frozen=True)
class TermDef:
    term_id: str
    name: str
    formula: str
    definition: str
    source: str
    status: str
    components: tuple[Component, ...] = ()
    notes: tuple[str, ...] = ()
    open_points: tuple[str, ...] = ()
    structure_attr: Optional[str] = None   # Attribut in StructureResult
    split_attr: Optional[str] = None       # Attribut in SplitResult


def _c(sign, ref, note=""):
    return Component(sign, ref, note)


TERMS: dict[str, TermDef] = {t.term_id: t for t in [
    TermDef("av", "Anlagevermögen (AV) bilanzanalytisch",
            "sonst. immat. VW + Sachanlagen + Nutzungsrechte + langfr. Finanzanlagen + sonst. langfr. fin. VW + "
            "sonst. langfr. VW (+ stille Reserven AV nur auf Nutzereingabe)",
            "Langfristiges Vermögen ohne Geschäfts- oder Firmenwerte und ohne aktive latente Steuern (beide werden "
            "gegen das Eigenkapital gekürzt).",
            f"{FB}, Abschn. 2 „Aktiva“", ST_FB,
            (_c("+", "sonst_immat_vw"), _c("+", "sachanlagen"), _c("+", "nutzungsrechte", "nur wenn separat ausgewiesen"),
             _c("+", "langfr_finanzanlagen"), _c("+", "sonst_langfr_fin_vw"), _c("+", "sonst_langfr_vw"),
             _c("info", "goodwill", "nicht im AV – Kürzung im EK"),
             _c("info", "aktive_lat_steuern", "nicht im AV – Kürzung im EK")),
            ("Nutzungsrechte (IFRS 16) bleiben im AV (Formelblatt Abschn. 2, „bewusst nicht bereinigt“).",),
            ("OP-F01", "OP-F12"), structure_attr="av"),
    TermDef("monetaeres_uv", "Monetäres Umlaufvermögen (Formelblatt)",
            "flüssige Mittel + kurzfr. Finanzanlagen + Forderungen LuL + sonst. kurzfr. fin. VW + "
            "Ertragsteuerforderungen + sonst. kurzfr. VW",
            "Zähler der F2 nach Formelblatt. Enthält ausdrücklich kurzfristige Finanzanlagen und sonstige kurzfristige "
            "Vermögenswerte; Vorräte und IFRS-5-Vermögenswerte gehören nicht dazu.",
            f"{FB}, Abschn. 2 „Aktiva“", ST_FB,
            (_c("+", "fluessige_mittel"), _c("+", "kurzfr_finanzanlagen"), _c("+", "ford_lul"),
             _c("+", "sonst_kurzfr_fin_vw"), _c("+", "ertragsteuerforderungen"), _c("+", "sonst_kurzfr_vw"),
             _c("info", "zur_veraeusserung_vw", "nicht im monetären UV (App-Arbeitsregel, OP-F05)")),
            ("Abweichende Definitionen (Q&A Nr. 22c, Bundesbank, Henkel-Excel) werden nicht stillschweigend "
             "übernommen.",),
            ("OP-F02", "OP-F05", "OP-F01"), structure_attr="monetaeres_uv"),
    TermDef("uv", "Umlaufvermögen (UV) bilanzanalytisch",
            "Vorräte + monetäres UV (+ IFRS-5-Vermögenswerte nach App-Arbeitsregel)",
            "Kurzfristiges Vermögen der Strukturbilanz.",
            f"{FB}, Abschn. 2 „Aktiva“; IFRS 5: Q&A Nr. 5 / App-Arbeitsregel", ST_FB,
            (_c("+", "vorraete"), _c("+", "monetaeres_uv"), _c("+", "zur_veraeusserung_vw", "App-Arbeitsregel (OP-F05)")),
            (), ("OP-F05", "OP-F01"), structure_attr="uv"),
    TermDef("sbs", "Strukturbilanzsumme (SBS)", "AV + UV (Kontrolle: = EK + FK ±2)",
            "Bilanzanalytisches Gesamtkapital nach Kürzung von Goodwill und aktiven latenten Steuern.",
            f"{FB}, Abschn. 2", ST_FB, (_c("+", "av"), _c("+", "uv")), (), ("OP-F01",), structure_attr="sbs"),
    TermDef("dividende", "Dividende für das Geschäftsjahr",
            "ausgewiesene Dividendensumme; sonst ROUND(Dividende je Aktie × Aktienanzahl)",
            "Vorgeschlagene Ausschüttung für das Geschäftsjahr; wird vom EK ins kurzfristige FK umgegliedert. Eine im "
            "Jahr gezahlte Vorjahresdividende ist nicht gemeint.",
            f"{FB}, Abschn. 2 „Eigenkapital“ und O-5", ST_CONFIRMED,
            (_c("+", "dividendensumme", "vorrangig"), _c("×", "dividende_je_aktie", "Ersatz"),
             _c("×", "aktienanzahl_mio", "Ersatz")),
            ("Rundung des Ersatzwerts kaufmännisch (App-Arbeitsregel).",)),
    TermDef("ek", "Eigenkapital (EK) bilanzanalytisch",
            "EK laut Bilanz − Goodwill − aktive latente Steuern − Minderheitenergebnis − Dividende "
            "(+ stille Reserven nur auf Nutzereingabe)",
            "Eigenkapital nach Kürzungen; jede Kürzung hat eine Gegenbuchung (Goodwill/latente Steuern gegen AV, "
            "Minderheitenergebnis und Dividende ins kurzfristige FK).",
            f"{FB}, Abschn. 2 „Eigenkapital“; stille Reserven O-4", ST_FB,
            (_c("+", "eigenkapital"), _c("−", "goodwill"), _c("−", "aktive_lat_steuern"),
             _c("−", "ergebnis_minderheiten", "fehlt der Wert: 0 mit Hinweis (Formelblatt Abschn. 0)"),
             _c("−", "dividende")),
            ("Stille Reserven/Lasten werden nur angesetzt, wenn die Nutzerin sie eingibt (O-4, confirmed).",),
            ("OP-F01",), structure_attr="ek"),
    TermDef("langfr_fk", "Langfristiges Fremdkapital bilanzanalytisch",
            "langfristige Schulden laut Bilanz − stille Reserven langfr. Finanzverbindlichkeiten (nur Nutzereingabe)",
            "Langfristige Schulden einschließlich Pensionsrückstellungen und Leasingverbindlichkeiten.",
            f"{FB}, Abschn. 2 „Fremdkapital“", ST_FB, (_c("+", "langfr_passiva"),), (), ("OP-F01",),
            structure_attr="langfr_fk"),
    TermDef("kurzfr_fk", "Kurzfristiges Fremdkapital bilanzanalytisch",
            "kurzfristige Schulden laut Bilanz + Minderheitenergebnis + Dividende − stille Reserven kurzfr. "
            "Finanzverbindlichkeiten (nur Nutzereingabe)",
            "Kurzfristige Schulden einschließlich kurzfristiger Rückstellungen und Schulden aus Veräußerungsgruppen, "
            "erhöht um die aus dem EK umgegliederten Beträge. Nenner der F2 nach Formelblatt.",
            f"{FB}, Abschn. 2 „Fremdkapital“", ST_FB,
            (_c("+", "kurzfr_passiva"), _c("+", "ergebnis_minderheiten"), _c("+", "dividende"),
             _c("info", "kurzfr_rueckstellungen", "im Wert enthalten; BBk-Definition ohne (OP-F03)"),
             _c("info", "schulden_veraeusserung", "im Wert enthalten (OP-F05)")),
            (), ("OP-F03", "OP-F05", "OP-F01"), structure_attr="kurzfr_fk"),
    TermDef("fk", "Fremdkapital (FK) bilanzanalytisch", "langfristiges FK + kurzfristiges FK", "",
            f"{FB}, Abschn. 2", ST_FB, (_c("+", "langfr_fk"), _c("+", "kurzfr_fk")), (), ("OP-F01",),
            structure_attr="fk"),
    TermDef("topf_a", "Topf A – ordentlicher Betriebserfolg",
            "Betriebsergebnis laut GuV − Erträge, die nach C/D umgebucht werden + Aufwendungen, die nach C umgebucht "
            "werden − im Aufwand saldierte Erträge, die nach D gehen",
            "Nachhaltiger operativer Erfolg nach Erfolgsspaltung. Wirksam sind nur Umbuchungen mit Status "
            "„übernommen“; kein „adjusted EBIT“ des Unternehmens.",
            f"{FB}, Abschn. 3", ST_FB,
            (_c("+", "betriebsergebnis"), _c("info", "umbuchungen", "siehe Umbuchungsregister")),
            ("Die Zuordnung zwischen C und D ändert A nicht (Formelblatt Abschn. 3).",),
            ("OP-F01", "OP-F08"), split_attr="a"),
    TermDef("topf_b", "Topf B – Finanz- und Verbunderfolg", "Finanzerträge − Finanzaufwendungen (ohne Korrekturen)",
            "Finanzergebnis laut GuV. Liegen die Einzelwerte nicht vor, nutzt die App das ausgewiesene Finanzergebnis.",
            f"{FB}, Abschn. 3", ST_FB,
            (_c("+", "finanzertraege"), _c("−", "finanzaufwendungen"), _c("info", "finanzergebnis", "Ersatz (Saldo)")),
            (), ("OP-F01", "OP-F09"), split_attr="b"),
]}

# Rohwerte mit besonderen Abgrenzungen (Originalbezeichnungen sind keine Gleichsetzungen)
FIELD_NOTES: dict[str, tuple[str, str]] = {
    "zinsaufwand": ("Nur Zinsaufwendungen einschließlich Leasingzinsen laut Anhang; nie der Finanzaufwand insgesamt.",
                    f"{FB}, Abschn. 1 und O-6 ({ST_CONFIRMED})"),
    "jahresergebnis": ("Konzernergebnis laut GuV (einschließlich Minderheiten).", f"{FB}, O-1 ({ST_CONFIRMED})"),
    "abschreibungen_netto": ("Abschreibungen und Wertminderungen abzüglich Wertaufholungen.", f"{FB}, Abschn. 1 ({ST_FB})"),
    "fluessige_mittel": ("Zahlungsmittel und Zahlungsmitteläquivalente; in F3 ohne kurzfristige Finanzanlagen.",
                         f"{FB}, O-2 ({ST_CONFIRMED})"),
    "materialaufwand": ("Materialaufwand nach Kostenarten aus dem Anhang; nicht aus Umsatz- oder Vertriebskosten "
                        "ableiten.", f"{FB}, Abschn. 7 Nr. 8 ({ST_FB})"),
}

# Kennzahl -> verwendete abgeleitete Größen bzw. Rohwerte, Status, offene Punkte
@dataclass(frozen=True)
class MetricTrace:
    terms: tuple[str, ...]
    status: str
    open_points: tuple[str, ...] = ()
    definition_source: str = ""


METRIC_TRACE: dict[str, MetricTrace] = {
    "eigenkapitalquote_bereinigt": MetricTrace(("ek", "sbs"), ST_FB, ("OP-F01",), f"{FB}, Abschn. 4.1 F1 (F. 90)"),
    "liquiditaet_2_formelblatt": MetricTrace(("monetaeres_uv", "kurzfr_fk"), ST_FB + "; Definition strittig",
                                             ("OP-F02", "OP-F03", "OP-F05", "OP-F01"), f"{FB}, Abschn. 4.1 F2 (F. 102)"),
    "schuldentilgungsfaehigkeit": MetricTrace(("jahresergebnis", "abschreibungen_netto", "fk", "fluessige_mittel"),
                                              ST_FB + "; Jahresergebnis O-1 und flüssige Mittel O-2 confirmed",
                                              ("OP-F01",), f"{FB}, Abschn. 4.1 F3 (F. 96), O-1, O-2"),
    "kundenziel_durchschnitt": MetricTrace(("ford_lul", "umsatz"), ST_CONFIRMED + " (O-3); Quellenkonflikt",
                                           ("OP-F04",), f"{FB}, Abschn. 4.1 F4 (F. 82), O-3"),
    "kundenziel_stichtag": MetricTrace(("ford_lul", "umsatz"), ST_CONFIRMED + " (O-3: Ersatz/Branchenvergleich)",
                                       ("OP-F04",), f"{FB}, Abschn. 4.1 F4 und O-3"),
    "anlagedeckung": MetricTrace(("ek", "langfr_fk", "av"), ST_FB, ("OP-F01",), f"{FB}, Abschn. 4.1 F5 (F. 73)"),
    "umsatzveraenderung": MetricTrace(("umsatz",), ST_FB, ("OP-F01",), f"{FB}, Abschn. 4.1 E1 (F. 117)"),
    "zinsaufwandsquote": MetricTrace(("zinsaufwand", "umsatz"), ST_FB + "; Zinsaufwand O-6 confirmed", ("OP-F01",),
                                     f"{FB}, Abschn. 4.1 E2 (F. 158), O-6"),
    "gesamtkapitalrentabilitaet": MetricTrace(("jahresergebnis", "zinsaufwand", "sbs"), ST_FB, ("OP-F01",),
                                              f"{FB}, Abschn. 4.1 E3 (F. 152)"),
    "umsatzrentabilitaet_vereinfacht": MetricTrace(("ergebnis_vor_steuern", "umsatz"), ST_FB, ("OP-F01",),
                                                   f"{FB}, Abschn. 4.1 E4 (F. 156)"),
    "umsatzrentabilitaet_bereinigt": MetricTrace(("topf_a", "umsatz"), ST_FB, ("OP-F01", "OP-F08"),
                                                 f"{FB}, Abschn. 4.2 E5 (Kap. 31/35), O-8"),
    "roi": MetricTrace(("topf_a", "sbs"), ST_FB, ("OP-F01", "OP-F11"), f"{FB}, Abschn. 5 (Folie 180)"),
    "liquiditaet_2_bbk_naehe": MetricTrace(("monetaeres_uv", "kurzfr_passiva", "kurzfr_rueckstellungen"), ST_RULE,
                                           ("OP-F03", "OP-F02"), "App-Arbeitsvorschlag (docs/decisions.md)"),
}


def trace_for(metric_id: str) -> Optional[MetricTrace]:
    return METRIC_TRACE.get(metric_id)


def all_referenced_ids() -> set[str]:
    out: set[str] = set()
    for t in METRIC_TRACE.values():
        out.update(t.terms)
        out.update(t.open_points)
    for term in TERMS.values():
        out.update(c.ref for c in term.components)
        out.update(term.open_points)
    return out
