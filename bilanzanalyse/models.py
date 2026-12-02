"""Datenmodell eines Analysefalls.

Ein Analysefall (`AnalysisCase`) gehört genau zu einem hochgeladenen Dokument
und genau zu einer Streamlit-Sitzung. Originalwerte und Korrekturen werden
getrennt gespeichert; der wirksame Wert ergibt sich aus `effective_value`.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Optional

# --------------------------------------------------------------------------
# Feldkatalog: kleiner erster Umfang an Rohpositionen.
# Die Beschreibung wird auch im Extraktionsprompt verwendet und muss
# fachlich abgrenzen, welche Position gemeint ist (keine Gleichsetzung
# unterschiedlicher Positionen).
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class FieldDef:
    field_id: str
    name: str
    statement: str  # Bilanz / GuV / Kapitalflussrechnung
    description: str


FIELD_CATALOG: list[FieldDef] = [
    FieldDef(
        "bilanzsumme",
        "Bilanzsumme",
        "Bilanz",
        "Summe der Aktiva bzw. Summe der Passiva der Konzernbilanz "
        "(z. B. 'Aktiva insgesamt', 'Summe Aktiva', 'Bilanzsumme', 'Total assets').",
    ),
    FieldDef(
        "eigenkapital",
        "Eigenkapital",
        "Bilanz",
        "Gesamtes Konzern-Eigenkapital einschließlich nicht beherrschender Anteile, "
        "wie in der Bilanz als Summe ausgewiesen ('Eigenkapital', 'Summe Eigenkapital', 'Total equity'). "
        "Nicht: Eigenkapital nur der Aktionäre des Mutterunternehmens, falls eine Gesamtsumme existiert.",
    ),
    FieldDef(
        "kurzfristige_vermoegenswerte",
        "Kurzfristige Vermögenswerte",
        "Bilanz",
        "Summe der kurzfristigen Vermögenswerte laut Konzernbilanz ('Kurzfristige Vermögenswerte', 'Current assets').",
    ),
    FieldDef(
        "kurzfristige_schulden",
        "Kurzfristige Schulden",
        "Bilanz",
        "Summe der kurzfristigen Schulden/Verbindlichkeiten laut Konzernbilanz "
        "('Kurzfristige Schulden', 'Kurzfristige Verbindlichkeiten', 'Current liabilities').",
    ),
    FieldDef(
        "umsatzerloese",
        "Umsatzerlöse",
        "GuV",
        "Umsatzerlöse laut Konzern-Gewinn- und Verlustrechnung ('Umsatzerlöse', 'Umsatz', 'Revenue', 'Sales').",
    ),
    FieldDef(
        "operatives_ergebnis",
        "Berichtetes operatives Ergebnis",
        "GuV",
        "Das in der Konzern-GuV selbst ausgewiesene operative Ergebnis "
        "('Betriebliches Ergebnis (EBIT)', 'Operatives Ergebnis', 'EBIT', 'Operating profit'). "
        "Nur verwenden, wenn die GuV genau eine solche Zeile eindeutig ausweist. "
        "Nicht: bereinigtes EBIT aus dem Lagebericht, EBITDA, Ergebnis vor Steuern.",
    ),
    FieldDef(
        "operativer_cashflow",
        "Operativer Cashflow",
        "Kapitalflussrechnung",
        "Cashflow aus laufender Geschäftstätigkeit laut Konzernkapitalflussrechnung "
        "('Cashflow aus laufender Geschäftstätigkeit', 'Mittelzufluss aus betrieblicher Tätigkeit', "
        "'Cash flows from operating activities'). Nicht: Free Cashflow.",
    ),
]

FIELD_BY_ID = {f.field_id: f for f in FIELD_CATALOG}

# --------------------------------------------------------------------------
# Status
# --------------------------------------------------------------------------
STATUS_AUTO = "auto"          # automatisch extrahiert, nicht manuell geprüft
STATUS_MANUAL = "manuell"     # manuell geändert bzw. ergänzt
STATUS_MISSING = "fehlt"      # nicht verfügbar
STATUS_UNCLEAR = "unklar"     # extrahiert, aber technische Fundstelle/Zuordnung unsicher

STATUS_LABELS = {
    STATUS_AUTO: "Automatisch extrahiert – nicht manuell geprüft",
    STATUS_MANUAL: "Manuell geändert",
    STATUS_MISSING: "Nicht verfügbar",
    STATUS_UNCLEAR: "Unklar – bitte prüfen",
}
STATUS_SHORT = {
    STATUS_AUTO: "automatisch",
    STATUS_MANUAL: "manuell geändert",
    STATUS_MISSING: "nicht verfügbar",
    STATUS_UNCLEAR: "unklar",
}
STATUS_COLORS = {  # Bearbeitungs-/Verfügbarkeitsstatus, keine Bewertung
    STATUS_AUTO: "#2f6fdf",
    STATUS_MANUAL: "#7a3fd1",
    STATUS_MISSING: "#8a94a6",
    STATUS_UNCLEAR: "#d98c00",
}

# Technische Fundstellenprüfung (ersetzt keine fachliche Prüfung)
CHECK_FOUND = "Fundstelle im PDF-Text gefunden"
CHECK_PARTIAL = "Zahl gefunden, Bezeichnung nicht"
CHECK_NOT_FOUND = "Fundstelle nicht gefunden"
CHECK_NONE = "nicht geprüft"

# Modus des Analysefalls
MODE_AI = "ki"
MODE_TEST = "test"
MODE_FRAME_ONLY = "nur_rahmen"  # PDF gelesen, aber keine Wertextraktion (z. B. ohne API-Zugang)

MODE_LABELS = {
    MODE_AI: "KI-Extraktion aus dem hochgeladenen PDF",
    MODE_TEST: "TESTDATENSATZ (simuliert, keine echten Unternehmenszahlen)",
    MODE_FRAME_ONLY: "Nur Berichtsrahmen erkannt – noch keine Werte extrahiert",
}


@dataclass
class MetaField:
    """Eine Angabe zum Berichtsrahmen mit Herkunft und Unsicherheit."""

    key: str
    label: str
    value: Optional[str] = None
    source: str = "nicht erkannt"  # Heuristik / KI / manuell / Testdatensatz
    uncertain: bool = True
    note: str = ""


META_KEYS = [
    ("company", "Unternehmen"),
    ("statement_type", "Abschlussart"),
    ("standard", "Rechnungslegungsstandard"),
    ("fiscal_year", "Geschäftsjahr"),
    ("comparison_years", "Vergleichsjahre"),
    ("currency", "Währung"),
    ("unit", "Einheit"),
    ("pl_method", "GuV-Verfahren"),
]


def empty_meta() -> dict[str, MetaField]:
    return {k: MetaField(key=k, label=lbl) for k, lbl in META_KEYS}


@dataclass
class ExtractedValue:
    field_id: str
    fiscal_year: Optional[int]
    label_original: Optional[str] = None
    value_original: Optional[float] = None
    value_as_printed: Optional[str] = None
    currency: Optional[str] = None
    unit: Optional[str] = None
    pdf_page: Optional[int] = None  # 1-basiert
    printed_page: Optional[str] = None
    evidence: Optional[str] = None
    source: str = ""  # z. B. "KI (claude-opus-5-5)" oder "Testdatensatz"
    status: str = STATUS_AUTO
    evidence_check: str = CHECK_NONE
    note: str = ""  # Hinweis der Extraktion
    corrected_value: Optional[float] = None
    correction_reason: str = ""
    corrected_at: Optional[str] = None
    status_before_correction: Optional[str] = None

    @property
    def key(self) -> str:
        return f"{self.field_id}|{self.fiscal_year}"

    @property
    def field_name(self) -> str:
        f = FIELD_BY_ID.get(self.field_id)
        return f.name if f else self.field_id

    @property
    def effective_value(self) -> Optional[float]:
        if self.corrected_value is not None:
            return self.corrected_value
        if self.status == STATUS_MISSING:
            return None
        return self.value_original

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class AnalysisCase:
    case_id: str
    doc_hash: Optional[str]
    filename: str
    mode: str
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    page_count: int = 0
    printed_page_offset: Optional[int] = None
    meta: dict[str, MetaField] = field(default_factory=empty_meta)
    values: list[ExtractedValue] = field(default_factory=list)
    selected_pages: list[int] = field(default_factory=list)  # 1-basiert
    page_selection_info: list[dict] = field(default_factory=list)
    messages: list[tuple[str, str]] = field(default_factory=list)  # (level, text)
    extraction_runs: int = 0
    model_used: Optional[str] = None
    usage: dict = field(default_factory=dict)
    prep_notes: str = ""
    planned_adjustments: list[dict] = field(default_factory=list)
    change_log: list[dict] = field(default_factory=list)

    # ---- Abfragen -------------------------------------------------------
    def years(self) -> list[int]:
        return sorted({v.fiscal_year for v in self.values if v.fiscal_year is not None})

    def get(self, field_id: str, year: int) -> Optional[ExtractedValue]:
        for v in self.values:
            if v.field_id == field_id and v.fiscal_year == year:
                return v
        return None

    def latest_year(self) -> Optional[int]:
        fy = self.meta.get("fiscal_year")
        if fy and fy.value and str(fy.value).isdigit():
            return int(fy.value)
        ys = self.years()
        return ys[-1] if ys else None

    def status_counts(self) -> dict[str, int]:
        counts = {s: 0 for s in STATUS_LABELS}
        for v in self.values:
            counts[v.status] = counts.get(v.status, 0) + 1
        return counts

    def unit_label(self) -> str:
        cur = self.meta["currency"].value or "?"
        unit = self.meta["unit"].value or "?"
        return f"{unit} {cur}".strip()
