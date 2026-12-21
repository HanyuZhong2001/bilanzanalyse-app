"""Zentrale fachliche Definitionen für die Nachvollziehbarkeit (keine Rechenlogik, keine KI-Texte).

`METHODOLOGY` ist die eine Stelle, an der die Methodik und die bewusst getroffenen Entscheidungen dokumentiert sind
(App-Seite „Prüfung und Freigabe“ und PDF-Bericht). Quellen: schriftliche Vorgaben des Dozenten vom 18.12.2026,
Formelblatt (Stand 10.12.2026) und gekennzeichnete Arbeitsregeln. Gerechnet wird ausschließlich im Rechenkern
(`calc/`). Quellenverweise erscheinen in der Oberfläche nur unter „Details für Prüfer“.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# --------------------------------------------------------------------------- Bestätigungsstatus
ST_PROF = "Vorgabe des Dozenten (18.12.2026)"
ST_FB = "Formelblatt 10.12.2026"
ST_CONFIRMED = "Teamentscheidung (Formelblatt Abschn. 8)"
ST_RULE = "Arbeitsregel der App – vom Team zu prüfen"
ST_REPORTED = "berichteter Rohwert (keine Definition der App)"

FB = "Formelblatt 10.12.2026"
PROF = "E-Mail des Dozenten vom 18.12.2026"


@dataclass(frozen=True)
class MethodItem:
    topic: str
    rule: str
    reason: str
    status: str


METHODOLOGY: list[MethodItem] = [
    MethodItem("Analysezeitraum", "Geschäftsjahr des hochgeladenen Berichts (t) und Vorjahr (t−1) aus demselben Bericht. "
               "Kein fest eingestelltes Jahr.", "Analysezeitraum ist immer der des hochgeladenen Geschäftsberichts.",
               ST_PROF),
    MethodItem("Bestandsgrößen", "Alle Kennzahlen mit Bilanzwerten verwenden Jahresendwerte (31.12.), auch das "
               "Kundenziel F4; keine Durchschnittswerte, daher kein Vorjahresbericht nötig.",
               "Durchschnittswerte bräuchten den Vorjahresbericht; das wäre zu komplex.", ST_PROF),
    MethodItem("Liquiditätsgrad 2 (F2)", "Eine Definition im gesamten Tool: monetäres Umlaufvermögen (flüssige Mittel, "
               "kurzfristige Finanzanlagen/Wertpapiere, Forderungen LuL, sonstige kurzfristige (finanzielle) "
               "Vermögenswerte, Ertragsteuerforderungen) / kurzfristiges Fremdkapital bilanzanalytisch (einschließlich "
               "kurzfristiger Rückstellungen, Minderheitenergebnis und Dividende).",
               "Kurzfristige Finanzanlagen dürfen einbezogen werden; eine Definition ist zu wählen und einheitlich zu "
               "verwenden. Nenner wie Formelblatt (Teamentscheidung); die Bundesbank rechnet ohne Rückstellungen – "
               "im Branchenvergleich als Einschränkung genannt.", ST_PROF + " / Teamentscheidung"),
    MethodItem("Stille Reserven und Lasten bei Finanzinstrumenten", "Pflichtschritt: Für Finanzverbindlichkeiten zu "
               "fortgeführten Anschaffungskosten gilt Buchwert − beizulegender Zeitwert (positiv = stille Reserve: "
               "+ EK, − FK; negativ = stille Last). Für finanzielle Vermögenswerte zu fortgeführten Anschaffungskosten "
               "gilt Zeitwert − Buchwert (+ AV, + EK). Werte aus der Anhangtabelle nach IFRS 7. Latente Steuern auf die "
               "Korrektur werden vereinfachend nicht gebildet.",
               "Die Datenaufbereitung muss verpflichtend erfolgen. Fehlen die Angaben, gilt der Schritt als „nicht "
               "ermittelbar“; das Ergebnis wird als vorläufig gekennzeichnet und nie mit 0 gleichgesetzt.",
               ST_PROF + " / Teamentscheidung"),
    MethodItem("Weitere Datenaufbereitung", "Goodwill und aktive latente Steuern werden gegen das EK gekürzt (zeigt "
               "die Bilanz den Goodwill nur innerhalb der immateriellen Vermögenswerte, wird er aus dem Anhang erfasst; "
               "bis dahin ist das Ergebnis vorläufig); "
               "Dividendenvorschlag und Ergebnisanteil der Minderheiten werden ins kurzfristige FK umgegliedert. Jede "
               "Korrektur hat eine Gegenbuchung; Kontrolle AV + UV = EK + FK (±2 Mio.).", "Vorlesung, Formelblatt Abschn. 2",
               ST_FB),
    MethodItem("Erfolgsspaltung A–D", "Ausgangswerte: A = Betriebsergebnis (EBIT) laut GuV; B = ausgewiesenes "
               "Finanzergebnis (Saldo, einschließlich sonstiges Finanzergebnis), nur ohne Saldo Finanzerträge − "
               "Finanzaufwendungen. Außerplanmäßige Wertminderungen auf AV -> C; Wertaufholungen und Auflösungen von "
               "Rückstellungen -> D; Wertminderungen auf Vorräte/Forderungen vorzeichenabhängig (Aufwand -> C, Ertrag -> "
               "D); Ergebnis aus Hyperinflation (IAS 29) aus B -> D. Jeder Vorschlag wird einzeln bestätigt.",
               "Formelblatt Abschn. 3; IAS 29 wie Henkel-Excel (Bewertungseffekt ohne Zahlungsfluss). Der Dozent lässt "
               "zwischen C und D Spielraum, für die Kennzahlen zählen A und B.", ST_FB + " / " + ST_RULE),
    MethodItem("Zur Veräußerung gehaltene Posten (IFRS 5)", "Vermögenswerte bleiben im UV, aber nicht im monetären UV "
               "der F2; Schulden bleiben im kurzfristigen FK.", "Q&A der Vorlesung Nr. 5", ST_RULE),
    MethodItem("Restgrößen", "Weichen Einzelposten und ausgewiesene Zwischensumme um mehr als ±2 Mio. ab, wird eine "
               "gekennzeichnete Restgröße gebildet statt still auszugleichen.", "Formelblatt Abschn. 0 und 7", ST_RULE),
    MethodItem("ROI-Baum bei Umsatzkostenverfahren", "Fehlen Kostenarten (Material, Personal), zeigt der Baum die "
               "Funktionskosten der GuV mit gekennzeichneter Restgröße; Materialaufwand wird nie aus Umsatzkosten "
               "abgeleitet.", "Formelblatt Abschn. 5 und 7 Nr. 8", ST_RULE),
    MethodItem("Branchenvergleich", "Bundesbank-Jahresabschlussstatistik (HGB-Einzelabschlüsse, gewogene Durchschnitte); "
               "die Branchenwerte stammen aus anderen Geschäftsjahren als der Bericht. „Besser/schlechter“ nach der "
               "Arbeitshypothese der Kennzahl. Die App schlägt die Branche vor, der Mensch wählt.",
               "Vorgabe Anlage 4 („besser oder schlechter als Branche?“); Vermerk der abweichenden Geschäftsjahre.",
               ST_PROF + " / " + ST_FB),
    MethodItem("Farben und Alltagssätze", "Grün = in Richtung der Arbeitshypothese verbessert bzw. besser als die "
               "Branche, rot = das Gegenteil, ohne Farbe = keine eindeutige Hypothese oder kein Vergleich. Die Sätze "
               "sind feste Textbausteine, gefüllt mit den Werten des Berichts (keine KI).",
               "Konzeption Kap. 3.3; keine Schwellenwerte oder Kreditscores.", ST_RULE),
    MethodItem("KI-Extraktion", "GWDG SAIA (Chat AI), Modell gemma-4-31b-it; die KI liest Werte mit Seite und Textstelle "
               "aus und schlägt C/D-Zuordnungen über Anhangangaben vor. Jeder Wert wird vom Menschen geprüft und "
               "bestätigt; ein fehlgeschlagener Aufruf wird nie durch Beispieldaten ersetzt.",
               "Datenschutz (GWDG-gehostet); Extraktionsqualität des Modells nicht systematisch validiert.", ST_RULE),
    MethodItem("Nicht in Version 1", "Plausibilitätswarnungen mit Schwellen (z. B. Quotensprung > 50 PP), Kennzahlen "
               "F6–F10/E6–E8, Kreditscore oder Kreditvotum, HGB-Abschlüsse.", "Umfang Version 1", ST_CONFIRMED),
]


@dataclass(frozen=True)
class OpenPoint:
    """Hinweis für Prüfer: Quellenlage und Vorgehen der App (nur unter „Details für Prüfer“ angezeigt)."""

    point_id: str
    title: str
    summary: str
    sources: str
    status: str = ST_RULE


OPEN_POINTS: dict[str, OpenPoint] = {p.point_id: p for p in [
    OpenPoint("OP-F01", "Methodenprofil",
              "Rechenregeln nach Formelblatt; wo die Vorgaben vom 18.12.2026 abweichen, gelten diese.",
              f"{FB}; {PROF}", ST_PROF),
    OpenPoint("OP-F02", "F2-Definition",
              "Eine Definition im gesamten Tool (Zähler mit kurzfristigen Finanzanlagen, Nenner mit kurzfristigen "
              "Rückstellungen). Q&A Nr. 22c und Henkel-Excel weichen ab; die Bundesbank rechnet ohne Rückstellungen.",
              f"{PROF}; {FB} Abschn. 2 und 4.1; Q&A Nr. 22c", ST_PROF + " / Teamentscheidung"),
    OpenPoint("OP-F04", "F4 mit Jahresendwert",
              "Keine Durchschnittswerte; Jahresendwert wie die Bundesbank. Die frühere Regel (Durchschnitt) ist "
              "ersetzt.", f"{PROF}; Q&A Nr. 12", ST_PROF),
    OpenPoint("OP-F05", "IFRS-5-Vermögenswerte und -Schulden",
              "Im UV und in der SBS, nicht im monetären UV der F2; Schulden aus Veräußerungsgruppen im kurzfristigen FK.",
              f"{FB} Abschn. 2; Q&A Nr. 5", ST_RULE),
    OpenPoint("OP-F06", "Wertung im Branchenvergleich",
              "„Besser/schlechter“ je Arbeitshypothese mit Farbe; keine Schwellen.",
              f"{FB} Abschn. 0; Vorgabe Anlage 4", ST_FB),
    OpenPoint("OP-F07", "Branchendatensätze",
              "Textilien (Mai 2025 aus dem Formelblatt, nicht gegen das Original geprüft; Mai 2026 geprüft) und "
              "chemische Erzeugnisse (Mai 2026, geprüft). Weitere Branchen sind nicht hinterlegt.",
              "bilanzanalyse/referenzdaten/branchen_bundesbank_v1.csv", ST_RULE),
    OpenPoint("OP-F08", "Wertminderungen auf AV: Topf C",
              "Standardregel C (Formelblatt); die Henkel-Excel bucht nach D. Topf A ändert sich nicht.",
              f"{FB} Abschn. 3", ST_RULE),
    OpenPoint("OP-F09", "Hyperinflation (IAS 29)",
              "Standardvorschlag aus B nach D (Bewertungseffekt ohne Zahlungsfluss, wie Henkel-Excel); jeder Vorschlag "
              "wird einzeln bestätigt.", f"{FB} Abschn. 3; Henkel-Excel", ST_RULE),
    OpenPoint("OP-F10", "Plausibilitätswarnungen mit Schwellen", "Nicht Bestandteil von Version 1.",
              f"{FB} Abschn. 7 Nr. 7", ST_CONFIRMED),
    OpenPoint("OP-F11", "ROI-Baum bei Umsatzkostenverfahren",
              "Funktionskosten mit gekennzeichneter Restgröße, wenn Kostenarten fehlen.", f"{FB} Abschn. 5", ST_RULE),
    OpenPoint("OP-F12", "Restgrößen in der Strukturbilanz",
              "Gekennzeichnete Restgröße bei Abweichungen über ±2 Mio.", f"{FB} Abschn. 0 und 7", ST_RULE),
    OpenPoint("OP-F13", "Stille Reserven/Lasten bei Finanzinstrumenten",
              "Pflichtschritt; Finanzverbindlichkeiten und finanzielle Vermögenswerte zu fortgeführten AK; fehlende "
              "Angaben -> nicht ermittelbar, Ergebnis vorläufig.", f"{PROF}; {FB} Abschn. 2", ST_PROF),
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
            "sonst. langfr. VW + stille Reserven/Lasten finanzieller Vermögenswerte (fortgeführte AK)",
            "Langfristiges Vermögen ohne Geschäfts- oder Firmenwerte und ohne aktive latente Steuern (beide werden "
            "gegen das Eigenkapital gekürzt).",
            f"{FB}, Abschn. 2 „Aktiva“", ST_FB,
            (_c("+", "sonst_immat_vw"), _c("+", "sachanlagen"), _c("+", "nutzungsrechte", "nur wenn separat ausgewiesen"),
             _c("+", "langfr_finanzanlagen"), _c("+", "sonst_langfr_fin_vw"), _c("+", "sonst_langfr_vw"),
             _c("info", "goodwill", "nicht im AV – Kürzung im EK"),
             _c("info", "aktive_lat_steuern", "nicht im AV – Kürzung im EK")),
            ("Nutzungsrechte (IFRS 16) bleiben im AV (Formelblatt Abschn. 2, „bewusst nicht bereinigt“).",),
            ("OP-F12", "OP-F13"), structure_attr="av"),
    TermDef("monetaeres_uv", "Monetäres Umlaufvermögen (Formelblatt)",
            "flüssige Mittel + kurzfr. Finanzanlagen + Forderungen LuL + sonst. kurzfr. fin. VW + "
            "Ertragsteuerforderungen + sonst. kurzfr. VW",
            "Zähler der F2 nach Formelblatt. Enthält ausdrücklich kurzfristige Finanzanlagen und sonstige kurzfristige "
            "Vermögenswerte; Vorräte und IFRS-5-Vermögenswerte gehören nicht dazu.",
            f"{FB}, Abschn. 2 „Aktiva“", ST_FB,
            (_c("+", "fluessige_mittel"), _c("+", "kurzfr_finanzanlagen"), _c("+", "ford_lul"),
             _c("+", "sonst_kurzfr_fin_vw"), _c("+", "ertragsteuerforderungen"), _c("+", "sonst_kurzfr_vw"),
             _c("info", "zur_veraeusserung_vw", "nicht im monetären UV (App-Arbeitsregel, OP-F05)")),
            ("Einheitliche F2-Definition im gesamten Tool.",),
            ("OP-F02", "OP-F05"), structure_attr="monetaeres_uv"),
    TermDef("uv", "Umlaufvermögen (UV) bilanzanalytisch",
            "Vorräte + monetäres UV (+ IFRS-5-Vermögenswerte nach App-Arbeitsregel)",
            "Kurzfristiges Vermögen der Strukturbilanz.",
            f"{FB}, Abschn. 2 „Aktiva“; IFRS 5: Q&A Nr. 5 / App-Arbeitsregel", ST_FB,
            (_c("+", "vorraete"), _c("+", "monetaeres_uv"), _c("+", "zur_veraeusserung_vw", "App-Arbeitsregel (OP-F05)")),
            (), ("OP-F05",), structure_attr="uv"),
    TermDef("sbs", "Strukturbilanzsumme (SBS)", "AV + UV (Kontrolle: = EK + FK ±2)",
            "Bilanzanalytisches Gesamtkapital nach Kürzung von Goodwill und aktiven latenten Steuern.",
            f"{FB}, Abschn. 2", ST_FB, (_c("+", "av"), _c("+", "uv")), (), (), structure_attr="sbs"),
    TermDef("dividende", "Dividende für das Geschäftsjahr",
            "ausgewiesene Dividendensumme; sonst ROUND(Dividende je Aktie × Aktienanzahl)",
            "Vorgeschlagene Ausschüttung für das Geschäftsjahr; wird vom EK ins kurzfristige FK umgegliedert. Eine im "
            "Jahr gezahlte Vorjahresdividende ist nicht gemeint.",
            f"{FB}, Abschn. 2 „Eigenkapital“ und Abschn. 8", ST_CONFIRMED,
            (_c("+", "dividendensumme", "vorrangig"), _c("×", "dividende_je_aktie", "Ersatz"),
             _c("×", "aktienanzahl_mio", "Ersatz")),
            ("Rundung des Ersatzwerts kaufmännisch (App-Arbeitsregel).",)),
    TermDef("ek", "Eigenkapital (EK) bilanzanalytisch",
            "EK laut Bilanz − Goodwill − aktive latente Steuern − Minderheitenergebnis − Dividende "
            "+ stille Reserven/− stille Lasten bei Finanzinstrumenten",
            "Eigenkapital nach Kürzungen; jede Kürzung hat eine Gegenbuchung (Goodwill/latente Steuern gegen AV, "
            "Minderheitenergebnis und Dividende ins kurzfristige FK).",
            f"{FB}, Abschn. 2 „Eigenkapital“; stille Reserven: {PROF}", ST_FB,
            (_c("+", "eigenkapital"), _c("−", "goodwill"), _c("−", "aktive_lat_steuern"),
             _c("−", "ergebnis_minderheiten", "fehlt der Wert: 0 mit Hinweis (Formelblatt Abschn. 0)"),
             _c("−", "dividende")),
            ("Stille Reserven/Lasten werden verpflichtend ermittelt; fehlende Angaben machen das Ergebnis vorläufig.",),
            ("OP-F13",), structure_attr="ek"),
    TermDef("langfr_fk", "Langfristiges Fremdkapital bilanzanalytisch",
            "langfristige Schulden laut Bilanz − stille Reserven langfr. Finanzverbindlichkeiten",
            "Langfristige Schulden einschließlich Pensionsrückstellungen und Leasingverbindlichkeiten.",
            f"{FB}, Abschn. 2 „Fremdkapital“", ST_FB,
            (_c("+", "langfr_passiva"), _c("−", "finverb_lang_buchwert", "Buchwert − Zeitwert"),
             _c("info", "finverb_lang_zeitwert")), (), ("OP-F13",),
            structure_attr="langfr_fk"),
    TermDef("kurzfr_fk", "Kurzfristiges Fremdkapital bilanzanalytisch",
            "kurzfristige Schulden laut Bilanz + Minderheitenergebnis + Dividende − stille Reserven kurzfr. "
            "Finanzverbindlichkeiten",
            "Kurzfristige Schulden einschließlich kurzfristiger Rückstellungen und Schulden aus Veräußerungsgruppen, "
            "erhöht um die aus dem EK umgegliederten Beträge. Nenner der F2 nach Formelblatt.",
            f"{FB}, Abschn. 2 „Fremdkapital“", ST_FB,
            (_c("+", "kurzfr_passiva"), _c("+", "ergebnis_minderheiten"), _c("+", "dividende"),
             _c("info", "kurzfr_rueckstellungen", "im Wert enthalten; Bundesbank-Definition ohne"),
             _c("info", "schulden_veraeusserung", "im Wert enthalten")),
            (), ("OP-F02", "OP-F05"), structure_attr="kurzfr_fk"),
    TermDef("fk", "Fremdkapital (FK) bilanzanalytisch", "langfristiges FK + kurzfristiges FK", "",
            f"{FB}, Abschn. 2", ST_FB, (_c("+", "langfr_fk"), _c("+", "kurzfr_fk")), (), (),
            structure_attr="fk"),
    TermDef("topf_a", "Topf A – ordentlicher Betriebserfolg",
            "Betriebsergebnis laut GuV − Erträge, die nach C/D umgebucht werden + Aufwendungen, die nach C umgebucht "
            "werden − im Aufwand saldierte Erträge, die nach D gehen",
            "Nachhaltiger operativer Erfolg nach Erfolgsspaltung. Wirksam sind nur Umbuchungen mit Status "
            "„übernommen“; kein „adjusted EBIT“ des Unternehmens.",
            f"{FB}, Abschn. 3", ST_FB,
            (_c("+", "betriebsergebnis"), _c("info", "umbuchungen", "siehe Umbuchungsregister")),
            ("Die Zuordnung zwischen C und D ändert A nicht (Formelblatt Abschn. 3).",),
            ("OP-F08",), split_attr="a"),
    TermDef("topf_b", "Topf B – Finanz- und Verbunderfolg", "Finanzerträge − Finanzaufwendungen (ohne Korrekturen)",
            "Finanzergebnis laut GuV. Liegen die Einzelwerte nicht vor, nutzt die App das ausgewiesene Finanzergebnis.",
            f"{FB}, Abschn. 3", ST_FB,
            (_c("+", "finanzertraege"), _c("−", "finanzaufwendungen"), _c("info", "finanzergebnis", "Ersatz (Saldo)")),
            (), ("OP-F09",), split_attr="b"),
]}

# Rohwerte mit besonderen Abgrenzungen (Originalbezeichnungen sind keine Gleichsetzungen)
FIELD_NOTES: dict[str, tuple[str, str]] = {
    "zinsaufwand": ("Nur Zinsaufwendungen einschließlich Leasingzinsen laut Anhang; nie der Finanzaufwand insgesamt.",
                    f"{FB}, Abschn. 1 und 8 ({ST_CONFIRMED})"),
    "jahresergebnis": ("Konzernergebnis laut GuV (einschließlich Minderheiten).", f"{FB}, Abschn. 8 ({ST_CONFIRMED})"),
    "abschreibungen_netto": ("Abschreibungen und Wertminderungen abzüglich Wertaufholungen.", f"{FB}, Abschn. 1 ({ST_FB})"),
    "fluessige_mittel": ("Zahlungsmittel und Zahlungsmitteläquivalente; in F3 ohne kurzfristige Finanzanlagen.",
                         f"{FB}, Abschn. 8 ({ST_CONFIRMED})"),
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
    "eigenkapitalquote_bereinigt": MetricTrace(("ek", "sbs"), ST_FB, ("OP-F13",), f"{FB}, Abschn. 4.1 F1 (F. 90)"),
    "liquiditaet_2_formelblatt": MetricTrace(("monetaeres_uv", "kurzfr_fk"), ST_PROF + " / Teamentscheidung",
                                             ("OP-F02", "OP-F05"), f"{FB}, Abschn. 4.1 F2 (F. 102); {PROF}"),
    "schuldentilgungsfaehigkeit": MetricTrace(("jahresergebnis", "abschreibungen_netto", "fk", "fluessige_mittel"),
                                              ST_FB + "; Jahresergebnis und flüssige Mittel: Teamentscheidung", (),
                                              f"{FB}, Abschn. 4.1 F3 (F. 96) und Abschn. 8"),
    "kundenziel": MetricTrace(("ford_lul", "umsatz"), ST_PROF + " (Jahresendwert)", ("OP-F04",),
                              f"{FB}, Abschn. 4.1 F4 (F. 82); {PROF}"),
    "anlagedeckung": MetricTrace(("ek", "langfr_fk", "av"), ST_FB, ("OP-F13",), f"{FB}, Abschn. 4.1 F5 (F. 73)"),
    "umsatzveraenderung": MetricTrace(("umsatz",), ST_FB, (), f"{FB}, Abschn. 4.1 E1 (F. 117)"),
    "zinsaufwandsquote": MetricTrace(("zinsaufwand", "umsatz"), ST_FB + "; Zinsaufwand: Teamentscheidung", (),
                                     f"{FB}, Abschn. 4.1 E2 (F. 158) und Abschn. 8"),
    "gesamtkapitalrentabilitaet": MetricTrace(("jahresergebnis", "zinsaufwand", "sbs"), ST_FB, (),
                                              f"{FB}, Abschn. 4.1 E3 (F. 152)"),
    "umsatzrentabilitaet_vereinfacht": MetricTrace(("ergebnis_vor_steuern", "umsatz"), ST_FB, (),
                                                   f"{FB}, Abschn. 4.1 E4 (F. 156)"),
    "umsatzrentabilitaet_bereinigt": MetricTrace(("topf_a", "umsatz"), ST_FB, ("OP-F08",),
                                                 f"{FB}, Abschn. 4.2 E5 (Kap. 31/35)"),
    "roi": MetricTrace(("topf_a", "sbs"), ST_FB, ("OP-F11",), f"{FB}, Abschn. 5 (Folie 180)"),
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
