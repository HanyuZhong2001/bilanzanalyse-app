"""Datenmodell eines Analysefalls.

Ein Analysefall (`AnalysisCase`) gehört zu genau einer Streamlit-Sitzung. Originalwerte
und Korrekturen werden getrennt gespeichert; der wirksame Wert ergibt sich aus
`effective_value`. Fachliche Entscheidungen über Umbuchungen (Erfolgsspaltung) und
stille Reserven werden getrennt von numerischen Rohdatenkorrekturen geführt.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Optional

from .fields import ALIASES, FIELD_BY_ID, FIELD_CATALOG, FieldDef  # noqa: F401  (Re-Export)

# --------------------------------------------------------------------------
# Bearbeitungsstatus eines Rohwerts (Herkunft/Prüfstand, keine Bewertung)
# --------------------------------------------------------------------------
STATUS_AUTO = "auto"          # automatisch extrahiert (Prüfstatus separat: confirmed_at)
STATUS_MANUAL = "manuell"     # manuell geändert bzw. ergänzt
STATUS_MISSING = "fehlt"      # nicht verfügbar
STATUS_UNCLEAR = "unklar"     # extrahiert, aber technische Fundstelle/Zuordnung/Einheit unsicher
STATUS_DEMO = "hinterlegt"    # hinterlegte Beispieldaten (Demofall), nicht aus PDF extrahiert
STATUS_TABLE = "tabelle"      # aus Excel-/CSV-/JSON-Datei importiert, nicht aus PDF extrahiert

STATUS_LABELS = {
    STATUS_AUTO: "Automatisch extrahiert (KI)",
    STATUS_DEMO: "Hinterlegte Beispieldaten – nicht aus PDF extrahiert",
    STATUS_TABLE: "Aus Datei importiert (Excel/CSV/JSON) – nicht aus PDF extrahiert",
    STATUS_MANUAL: "Manuell geändert",
    STATUS_UNCLEAR: "Unklar – bitte prüfen",
    STATUS_MISSING: "Nicht verfügbar",
}
STATUS_SHORT = {
    STATUS_AUTO: "automatisch",
    STATUS_DEMO: "hinterlegt",
    STATUS_TABLE: "aus Datei",
    STATUS_MANUAL: "manuell geändert",
    STATUS_UNCLEAR: "unklar",
    STATUS_MISSING: "nicht verfügbar",
}
STATUS_COLORS = {
    STATUS_AUTO: "#2f6fdf",
    STATUS_DEMO: "#0f7c8c",
    STATUS_TABLE: "#5b6b2f",
    STATUS_MANUAL: "#7a3fd1",
    STATUS_UNCLEAR: "#d98c00",
    STATUS_MISSING: "#8a94a6",
}

# --------------------------------------------------------------------------
# Verfügbarkeit (fachliche Bedeutung eines fehlenden oder vorhandenen Werts)
# --------------------------------------------------------------------------
AV_VALUE = "wert"                  # Betrag vorhanden (auch nachgewiesene Null)
AV_MISSING = "fehlt"               # nicht gefunden / nicht extrahiert – nicht 0
AV_NOT_SEPARATE = "nicht_separat"  # in einer anderen Position enthalten
AV_NOT_APPLICABLE = "nicht_anwendbar"  # Sachverhalt existiert nicht (z. B. keine Vorzugsaktien)
AV_ASSUMPTION = "annahme"          # ausdrücklich gesetzte Annahme (mit Begründung)

AVAILABILITY_LABELS = {
    AV_VALUE: "Wert vorhanden",
    AV_MISSING: "fehlt",
    AV_NOT_SEPARATE: "nicht separat ausgewiesen",
    AV_NOT_APPLICABLE: "nicht anwendbar",
    AV_ASSUMPTION: "Annahme",
}

# Technische Fundstellenprüfung (ersetzt keine fachliche Prüfung)
CHECK_ROW = "Betrag und Bezeichnung in derselben Textzeile gefunden"
CHECK_FOUND = "Betrag und Bezeichnung auf der Seite gefunden (Zeile nicht bestätigt)"
CHECK_PARTIAL = "Betrag gefunden, Bezeichnung nicht"
CHECK_NOT_FOUND = "Fundstelle nicht gefunden"
CHECK_NONE = "nicht geprüft"

# Art der menschlichen Prüfung eines Werts
CONFIRM_SINGLE = "einzeln"
CONFIRM_TEST = "testbetrieb"     # Sammelbestätigung nur für App-Tests, keine Einzelprüfung
CONFIRM_UNKNOWN = "unbekannt"    # älterer Export ohne Angabe der Prüfart
TEST_MARK = "(Testbetrieb)"

# Modus des Analysefalls
MODE_AI = "ki"
MODE_DEMO = "demo"
MODE_TEST = "test"
MODE_FRAME_ONLY = "nur_rahmen"  # PDF gelesen, aber (noch) keine Wertextraktion
MODE_IMPORT = "import"         # aus JSON-Datei geladen
MODE_TABLE = "tabelle"         # Rohwerte aus Excel-/CSV-/JSON-Datei importiert

MODE_LABELS = {
    MODE_AI: "KI-Extraktion aus dem hochgeladenen PDF",
    MODE_DEMO: "Demofall adidas 2024 – hinterlegte Beispieldaten (keine PDF-Extraktion)",
    MODE_TEST: "TESTDATENSATZ (simuliert, keine echten Unternehmenszahlen)",
    MODE_FRAME_ONLY: "Nur Berichtsrahmen erkannt – noch keine Werte extrahiert",
    MODE_IMPORT: "Aus JSON-Datei geladener Analysefall",
    MODE_TABLE: "Rohwerte aus Excel-, CSV- oder JSON-Datei importiert (keine PDF-Extraktion)",
}

# Status einer Umbuchung (Erfolgsspaltung)
RC_PROPOSED = "vorgeschlagen"
RC_ACCEPTED = "übernommen"
RC_REJECTED = "verworfen"
RC_STATUSES = [RC_PROPOSED, RC_ACCEPTED, RC_REJECTED]


@dataclass
class MetaField:
    """Eine Angabe zum Berichtsrahmen mit Herkunft und Unsicherheit."""

    key: str
    label: str
    value: Optional[str] = None
    source: str = "nicht erkannt"
    uncertain: bool = True
    note: str = ""
    confirmed: bool = False          # vom Menschen ausdrücklich bestätigt bzw. entschieden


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
class SourceDocument:
    doc_id: str          # kurze ID
    filename: str
    doc_hash: Optional[str]
    role: str            # "aktueller Bericht" / "Vorjahresbericht" / "hinterlegte Beispieldaten"
    page_count: int = 0
    fiscal_year: Optional[int] = None


@dataclass
class ExtractedValue:
    field_id: str
    fiscal_year: Optional[int]
    stichtag: Optional[str] = None          # bei Bestandswerten, z. B. "31.12.2024"
    label_original: Optional[str] = None
    value_original: Optional[float] = None  # Zahl in Originaleinheit (aus der Druckdarstellung geparst)
    value_as_printed: Optional[str] = None
    currency: Optional[str] = None          # Originalwährung
    unit: Optional[str] = None              # Originaleinheit (Mio., Tsd., Mrd., Einheiten, EUR je Aktie, Mio. Stück …)
    pdf_page: Optional[int] = None          # 1-basiert
    printed_page: Optional[str] = None
    evidence: Optional[str] = None
    source: str = ""                        # z. B. "KI (claude-opus-5-5, Prompt extraction_v2)"
    source_doc_id: Optional[str] = None
    source_doc_hash: Optional[str] = None
    source_filename: Optional[str] = None
    status: str = STATUS_AUTO
    availability: str = AV_VALUE
    contained_in: str = ""                  # bei "nicht separat": Sammelposition
    restated: bool = False                  # als angepasst gekennzeichneter Vorjahreswert
    evidence_check: str = CHECK_NONE
    note: str = ""
    corrected_value: Optional[float] = None
    correction_reason: str = ""
    corrected_at: Optional[str] = None
    status_before_correction: Optional[str] = None
    availability_before_correction: Optional[str] = None
    confirmed_by: str = ""                  # Mensch: „geprüft und übernommen“ (anhand der Fundstelle)
    confirmed_at: Optional[str] = None
    confirm_mode: str = ""                  # „einzeln“ / „testbetrieb“ (Sammelbestätigung) / „unbekannt“ (alter Export)
    correction_ref: str = ""                # Seite/Fundstelle einer manuellen Eingabe
    source_ref: str = ""                    # Fundstelle in Dateien: Blatt!Zelle, Zeile/Spalte oder JSON-Pfad

    @property
    def confirmed(self) -> bool:
        return self.confirmed_at is not None

    @property
    def checked_individually(self) -> bool:
        """Einzeln vom Menschen anhand der Fundstelle geprüft (keine Sammelbestätigung)."""
        return self.confirmed and self.confirm_mode == CONFIRM_SINGLE

    @property
    def confirmed_as_test(self) -> bool:
        return self.confirmed and self.confirm_mode == CONFIRM_TEST

    @property
    def location(self) -> str:
        """Fundstelle als Text (PDF-Seite bzw. Zelle/Pfad der Datei; bei manueller Eingabe deren Fundstelle)."""
        if self.correction_ref:
            return f"manuell: {self.correction_ref}"
        if self.source_ref:
            return self.source_ref
        if self.pdf_page:
            return f"PDF-S. {self.pdf_page}" + (f" (gedr. {self.printed_page})" if self.printed_page else "")
        return f"gedr. S. {self.printed_page}" if self.printed_page else ""

    @property
    def key(self) -> str:
        return f"{self.field_id}|{self.fiscal_year}"

    @property
    def fdef(self) -> Optional[FieldDef]:
        return FIELD_BY_ID.get(self.field_id)

    @property
    def field_name(self) -> str:
        f = self.fdef
        return f.name if f else self.field_id

    @property
    def effective_value(self) -> Optional[float]:
        """Wirksamer Wert in Originaleinheit. None bei fehlend/nicht separat/nicht anwendbar."""
        if self.corrected_value is not None:
            return self.corrected_value
        if self.availability in (AV_VALUE, AV_ASSUMPTION) and self.status != STATUS_MISSING:
            return self.value_original
        return None

    @property
    def is_proven_zero(self) -> bool:
        return self.effective_value == 0 and self.availability == AV_VALUE and bool(self.evidence or self.pdf_page
                                                                                       or self.source)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Reclassification:
    """Eintrag im Umbuchungsregister der Erfolgsspaltung (A/B/C/D).

    `amount` ist der vorzeichenbehaftete Ergebnisbeitrag (+ Ertrag, − Aufwand). Ist `field_id`
    gesetzt, wird der Betrag bei jeder Berechnung aus dem wirksamen Rohwert nach `rule`
    abgeleitet; Rohdatenkorrekturen wirken so automatisch, ohne die Entscheidung zu ändern.
    """

    rid: str
    year: int
    issue: str                      # Sachverhalt
    from_pot: str = "A"
    to_pot: str = "C"
    pl_area: str = "ertrag"         # ertrag / aufwand (im Aufwand saldiert) / finanz
    amount: Optional[float] = None  # manuell erfasster Ergebnisbeitrag (Mio.)
    field_id: Optional[str] = None
    rule: str = ""                  # Regel-ID des Methodenprofils
    evidence: str = ""
    reason: str = ""
    status: str = RC_PROPOSED
    overlap_group: str = ""
    origin: str = "manuell"         # Standardregel / manuell / Beispielzuordnung Demofall / KI-Vorschlag
    ambiguous: bool = False
    decided_at: Optional[str] = None
    decision_note: str = ""

    @property
    def method_deviation(self) -> bool:
        """Abweichung vom Regelwerk: manuelle Umbuchung, die nicht aus A nach C/D führt."""
        from .methods import RULE_BY_ID

        rule = RULE_BY_ID.get(self.rule)
        if rule is not None:
            return self.from_pot != rule.from_pot
        return self.from_pot != "A" or self.to_pot not in ("C", "D")


HR_LIABILITY = "Finanzverbindlichkeit"
HR_ASSET = "Finanzieller Vermögenswert"


@dataclass
class HiddenReserve:
    """Zusätzlich erfasstes Finanzinstrument mit stiller Reserve (+) bzw. Last (−).

    Die Pflichtermittlung erfolgt aus den Anhangfeldern (`finverb_*`, `finverm_ac_*`); hier stehen nur weitere,
    vom Menschen ergänzte Instrumente. Verbindlichkeit: Buchwert − Zeitwert; Vermögenswert: Zeitwert − Buchwert.
    """

    rid: str
    year: int
    label: str
    book_value: Optional[float] = None
    fair_value: Optional[float] = None
    maturity: str = "langfristig"   # langfristig / kurzfristig
    evidence: str = ""
    active: bool = True             # nur aktive Einträge werden angesetzt
    note: str = ""
    kind: str = HR_LIABILITY

    @property
    def amount(self) -> Optional[float]:
        if self.book_value is None or self.fair_value is None:
            return None
        if self.kind == HR_ASSET:
            return self.fair_value - self.book_value
        return self.book_value - self.fair_value


QUAL_SECTIONS = [
    ("bewertung", "Bewertung der Ergebnisse (Kennzahlen und ROI-Baum)"),
    ("bilanzpolitik", "Bilanzpolitik und auffällige Sachverhalte (optional)"),
    ("esg", "Wesentliche ESG-Aspekte (optional)"),
    ("wuerdigung", "Offene Fachfragen (optional)"),
]
QUAL_REQUIRED = "bewertung"

# Freigabe nach dem Vier-Augen-Prinzip (ohne Benutzerkonten)
WF_DRAFT = "Entwurf"
WF_REVIEW = "in Prüfung"
WF_RELEASED = "freigegeben"
WF_LIMITED = "mit Einschränkungen freigegeben"
WF_TEST = "Testfreigabe (Testbetrieb)"
RELEASE_STATUSES = (WF_RELEASED, WF_LIMITED, WF_TEST)
WF_QUERY = "Rückfrage"


@dataclass
class Workflow:
    editor: str = ""                       # bearbeitende Person
    reviewer: str = ""                     # prüfende Person
    status: str = WF_DRAFT
    checklist: dict[str, bool] = field(default_factory=dict)
    query_note: str = ""                   # Rückfrage an die bearbeitende Person
    released_fingerprint: Optional[str] = None
    released_at: Optional[str] = None
    history: list[dict] = field(default_factory=list)
    limitations: list[dict] = field(default_factory=list)  # Einschränkungen: {key, lücke, betroffen, begründung}
    limits_accepted: bool = False          # von der prüfenden Person ausdrücklich akzeptiert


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
    documents: list[SourceDocument] = field(default_factory=list)
    selected_pages: list[int] = field(default_factory=list)  # 1-basiert, Haupttabellen
    note_pages: list[int] = field(default_factory=list)      # 1-basiert, Anhangstellen
    page_selection_info: list[dict] = field(default_factory=list)
    messages: list[tuple[str, str]] = field(default_factory=list)  # (level, text)
    extraction_runs: int = 0
    extraction_log: list[dict] = field(default_factory=list)
    model_used: Optional[str] = None
    usage: dict = field(default_factory=dict)
    method_profile_id: str = "formelblatt-2026-12-18"
    reclassifications: list[Reclassification] = field(default_factory=list)
    hidden_reserves: list[HiddenReserve] = field(default_factory=list)
    industry_dataset: Optional[str] = None
    industry_confirmed: bool = False       # Vergleichsbranche vom Menschen gewählt (auch „kein passender Datensatz“)
    selected_metrics: list[str] = field(default_factory=list)  # leer = Kernumfang
    qualitative: dict[str, list[dict]] = field(default_factory=dict)
    prep_notes: str = ""
    change_log: list[dict] = field(default_factory=list)
    demo_info: dict = field(default_factory=dict)
    origin_mode: str = ""                  # ursprüngliche Datenquelle bei JSON-Übergabe (Demo/Test bleibt erkennbar)
    search_hints: dict = field(default_factory=dict)       # Suchhilfe je Feld (Note/Tabelle, Seiten dieser Datei)
    import_mapping: dict = field(default_factory=dict)     # bestätigte Zuordnung bei Excel-/CSV-/JSON-Import
    workflow: Workflow = field(default_factory=Workflow)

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
        if fy and fy.value and str(fy.value).strip().isdigit():
            return int(fy.value)
        ys = self.years()
        return ys[-1] if ys else None

    def analysis_years(self) -> list[int]:
        """Geschäftsjahr t und Vorjahr t−1 (Zeitvergleich laut Formelblatt)."""
        t = self.latest_year()
        if t is None:
            return []
        return [y for y in (t - 1, t) if y in self.years() or y == t]

    def status_counts(self) -> dict[str, int]:
        counts = {s: 0 for s in STATUS_LABELS}
        for v in self.values:
            counts[v.status] = counts.get(v.status, 0) + 1
        return counts

    def base_currency(self) -> Optional[str]:
        return self.meta["currency"].value

    def unit_label(self) -> str:
        cur = self.base_currency() or "?"
        return f"Mio. {cur}"

    @property
    def is_demo(self) -> bool:
        return MODE_DEMO in (self.mode, self.origin_mode)

    @property
    def is_test_data(self) -> bool:
        return MODE_TEST in (self.mode, self.origin_mode)
