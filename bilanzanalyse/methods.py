"""Methodenprofil „Formelblatt 10.12.2026 mit Vorgaben vom 18.12.2026“.

Fachliche Grundlage: docs/fachlich/Formelblatt.md (Stand 10.12.2026), ergänzt um die schriftlichen Vorgaben des
Dozenten vom 18.12.2026 (Jahresendwerte statt Durchschnitten, eine einheitliche F2-Definition, verpflichtende
Ermittlung stiller Reserven/Lasten bei Finanzinstrumenten, Analysezeitraum = Geschäftsjahr des Berichts).
Die zusammengefasste Methodik steht an einer Stelle in `definitions.METHODOLOGY`.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class MethodProfile:
    profile_id: str
    name: str
    formula_version: str
    source: str
    status_note: str
    tolerance_balance: float = 2.0       # Summenkontrollen ±2 Mio. (Formelblatt Abschnitt 0)
    tolerance_split: float = 1.0         # A+B+C+D gegen EBT (Formelblatt Abschnitt 7 Nr. 4: exakt bzw. ±1)
    minority_missing_as_zero: bool = True  # Formelblatt Abschnitt 0 (mit Hinweis)
    hidden_reserves_mandatory: bool = True  # Vorgabe Dozent 18.12.2026
    stock_values: str = "jahresende"     # Vorgabe Dozent 18.12.2026: keine Durchschnittswerte
    days_per_year: int = 360
    decisions: tuple[str, ...] = field(default_factory=tuple)


PROFILE = MethodProfile(
    profile_id="formelblatt-2026-12-18",
    name="Formelblatt 10.12.2026 mit Vorgaben vom 18.12.2026",
    formula_version="FB-2026-12-18/app-2",
    source="docs/fachlich/Formelblatt.md (Stand 10.12.2026) und Vorgaben des Dozenten vom 18.12.2026",
    status_note=("Rechenregeln nach Formelblatt; wo die Vorgaben des Dozenten vom 18.12.2026 abweichen, gelten diese. "
                 "Ergänzende Arbeitsregeln sind als solche gekennzeichnet und werden vom Team geprüft."),
    decisions=(
        "Analysezeitraum: Geschäftsjahr des hochgeladenen Berichts und Vorjahr aus demselben Bericht",
        "Bestandsgrößen mit Jahresendwerten (keine Durchschnittswerte), auch beim Kundenziel F4",
        "Eine F2-Definition im gesamten Tool: monetäres UV einschließlich kurzfristiger Finanzanlagen / kurzfristiges FK "
        "einschließlich kurzfristiger Rückstellungen",
        "Stille Reserven/Lasten bei Finanzinstrumenten werden verpflichtend ermittelt; fehlende Angaben machen das "
        "Ergebnis vorläufig und werden nie als 0 behandelt",
        "F3 mit Konzernergebnis laut GuV; F3 zieht nur die flüssigen Mittel ab",
        "Dividendensumme vorrangig, sonst Dividende je Aktie × Aktienanzahl (kaufmännisch gerundet)",
        "Zinsaufwand einschließlich Leasingzinsen, nie Finanzaufwand insgesamt",
        "Vergleichsbranche wählt der Mensch; die App macht einen Vorschlag",
        "Umfang Version 1: F1–F5, E1–E5, ROI-Baum",
    ),
)

PROFILES = {PROFILE.profile_id: PROFILE, "formelblatt-2026-12-10": PROFILE}


def get_profile(profile_id: str | None) -> MethodProfile:
    return PROFILES.get(profile_id or "", PROFILE)


# --------------------------------------------------------------------------
# Standard-Umbuchungsregeln (Formelblatt Abschnitt 3, Tabelle „Umbuchungsregeln“)
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class ReclassRule:
    rule_id: str
    field_id: str
    issue: str
    to_pot: str          # "C", "D" oder "C/D" (vorzeichenabhängig)
    pl_area: str         # "ertrag" = in Betriebsleistung; "aufwand" = im Betriebsaufwand (ggf. saldiert)
    sign: str            # "ertrag": Beitrag +Wert; "aufwand": Beitrag −Wert; "netto": +Wert = Aufwand -> C, −Wert = Ertrag -> D
    ambiguous: bool
    reason: str
    from_pot: str = "A"


RECLASS_RULES: list[ReclassRule] = [
    ReclassRule("R-C-EINMAL", "ertrag_einmalig", "Einmalige/periodenfremde Erträge", "C", "ertrag", "ertrag", True,
                "Formelblatt Abschn. 3: einmalige Erträge nach C. Einmaligkeit muss aus dem Anhang belegt sein."),
    ReclassRule("R-C-ABGANG", "ertrag_anlagenabgang", "Erträge aus Abgang von Anlagevermögen", "C", "ertrag", "ertrag",
                False, "Formelblatt Abschn. 3: Liquidationserfolg nach C."),
    ReclassRule("R-D-RST", "ertrag_aufloesung_rst", "Erträge aus Auflösung von Rückstellungen/abgegrenzten Schulden",
                "D", "ertrag", "ertrag", False, "Formelblatt Abschn. 3: Bewertungserfolg nach D."),
    ReclassRule("R-C-IMPAIR", "wertminderungen_av", "Außerplanmäßige Wertminderungen auf AV/Nutzungsrechte", "C",
                "aufwand", "aufwand", False,
                "Außerplanmäßige Wertminderung als außerordentlicher Erfolg nach C (Formelblatt Abschn. 3; der Dozent "
                "lässt C/D offen, Topf A ändert sich nicht)."),
    ReclassRule("R-D-WAUF", "wertaufholungen_av", "Wertaufholungen auf AV (im Aufwand saldiert)", "D", "aufwand",
                "ertrag", False, "Formelblatt Abschn. 3: erhöht den Betriebsaufwand in A, positiv in D."),
    ReclassRule("R-C-EINMALAUFW", "aufwand_einmalig", "Einmal-/Abgangsaufwendungen laut Anhang", "C", "aufwand",
                "aufwand", True, "Formelblatt Abschn. 3: nur, wenn der Anhang sie als Einmaleffekte/Abgangsverluste "
                                 "beschreibt."),
    ReclassRule("R-CD-VORR", "wertminderung_vorraete", "Wertminderung auf Vorräte (Jahresbewegung)", "C/D", "aufwand",
                "netto", False, "Vorzeichenregel: Aufwand im Jahr -> C, Ertrag aus Reduzierung -> D (Formelblatt "
                                "Abschn. 3). Der Topf kann deshalb von Jahr zu Jahr wechseln."),
    ReclassRule("R-CD-FORD", "wertminderung_ford_netto", "Wertminderung auf Forderungen (netto)", "C/D", "aufwand",
                "netto", False, "Vorzeichenregel: Zuführung im Jahr -> C, Auflösung -> D (Formelblatt Abschn. 3). Der "
                                "Topf kann deshalb von Jahr zu Jahr wechseln."),
    ReclassRule("R-D-HYPER", "ergebnis_hyperinflation", "Ergebnis aus Hyperinflation (IAS 29)", "D", "finanz", "ertrag",
                False, "Bewertungseffekt aus der Inflationsanpassung ohne Zahlungsfluss -> D (wie Henkel-Excel; "
                       "Arbeitsregel, vom Team zu prüfen).", from_pot="B"),
]
RULE_BY_ID = {r.rule_id: r for r in RECLASS_RULES}

POT_LABELS = {
    "A": "A – ordentlicher Betriebserfolg",
    "B": "B – Finanz- und Verbunderfolg",
    "C": "C – außerordentlicher Erfolg / Liquidationserfolg",
    "D": "D – Bewertungserfolg",
}
POT_NOTE = ("A/B/C/D ist die bilanzanalytische Erfolgsspaltung nach der Vorlesung (Formelblatt Abschnitt 3), keine "
            "vorgeschriebene IFRS-GuV-Gliederung. Für die Kennzahlen zählen A und B.")
