"""Methodenprofil „Formelblatt 10.12.2026 – Arbeitsstand“.

Fachliche Grundlage: docs/fachlich/Formelblatt.md (Stand 10.12.2026).
- Abschnitte 2–7 sind dort „proposed“ (aus Emmas Analyse übernommen, Freigabe durch das Team offen).
- Abschnitt 8 (O-1 bis O-8) ist dort als „confirmed“ (Entscheidung Emma, 10.12.2026) geführt.
Das Profil ist ein transparent gekennzeichnetes Arbeitsprofil, keine Freigabe durch den Dozenten.
Ergänzende Arbeitsregeln dieser App (z. B. Restgrößen, IFRS 5) sind in docs/decisions.md als
„proposed“ dokumentiert.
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
    hidden_reserves_user_only: bool = True  # O-4
    f4_mode: str = "durchschnitt_mit_ersatz"  # O-3
    days_per_year: int = 360
    decisions: tuple[str, ...] = field(default_factory=tuple)


PROFILE = MethodProfile(
    profile_id="formelblatt-2026-12-10",
    name="Formelblatt 10.12.2026 – Arbeitsstand",
    formula_version="FB-2026-12-10/app-1",
    source="docs/fachlich/Formelblatt.md (Stand 10.12.2026), Abschnitte 0–8",
    status_note=("Arbeitsprofil: Regeln der Abschnitte 2–7 sind im Formelblatt „proposed“, O-1 bis O-8 sind dort als "
                 "Entscheidungen vom 10.12.2026 geführt. Keine Freigabe durch den Dozenten; App-eigene Arbeitsregeln "
                 "siehe docs/decisions.md."),
    decisions=(
        "O-1 F3 mit Konzernergebnis laut GuV",
        "O-2 F3 zieht nur flüssige Mittel ab",
        "O-3 F4 als Durchschnitt, Stichtag nur als gekennzeichneter Ersatz",
        "O-4 stille Reserven nur als Nutzereingabe",
        "O-5 Dividendensumme vorrangig, sonst je Aktie × Anzahl (gerundet)",
        "O-6 Zinsaufwand inkl. Leasingzinsen, nie Finanzaufwand insgesamt",
        "O-7 Branche wählt die Nutzerin",
        "O-8 Umfang: F1–F5, E1–E5, ROI-Baum",
    ),
)

PROFILES = {PROFILE.profile_id: PROFILE}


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


RECLASS_RULES: list[ReclassRule] = [
    ReclassRule("R-C-EINMAL", "ertrag_einmalig", "Einmalige/periodenfremde Erträge", "C", "ertrag", "ertrag", True,
                "Formelblatt Abschn. 3: einmalige Erträge nach C. Einmaligkeit muss aus dem Anhang belegt sein."),
    ReclassRule("R-C-ABGANG", "ertrag_anlagenabgang", "Erträge aus Abgang von Anlagevermögen", "C", "ertrag", "ertrag",
                False, "Formelblatt Abschn. 3: Liquidationserfolg nach C."),
    ReclassRule("R-D-RST", "ertrag_aufloesung_rst", "Erträge aus Auflösung von Rückstellungen/abgegrenzten Schulden",
                "D", "ertrag", "ertrag", False, "Formelblatt Abschn. 3: Bewertungserfolg nach D."),
    ReclassRule("R-C-IMPAIR", "wertminderungen_av", "Außerplanmäßige Wertminderungen auf AV/Nutzungsrechte", "C",
                "aufwand", "aufwand", False,
                "Formelblatt Abschn. 3: Impairment nach C (Dozent lässt C/D offen; A ändert sich nicht)."),
    ReclassRule("R-D-WAUF", "wertaufholungen_av", "Wertaufholungen auf AV (im Aufwand saldiert)", "D", "aufwand",
                "ertrag", False, "Formelblatt Abschn. 3: erhöht den Betriebsaufwand in A, positiv in D."),
    ReclassRule("R-C-EINMALAUFW", "aufwand_einmalig", "Einmal-/Abgangsaufwendungen laut Anhang", "C", "aufwand",
                "aufwand", True, "Formelblatt Abschn. 3: nur, wenn der Anhang sie als Einmaleffekte/Abgangsverluste "
                                 "beschreibt."),
    ReclassRule("R-CD-VORR", "wertminderung_vorraete", "Wertminderung auf Vorräte (Jahresbewegung)", "C/D", "aufwand",
                "netto", False, "Formelblatt Abschn. 3: Aufwand -> C, Ertrag aus Reduzierung -> D."),
    ReclassRule("R-CD-FORD", "wertminderung_ford_netto", "Wertminderung auf Forderungen (netto)", "C/D", "aufwand",
                "netto", False, "Formelblatt Abschn. 3: Zuführung -> C, Auflösung -> D."),
]
RULE_BY_ID = {r.rule_id: r for r in RECLASS_RULES}

POT_LABELS = {
    "A": "A – ordentlicher Betriebserfolg",
    "B": "B – Finanz- und Verbunderfolg",
    "C": "C – außerordentlicher Erfolg / Liquidationserfolg",
    "D": "D – Bewertungserfolg",
}
POT_NOTE = ("A/B/C/D ist die bilanzanalytische Erfolgsspaltung des Kursprofils (Formelblatt Abschnitt 3), keine "
            "vorgeschriebene IFRS-GuV-Gliederung. Für die Kennzahlen zählen A und B.")
