"""Feldkatalog: stabile fachliche IDs der Rohwerte.

Die IDs folgen dem Formelblatt (Stand 10.12.2026, Abschnitt 1) und werden um
wenige allgemeine Felder ergänzt, die für andere Unternehmen nötig sind
(IFRS 5, kurzfristige Rückstellungen, UKV-Funktionskosten, zweite Aktiengattung).
F-/E-/Z-Nummern sind keine Feld-IDs, sondern Anzeigekennungen von Kennzahlen.

`ALIASES` bildet ältere bzw. unternehmensspezifische Namen auf die stabilen IDs ab
(z. B. Iteration 1 `umsatzerloese` -> `umsatz`). Es gibt keine parallelen Felder
für dieselbe Größe.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# Art der Größe
KIND_STOCK = "bestand"      # Stichtagsbestand (Bilanz)
KIND_FLOW = "bewegung"      # Jahresbewegung (GuV, Anhang, Kapitalflussrechnung)
KIND_PER_SHARE = "je_aktie"  # Betrag je Aktie
KIND_COUNT = "anzahl"       # Stückzahl (Mio. Stück)

# Extraktionsstufe
STAGE_MAIN = "haupt"    # Haupttabellen: Bilanz, GuV, Kapitalflussrechnung
STAGE_NOTES = "anhang"  # gezielte Anhangangaben

# Umfang
SCOPE_CORE = "kern"           # für Strukturbilanz, Erfolgsspaltung, F1–F5, E1–E5, ROI nötig
SCOPE_OPTIONAL = "optional"   # Varianten, Kontrollen, ROI-Detailzweige, Anzeige
SCOPE_EXTENSION = "erweiterung"  # nur für noch nicht umgesetzte Erweiterungen (F8, Z6, Z7)


@dataclass(frozen=True)
class FieldDef:
    field_id: str
    name: str
    statement: str          # Bilanz / GuV / Anhang / Kapitalflussrechnung / Aktie
    kind: str
    stage: str
    scope: str
    description: str        # fachliche Abgrenzung, wird im Extraktionsprompt verwendet
    used_for: str = ""
    hints: tuple[str, ...] = field(default_factory=tuple)  # Suchbegriffe für die Anhang-Seitensuche
    contained_in_hint: str = ""  # typische Sammelposition, falls nicht separat ausgewiesen

    @property
    def is_amount(self) -> bool:
        return self.kind in (KIND_STOCK, KIND_FLOW)


def _b(fid, name, desc, used, scope=SCOPE_CORE, contained=""):
    return FieldDef(fid, name, "Bilanz", KIND_STOCK, STAGE_MAIN, scope, desc, used, (), contained)


def _g(fid, name, desc, used, scope=SCOPE_CORE, stage=STAGE_MAIN, hints=()):
    return FieldDef(fid, name, "GuV", KIND_FLOW, stage, scope, desc, used, tuple(hints))


def _a(fid, name, desc, used, hints, scope=SCOPE_CORE, kind=KIND_FLOW, statement="Anhang"):
    return FieldDef(fid, name, statement, kind, STAGE_NOTES, scope, desc, used, tuple(hints))


FIELD_CATALOG: list[FieldDef] = [
    # ---------------- Konzernbilanz: Aktiva ----------------
    _b("fluessige_mittel", "Flüssige Mittel",
       "Zahlungsmittel und Zahlungsmitteläquivalente laut Konzernbilanz ('Flüssige Mittel', 'Cash and cash equivalents').",
       "UV, F2, F3"),
    _b("kurzfr_finanzanlagen", "Kurzfristige Finanzanlagen",
       "Gesondert ausgewiesene kurzfristige Finanzanlagen/Wertpapiere des Umlaufvermögens ('Kurzfristige Finanzanlagen', "
       "'Short-term financial assets'). Nicht separat ausgewiesen, wenn sie in einer Sammelposition stecken.",
       "UV, F2", contained="Kurzfristige finanzielle Vermögenswerte"),
    _b("ford_lul", "Forderungen aus Lieferungen und Leistungen",
       "Forderungen aus Lieferungen und Leistungen laut Konzernbilanz ('Accounts receivable', 'Trade receivables').",
       "UV, F4, ROI-Baum"),
    _b("sonst_kurzfr_fin_vw", "Sonstige kurzfristige finanzielle Vermögenswerte",
       "Sonstige bzw. übrige kurzfristige finanzielle Vermögenswerte laut Konzernbilanz "
       "('Other current financial assets', 'Kurzfristige finanzielle Vermögenswerte').", "UV, F2"),
    _b("vorraete", "Vorräte", "Vorräte laut Konzernbilanz ('Inventories').", "UV, ROI-Baum"),
    _b("ertragsteuerforderungen", "Forderungen aus Ertragsteuern",
       "Kurzfristige Ertragsteuerforderungen laut Konzernbilanz ('Income tax receivables').", "UV, F2"),
    _b("sonst_kurzfr_vw", "Sonstige kurzfristige Vermögenswerte",
       "Sonstige (nicht finanzielle) kurzfristige Vermögenswerte laut Konzernbilanz ('Other current assets'). "
       "Kann Vorauszahlungen und Abgrenzungen enthalten.", "UV, F2"),
    _b("zur_veraeusserung_vw", "Zur Veräußerung gehaltene Vermögenswerte (IFRS 5)",
       "Als zur Veräußerung gehalten klassifizierte Vermögenswerte bzw. Veräußerungsgruppen laut Konzernbilanz "
       "('Assets classified as held for sale'). Nicht anwendbar, wenn die Bilanz keine solche Zeile enthält.",
       "UV (gesonderte Kategorie)", scope=SCOPE_CORE),
    _b("kurzfr_aktiva", "Summe kurzfristige Vermögenswerte",
       "Ausgewiesene Zwischensumme 'Kurzfristige Vermögenswerte' bzw. 'Kurzfristige Aktiva' ('Total current assets').",
       "Kontrolle, Restgröße UV"),
    _b("sachanlagen", "Sachanlagen",
       "Sachanlagen laut Konzernbilanz ('Property, plant and equipment'). Falls Nutzungsrechte (IFRS 16) laut Bilanz "
       "oder Anhang bereits enthalten sind, in note vermerken.", "AV"),
    _b("nutzungsrechte", "Nutzungsrechte (IFRS 16)",
       "Gesondert ausgewiesene Nutzungsrechte aus Leasingverhältnissen ('Right-of-use assets'). Wenn sie in den "
       "Sachanlagen enthalten sind: nicht separat ausgewiesen (keine Doppelzählung).", "AV", contained="Sachanlagen"),
    _b("goodwill", "Geschäfts- oder Firmenwerte", "Geschäfts- oder Firmenwerte laut Konzernbilanz ('Goodwill'). Zeigt "
       "die Bilanz nur eine Zeile 'Immaterielle Vermögenswerte', den Goodwill aus dem Anhang (Entwicklung der "
       "immateriellen Vermögenswerte, Spalte bzw. Zeile Geschäfts- oder Firmenwert, Buchwert zum Stichtag) erfassen – "
       "nicht als 'nicht separat ausgewiesen'. Nicht anwendbar nur, wenn der Konzern keinen Goodwill hat.",
       "Kürzung EK"),
    _b("sonst_immat_vw", "Sonstige immaterielle Vermögenswerte",
       "Immaterielle Vermögenswerte ohne Geschäfts- oder Firmenwerte ('Sonstige immaterielle Vermögenswerte', 'Other "
       "intangible assets'). Nur erfassen, wenn die Bilanz diese Zeile getrennt vom Goodwill zeigt. Zeigt sie nur eine "
       "Gesamtzeile 'Immaterielle Vermögenswerte' (einschließlich Goodwill), die Gesamtzeile unter immat_vw_gesamt erfassen "
       "und dieses Feld unter not_found führen (die App rechnet Gesamtzeile − Goodwill selbst).", "AV"),
    _b("immat_vw_gesamt", "Immaterielle Vermögenswerte insgesamt (einschließlich Goodwill)",
       "Bilanzzeile 'Immaterielle Vermögenswerte' ('Intangible assets'), wenn die Bilanz Goodwill und sonstige "
       "immaterielle Vermögenswerte nur gemeinsam zeigt. Nicht der Goodwill. Nicht anwendbar, wenn die Bilanz beide "
       "getrennt zeigt.", "Aufteilung AV/Goodwill durch festen Code", scope=SCOPE_OPTIONAL),
    _b("langfr_finanzanlagen", "Langfristige Finanzanlagen",
       "Langfristige Finanzanlagen bzw. langfristige Wertpapiere laut Konzernbilanz ('Long-term financial assets', "
       "'Langfristige Wertpapiere'). Eine Zeile, nicht addieren.", "AV"),
    _b("equity_beteiligungen", "Nach der Equity-Methode bilanzierte Beteiligungen",
       "Gesonderte Bilanzzeile für nach der Equity-Methode bilanzierte Beteiligungen bzw. assoziierte Unternehmen "
       "('Investments accounted for using the equity method'). Nicht anwendbar, wenn die Bilanz keine solche Zeile zeigt.",
       "AV", scope=SCOPE_OPTIONAL),
    _b("sonst_langfr_fin_vw", "Sonstige langfristige finanzielle Vermögenswerte",
       "Sonstige bzw. übrige langfristige finanzielle Vermögenswerte laut Konzernbilanz.", "AV"),
    _b("aktive_lat_steuern", "Latente Steueransprüche",
       "Aktive latente Steuern laut Konzernbilanz ('Deferred tax assets').", "Kürzung EK"),
    _b("sonst_langfr_vw", "Sonstige langfristige Vermögenswerte",
       "Sonstige (nicht finanzielle) langfristige Vermögenswerte laut Konzernbilanz.", "AV"),
    _b("langfr_aktiva", "Summe langfristige Vermögenswerte",
       "Ausgewiesene Zwischensumme 'Langfristige Vermögenswerte' ('Total non-current assets').", "Kontrolle, Restgröße AV"),
    _b("bilanzsumme", "Bilanzsumme", "Summe Aktiva bzw. Summe Passiva der Konzernbilanz ('Total assets').", "Kontrolle"),
    # ---------------- Konzernbilanz: Passiva ----------------
    _b("eigenkapital", "Eigenkapital (inkl. nicht beherrschender Anteile)",
       "Gesamtes Konzern-Eigenkapital einschließlich nicht beherrschender Anteile ('Total equity'). Nicht: nur der "
       "Anteil der Aktionäre des Mutterunternehmens, wenn eine Gesamtsumme existiert.", "EK"),
    _b("langfr_passiva", "Summe langfristige Schulden",
       "Ausgewiesene Zwischensumme der langfristigen Schulden/Verbindlichkeiten einschließlich Pensionen, "
       "Rückstellungen und Leasing ('Total non-current liabilities').", "langfr. FK"),
    _b("pensionsrueckstellungen", "Pensionsrückstellungen (davon in langfr. Schulden)",
       "Rückstellungen für Pensionen und ähnliche Verpflichtungen laut Konzernbilanz ('Pensions and similar obligations').",
       "Branchenvergleich (Hinweis)", scope=SCOPE_OPTIONAL),
    _b("kurzfr_passiva", "Summe kurzfristige Schulden",
       "Ausgewiesene Zwischensumme der kurzfristigen Schulden/Verbindlichkeiten einschließlich kurzfristiger "
       "Rückstellungen und Schulden aus Veräußerungsgruppen ('Total current liabilities').", "kurzfr. FK"),
    _b("kurzfr_rueckstellungen", "Kurzfristige Rückstellungen (davon in kurzfr. Schulden)",
       "Kurzfristige (sonstige) Rückstellungen laut Konzernbilanz ('Other current provisions'). Ohne abgegrenzte Schulden.",
       "Hinweis Branchenvergleich F2", scope=SCOPE_OPTIONAL),
    _b("schulden_veraeusserung", "Schulden aus Veräußerungsgruppen (IFRS 5, davon in kurzfr. Schulden)",
       "Schulden im Zusammenhang mit zur Veräußerung gehaltenen Vermögenswerten laut Konzernbilanz. Nicht anwendbar, "
       "wenn keine solche Zeile vorhanden ist.", "Überleitung (Hinweis)", scope=SCOPE_OPTIONAL),
    _b("verb_lul", "Verbindlichkeiten aus Lieferungen und Leistungen",
       "Verbindlichkeiten aus Lieferungen und Leistungen laut Konzernbilanz ('Accounts payable').", "Anzeige",
       scope=SCOPE_OPTIONAL),
    # ---------------- Konzern-GuV ----------------
    _g("umsatz", "Umsatzerlöse", "Umsatzerlöse laut Konzern-GuV ('Net sales', 'Revenue').", "E1–E5, F4, ROI"),
    _g("lizenz_provision", "Lizenz- und Provisionserträge",
       "Gesondert in der Konzern-GuV ausgewiesene Lizenz- und Provisionserträge. Nicht separat ausgewiesen, wenn in "
       "Umsatzerlösen oder sonstigen Erträgen enthalten (dann nicht zusätzlich addieren).", "Betriebsleistung"),
    _g("sonst_betr_ertraege", "Sonstige betriebliche Erträge",
       "Sonstige betriebliche Erträge laut Konzern-GuV ('Other operating income').", "Betriebsleistung"),
    _g("umsatzkosten", "Umsatzkosten (UKV)",
       "Kosten der umgesetzten Leistungen bzw. Umsatzkosten laut Konzern-GuV ('Cost of sales'). Nicht Materialaufwand.",
       "ROI-Baum (UKV-Darstellung)", scope=SCOPE_OPTIONAL),
    _g("vertriebskosten", "Vertriebs- und Marketingaufwendungen (UKV)",
       "Vertriebs-/Marketingkosten laut Konzern-GuV ('Marketing and selling expenses'). Nicht Materialaufwand.",
       "ROI-Baum (UKV-Darstellung)", scope=SCOPE_OPTIONAL),
    _g("verwaltungskosten", "Verwaltungsaufwendungen (UKV)",
       "Verwaltungskosten bzw. allgemeine Verwaltungsaufwendungen laut Konzern-GuV.", "ROI-Baum (UKV-Darstellung)",
       scope=SCOPE_OPTIONAL),
    _g("fue_kosten", "Forschungs- und Entwicklungsaufwendungen (UKV)",
       "Forschungs- und Entwicklungskosten laut Konzern-GuV, falls als eigene Funktionskostenzeile ausgewiesen.",
       "ROI-Baum (UKV-Darstellung)", scope=SCOPE_OPTIONAL),
    _g("sonst_betr_aufwendungen", "Sonstige betriebliche Aufwendungen (GuV-Zeile)",
       "Sonstige bzw. übrige betriebliche Aufwendungen als Zeile der Konzern-GuV.", "ROI-Baum (UKV-Darstellung)",
       scope=SCOPE_OPTIONAL),
    _g("betriebsergebnis", "Betriebsergebnis (EBIT laut GuV)",
       "In der Konzern-GuV ausgewiesenes Betriebsergebnis/betriebliches Ergebnis (EBIT). Nicht: bereinigtes EBIT aus "
       "dem Lagebericht, nicht EBITDA.", "Topf A"),
    _g("finanzertraege", "Finanzerträge", "Finanzerträge laut Konzern-GuV bzw. Anhang Finanzergebnis.", "Topf B"),
    _g("finanzaufwendungen", "Finanzaufwendungen",
       "Finanzaufwendungen insgesamt laut Konzern-GuV bzw. Anhang (positiver Betrag als gedruckt).", "Topf B"),
    _g("finanzergebnis", "Finanzergebnis (Saldo)",
       "Ausgewiesenes Finanzergebnis als Saldo laut Konzern-GuV (alle Bestandteile zwischen Betriebsergebnis und "
       "Ergebnis vor Steuern, einschließlich sonstiges Finanzergebnis).", "Topf B (vorrangig)",
       scope=SCOPE_OPTIONAL),
    _g("ergebnis_vor_steuern", "Ergebnis vor Steuern",
       "Ergebnis/Gewinn vor Ertragsteuern (fortgeführte Geschäftsbereiche) laut Konzern-GuV.", "E4, Kontrolle A–D"),
    _g("ertragsteuern", "Ertragsteuern", "Ertragsteuern laut Konzern-GuV (Aufwand positiv wie gedruckt).", "Anzeige",
       scope=SCOPE_OPTIONAL),
    _g("ergebnis_aufgegeben", "Ergebnis aus aufgegebenen Geschäftsbereichen",
       "Ergebnis aus aufgegebenen Geschäftsbereichen nach Steuern laut Konzern-GuV.", "nur nachrichtlich",
       scope=SCOPE_OPTIONAL),
    _g("jahresergebnis", "Jahresergebnis (Konzernergebnis)",
       "Gewinn/Verlust bzw. Jahresüberschuss des Konzerns einschließlich Minderheiten und aufgegebener Bereiche.",
       "F3, E3"),
    _g("ergebnis_minderheiten", "Ergebnisanteil nicht beherrschender Anteile",
       "Auf nicht beherrschende Anteile entfallender Gewinn laut Konzern-GuV (nicht der Bilanzbestand).", "Kürzung EK"),
    _g("wertminderung_ford_netto", "Wertminderung (netto) auf Forderungen",
       "In der GuV bzw. im Anhang ausgewiesene Jahresbewegung der Wertminderungen auf Forderungen: Aufwand/Zuführung "
       "positiv, Ertrag/Auflösung negativ. Nicht: Differenz zweier Wertberichtigungsbestände.",
       "Bereinigung C/D", stage=STAGE_NOTES,
       hints=("wertminderung", "forderungen", "wertberichtigung", "impairment losses on accounts receivable")),
    # ---------------- Anhangangaben ----------------
    _a("zinsaufwand", "Zinsaufwendungen (inkl. Leasingzinsen)",
       "Zinsaufwendungen einschließlich Zinsen auf Leasingverbindlichkeiten laut Anhang (Finanzergebnis bzw. "
       "EBITDA-Überleitung). Nie den gesamten Finanzaufwand verwenden.", "E2, E3",
       ("zinsaufwendungen", "zinsaufwand", "interest expense", "finanzergebnis")),
    _a("abschreibungen_netto", "Abschreibungen und Wertminderungen netto",
       "Abschreibungen und Wertminderungen abzüglich Wertaufholungen des Jahres (EBITDA-Überleitung, Segmente oder "
       "Kapitalflussrechnung).", "F3",
       ("abschreibungen", "wertminderungen", "ebitda", "zuschreibungen", "depreciation")),
    _a("abschreibungen_brutto", "Abschreibungen und Wertminderungen vor Wertaufholungen",
       "Zeile 'Abschreibungen …' der Konzernkapitalflussrechnung oder der EBITDA-Überleitung, wenn sie Wertaufholungen/"
       "Zuschreibungen nicht enthält (z. B. 'Abschreibungen auf immaterielle Vermögenswerte und Sachanlagen'). Nicht aus "
       "Segment- oder Spartenangaben und nicht nur planmäßige Abschreibungen einer Anlagenklasse.",
       "F3 (netto = vor Wertaufholungen − Wertaufholungen, fester Code)",
       ("abschreibungen", "kapitalflussrechnung", "wertaufholungen", "depreciation"), scope=SCOPE_OPTIONAL),
    _a("wertaufholungen_brutto", "Wertaufholungen in derselben Überleitung",
       "Zeile 'Wertaufholungen'/'Zuschreibungen' in derselben Tabelle wie abschreibungen_brutto. Nur diese Tabelle "
       "verwenden. Enthält diese Tabelle keine solche Zeile: unter not_found führen.",
       "F3 (netto = vor Wertaufholungen − Wertaufholungen, fester Code)",
       ("wertaufholungen", "zuschreibungen", "kapitalflussrechnung", "abschreibungen"), scope=SCOPE_OPTIONAL),
    _a("materialaufwand", "Materialaufwand (Kostenarten)",
       "Materialaufwand laut Anhang (Aufwand nach Kostenarten). Nicht Umsatzkosten, nicht Vertriebskosten.",
       "ROI-Baum (Detail)", ("materialaufwand", "aufwendungen nach kostenarten", "cost of materials"),
       scope=SCOPE_OPTIONAL),
    _a("personalaufwand", "Personalaufwand", "Personalaufwand gesamt laut Anhang.", "ROI-Baum (Detail)",
       ("personalaufwand", "personalaufwendungen", "personnel expenses"), scope=SCOPE_OPTIONAL),
    _a("planmaessige_afa", "Planmäßige Abschreibungen",
       "Planmäßige Abschreibungen laut Anhang (Kostenarten), ohne außerplanmäßige Wertminderungen.",
       "ROI-Baum (Detail)", ("abschreibungen", "kostenarten"), scope=SCOPE_OPTIONAL),
    _a("wertminderungen_av", "Wertminderungen auf Anlagevermögen",
       "Außerplanmäßige Wertminderungsaufwendungen auf Anlagevermögen/Nutzungsrechte des Jahres laut Anhang.",
       "Bereinigung -> C", ("wertminderung", "impairment", "außerplanmäßig")),
    _a("wertaufholungen_av", "Wertaufholungen auf Anlagevermögen",
       "Wertaufholungen/Zuschreibungen auf Anlagevermögen des Jahres laut Anhang.", "Bereinigung -> D",
       ("wertaufholung", "zuschreibung", "reversal")),
    _a("wertminderung_vorraete", "Wertminderung auf Vorräte (Jahresbewegung)",
       "GuV-wirksamer Aufwand (+) bzw. Ertrag aus Reduzierung (−) der Wertminderung auf Vorräte des Jahres laut Anhang. "
       "Nicht: Differenz zweier Wertberichtigungsbestände.", "Bereinigung C/D",
       ("vorräte", "wertminderung", "wertberichtigung", "inventories")),
    _a("ertrag_aufloesung_rst", "Erträge aus Auflösung von Rückstellungen",
       "Erträge aus der Auflösung von Rückstellungen bzw. abgegrenzten Schulden laut Anhang (sonstige betriebliche Erträge).",
       "Bereinigung -> D", ("auflösung", "rückstellungen", "sonstige betriebliche erträge")),
    _a("ertrag_anlagenabgang", "Erträge aus Abgang von Anlagevermögen",
       "Gewinne/Erträge aus dem Abgang von Anlagevermögen laut Anhang.", "Bereinigung -> C",
       ("abgang", "anlagevermögen", "veräußerung", "sonstige betriebliche erträge")),
    _a("ertrag_einmalig", "Einmalige/periodenfremde Erträge",
       "Ausdrücklich als einmalig, periodenfremd oder außergewöhnlich bezeichnete Erträge laut Anhang (z. B. Erträge "
       "aus Übergangsdienstleistungen, Versicherungserstattungen).", "Bereinigung -> C (mehrdeutig)",
       ("einmalig", "übergangsdienstleistung", "periodenfremd", "sonstige betriebliche erträge")),
    _a("aufwand_einmalig", "Einmal-/Abgangsaufwendungen",
       "Betriebliche Aufwendungen, die der Anhang ausdrücklich als Einmaleffekte oder Abgangsverluste beschreibt "
       "(z. B. übrige betriebliche Aufwendungen mit entsprechender Erläuterung).", "Bereinigung -> C (mehrdeutig)",
       ("einmal", "abgang", "übrige betriebliche aufwendungen", "sonstige betriebliche aufwendungen")),
    _a("dividendensumme", "Dividendensumme (Vorschlag für das Geschäftsjahr)",
       "Für das Geschäftsjahr vorgeschlagene Dividendensumme insgesamt (Gewinnverwendungsvorschlag), nicht die im Jahr "
       "gezahlte Vorjahresdividende.", "Kürzung EK (vorrangig)",
       ("dividende", "gewinnverwendung", "ausschüttung", "dividend")),
    _a("dividende_je_aktie", "Dividende je Stammaktie (Vorschlag)",
       "Für das Geschäftsjahr vorgeschlagene Dividende je (Stamm-)Aktie in EUR.", "Kürzung EK (Ersatz)",
       ("dividende je", "dividend per share"), kind=KIND_PER_SHARE, statement="Aktie"),
    _a("aktienanzahl_mio", "Dividendenberechtigte Stammaktien (Mio. Stück)",
       "Anzahl der ausstehenden bzw. dividendenberechtigten (Stamm-)Aktien ohne eigene Aktien, in Mio. Stück.",
       "Kürzung EK (Ersatz)", ("aktien", "anzahl", "ausstehend", "shares outstanding"), kind=KIND_COUNT,
       statement="Aktie"),
    _a("dividende_je_vorzugsaktie", "Dividende je Vorzugsaktie (Vorschlag)",
       "Vorgeschlagene Dividende je Vorzugsaktie in EUR. Nicht anwendbar, wenn es keine Vorzugsaktien gibt.",
       "Kürzung EK (Ersatz, zweite Gattung)", ("vorzugsaktie", "preferred share"), kind=KIND_PER_SHARE,
       statement="Aktie"),
    _a("aktienanzahl_vorzug_mio", "Dividendenberechtigte Vorzugsaktien (Mio. Stück)",
       "Anzahl dividendenberechtigter Vorzugsaktien ohne eigene Aktien, in Mio. Stück. Nicht anwendbar ohne Vorzugsaktien.",
       "Kürzung EK (Ersatz, zweite Gattung)", ("vorzugsaktien", "preferred shares"), kind=KIND_COUNT,
       statement="Aktie"),
    # ---------------- Stille Reserven/Lasten bei Finanzinstrumenten (Pflichtschritt der Datenaufbereitung) ----------
    _a("finverb_lang_buchwert", "Langfristige Finanzverbindlichkeiten (fortgeführte AK): Buchwert",
       "Buchwert der langfristigen finanziellen Verbindlichkeiten, die zu fortgeführten Anschaffungskosten bewertet "
       "werden (v. a. Anleihen, Schuldscheindarlehen, Bankverbindlichkeiten), laut Anhangtabelle zu Buchwerten und "
       "beizulegenden Zeitwerten der Finanzinstrumente (IFRS 7). Ohne Leasingverbindlichkeiten und ohne Verbindlichkeiten "
       "aus Lieferungen und Leistungen. Nennt der Anhang nur eine Summe ohne Fristigkeit, diese Summe hier erfassen und "
       "die kurzfristigen Angaben als nicht separat führen.", "Stille Reserven/Lasten (Pflicht)",
       ("beizulegender zeitwert", "buchwert", "anleihen", "finanzielle verbindlichkeiten", "fortgeführte anschaffungskosten",
        "fair value")),
    _a("finverb_lang_zeitwert", "Langfristige Finanzverbindlichkeiten (fortgeführte AK): beizulegender Zeitwert",
       "Beizulegender Zeitwert derselben langfristigen finanziellen Verbindlichkeiten wie beim Buchwert (gleiche Zeile "
       "bzw. gleiche Abgrenzung der Anhangtabelle).", "Stille Reserven/Lasten (Pflicht)",
       ("beizulegender zeitwert", "buchwert", "anleihen", "finanzielle verbindlichkeiten", "fair value")),
    _a("finverb_kurz_buchwert", "Kurzfristige Finanzverbindlichkeiten (fortgeführte AK): Buchwert",
       "Buchwert der kurzfristigen finanziellen Verbindlichkeiten zu fortgeführten Anschaffungskosten (z. B. "
       "kurzfristiger Teil von Anleihen, kurzfristige Bankverbindlichkeiten) laut Anhangtabelle zu Buchwerten und "
       "beizulegenden Zeitwerten. Ohne Leasing und ohne Verbindlichkeiten aus Lieferungen und Leistungen. Nicht separat, "
       "wenn der Anhang nur eine Gesamtsumme nennt.", "Stille Reserven/Lasten (Pflicht)",
       ("beizulegender zeitwert", "buchwert", "kurzfristige finanzverbindlichkeiten", "anleihen", "fair value")),
    _a("finverb_kurz_zeitwert", "Kurzfristige Finanzverbindlichkeiten (fortgeführte AK): beizulegender Zeitwert",
       "Beizulegender Zeitwert derselben kurzfristigen finanziellen Verbindlichkeiten wie beim Buchwert.",
       "Stille Reserven/Lasten (Pflicht)",
       ("beizulegender zeitwert", "buchwert", "kurzfristige finanzverbindlichkeiten", "fair value")),
    _a("finverm_ac_buchwert", "Finanzielle Vermögenswerte (fortgeführte AK): Buchwert",
       "Buchwert der finanziellen Vermögenswerte zu fortgeführten Anschaffungskosten, für die der Anhang einen "
       "beizulegenden Zeitwert angibt (ohne Zahlungsmittel und ohne Forderungen aus Lieferungen und Leistungen). "
       "Erklärt der Anhang, dass der Buchwert eine angemessene Näherung des beizulegenden Zeitwerts ist (IFRS 7.29), "
       "als nicht anwendbar mit Beleg erfassen.", "Stille Reserven/Lasten (Pflicht)",
       ("beizulegender zeitwert", "buchwert", "finanzielle vermögenswerte", "fortgeführte anschaffungskosten",
        "fair value")),
    _a("finverm_ac_zeitwert", "Finanzielle Vermögenswerte (fortgeführte AK): beizulegender Zeitwert",
       "Beizulegender Zeitwert derselben finanziellen Vermögenswerte wie beim Buchwert. Bei Näherung nach IFRS 7.29: "
       "nicht anwendbar mit Beleg.", "Stille Reserven/Lasten (Pflicht)",
       ("beizulegender zeitwert", "buchwert", "finanzielle vermögenswerte", "fair value")),
    _a("ergebnis_hyperinflation", "Ergebnis aus Hyperinflation (IAS 29)",
       "Ergebnis aus der Anwendung von IAS 29 (Rechnungslegung in Hochinflationsländern), insbesondere Gewinn bzw. "
       "Verlust aus der Nettoposition monetärer Posten, wie im Finanzergebnis bzw. Anhang ausgewiesen: Gewinn positiv, "
       "Verlust negativ. Nicht anwendbar, wenn das Unternehmen IAS 29 nicht anwendet.", "Erfolgsspaltung B -> D",
       ("hyperinflation", "ias 29", "hochinflation", "nettoposition"), scope=SCOPE_OPTIONAL),
    FieldDef("operativer_cashflow", "Operativer Cashflow", "Kapitalflussrechnung", KIND_FLOW, STAGE_MAIN, SCOPE_OPTIONAL,
             "Cashflow aus laufender/betrieblicher Tätigkeit laut Konzernkapitalflussrechnung. Nicht Free Cashflow.",
             "F10 (Erweiterung), Anzeige"),
    # ---------------- Erweiterungen (noch nicht umgesetzt) ----------------
    _a("sachanlagen_ak_hk", "Sachanlagen: historische AK/HK (31.12.)",
       "Bruttowert der Sachanlagen laut Anlagenspiegel am Stichtag.", "F8, Z6 (Erweiterung)", ("anlagenspiegel",),
       scope=SCOPE_EXTENSION, kind=KIND_STOCK),
    _a("sachanlagen_kum_afa", "Sachanlagen: kumulierte Abschreibungen (31.12.)",
       "Kumulierte Abschreibungen der Sachanlagen laut Anlagenspiegel am Stichtag.", "F8 (Erweiterung)",
       ("anlagenspiegel",), scope=SCOPE_EXTENSION, kind=KIND_STOCK),
]

FIELD_BY_ID: dict[str, FieldDef] = {f.field_id: f for f in FIELD_CATALOG}

# Ältere bzw. unternehmensspezifische Namen -> stabile ID (keine Parallelführung)
ALIASES: dict[str, str] = {
    "umsatzerloese": "umsatz",
    "operatives_ergebnis": "betriebsergebnis",
    "kurzfristige_schulden": "kurzfr_passiva",
    "kurzfristige_vermoegenswerte": "kurzfr_aktiva",
    "ertrag_uebergangsdienstleistung": "ertrag_einmalig",
    "uebrige_betr_aufwendungen": "aufwand_einmalig",
    "eurobond_lang_buchwert": "finverb_lang_buchwert",
    "eurobond_lang_zeitwert": "finverb_lang_zeitwert",
    "eurobond_kurz_buchwert": "finverb_kurz_buchwert",
    "eurobond_kurz_zeitwert": "finverb_kurz_zeitwert",
}

# Feld-IDs, die nicht in den Katalog übernommen, sondern anders abgebildet werden
SPECIAL_SOURCE_FIELDS = {
    "umsatz_vorjahr": "wird als umsatz des Vorjahres geführt (kein Parallelfeld)",
    "sachanlagen_zugaenge": "nur Erweiterung Z6/Z7, nicht im Katalog",
    "sachanlagen_abgaenge_rbw": "nur Erweiterung Z6/Z7, nicht im Katalog",
    "sachanlagen_afa_jahr": "nur Erweiterung Z7, nicht im Katalog",
}


def canonical_id(field_id: str) -> str:
    return ALIASES.get(field_id, field_id)


def fields_for_stage(stage: str, include_extensions: bool = False) -> list[FieldDef]:
    return [f for f in FIELD_CATALOG if f.stage == stage and (include_extensions or f.scope != SCOPE_EXTENSION)]


def extraction_fields(include_extensions: bool = False) -> list[FieldDef]:
    return [f for f in FIELD_CATALOG if include_extensions or f.scope != SCOPE_EXTENSION]
