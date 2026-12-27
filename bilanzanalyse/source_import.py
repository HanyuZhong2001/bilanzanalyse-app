"""Import von Unternehmensdateien (Excel, CSV, Rohdaten-JSON) über eine vom Menschen geprüfte Zuordnung.

Ablauf: Datei -> Inhalt erkennen (`detect_kind`) -> Tabellen und Positionen lesen (`read_source`) -> Vorschlag der
Zuordnung nach festen Bezeichnungsregeln (`suggest_mapping`, kein Sprachmodell) -> Mensch prüft/korrigiert Zuordnung,
Jahre und Einheit -> `build_case`.

- Es wird nichts still geraten: Ein Vorschlag wird erst nach der Bestätigung zu einem Rohwert. Nicht zugeordnete Felder
  gelten als fehlend (nicht 0).
- Fundstelle bleibt je Wert erhalten: Excel = Blatt und Zelle, CSV = Zeile und Spalte, JSON = Pfad.
- Leere Zelle, Strich, gedruckte Null und „nicht anwendbar“ werden unterschieden.
- Dateien sind Daten: Makros, Formeln und Skripte werden nicht ausgeführt (openpyxl liest nur gespeicherte Werte).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from typing import Any, Optional

import openpyxl
from openpyxl.utils import get_column_letter

from .calc.inputs import Inputs
from .calc.split import propose_standard_reclasses
from .fields import FIELD_BY_ID, KIND_COUNT, KIND_PER_SHARE, KIND_STOCK, extraction_fields
from .models import (
    AV_MISSING,
    AV_NOT_APPLICABLE,
    AV_NOT_SEPARATE,
    MODE_TABLE,
    STATUS_MISSING,
    STATUS_TABLE,
    STATUS_UNCLEAR,
    AnalysisCase,
    ExtractedValue,
    SourceDocument,
    empty_meta,
)
from .numbers import DASHES, detect_decimal_convention, parse_number
from .units import normalize_unit_text

KIND_PDF = "pdf"
KIND_XLSX = "xlsx"
KIND_CSV = "csv"
KIND_TEMPLATE = "vorlage"      # Excel/CSV im Vorlagenformat der App (Spalte „feld_id“)
KIND_CASE_JSON = "fall_json"   # von der App exportierter Analysefall
KIND_RAW_JSON = "roh_json"     # Rohdaten-JSON ohne Analysefall-Status

KIND_LABELS = {
    KIND_PDF: "Geschäftsbericht als PDF",
    KIND_XLSX: "Excel-Datei mit Unternehmenstabellen",
    KIND_CSV: "CSV-Datei mit Unternehmensdaten",
    KIND_TEMPLATE: "ausgefüllte Vorlage der App",
    KIND_CASE_JSON: "Analysefall der App (JSON)",
    KIND_RAW_JSON: "Rohdaten-JSON (kein Analysefall)",
}
SUPPORTED_TEXT = ("Unterstützt werden: Geschäftsbericht als PDF, Excel (.xlsx), CSV, Rohdaten-JSON mit Bezeichnungen, "
                  "Jahren und Beträgen sowie der von der App exportierte Analysefall (JSON).")

MAX_ROWS, MAX_COLS = 5000, 120
MAX_BYTES = 60_000_000


class SourceProblem(Exception):
    """Datei nicht verwendbar – Meldung nennt Dateiart, Unterstütztes und nächsten Schritt."""


# --------------------------------------------------------------------------- Dateiart
def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise SourceProblem("Zeichenkodierung der Datei nicht erkannt. Bitte als UTF-8 speichern und erneut hochladen.")


def _load_json(data: bytes) -> Any:
    try:
        return json.loads(_decode(data))
    except json.JSONDecodeError as exc:
        raise SourceProblem(f"Die Datei ist als JSON nicht lesbar (Zeile {exc.lineno}, Spalte {exc.colno}). "
                            "Bitte die Datei neu exportieren oder die Stelle in einem Texteditor korrigieren.") from exc


def detect_kind(data: bytes, filename: str) -> str:
    """Dateiart nach dem Inhalt (nicht nur nach der Endung)."""
    name = (filename or "").lower()
    if not data:
        raise SourceProblem("Die Datei ist leer. Bitte eine andere Datei wählen.")
    if data.lstrip()[:5].startswith(b"%PDF"):
        return KIND_PDF
    if data[:4] == b"PK\x03\x04":
        try:
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001 – ZIP, aber keine Excel-Mappe
            raise SourceProblem("Die Datei ist ein ZIP-Archiv, aber keine lesbare Excel-Datei. " + SUPPORTED_TEXT) from exc
        try:
            for ws in wb.worksheets:
                first = next(ws.iter_rows(max_row=1, values_only=True), ()) or ()
                if any(str(c).strip().lower() == "feld_id" for c in first if c is not None):
                    return KIND_TEMPLATE
        finally:
            wb.close()
        return KIND_XLSX
    if data[:4] == b"\xd0\xcf\x11\xe0":
        raise SourceProblem("Das ist eine Excel-Datei im alten Format (.xls) oder eine passwortgeschützte Datei. Bitte in "
                            "Excel ohne Kennwort als „Excel-Arbeitsmappe (.xlsx)“ speichern und erneut hochladen.")
    text = _decode(data[:200_000]) if not name.endswith(".json") else _decode(data)
    if name.endswith(".json") or text.lstrip()[:1] in "{[":
        obj = _load_json(data)
        if isinstance(obj, dict) and (str(obj.get("schema", "")).startswith("bilanzanalyse-fall")
                                      or (isinstance(obj.get("fall"), dict) and "values" in obj["fall"])):
            return KIND_CASE_JSON
        return KIND_RAW_JSON
    if "\x00" in text:
        raise SourceProblem("Dateiart nicht erkannt. " + SUPPORTED_TEXT)
    head = text.splitlines()[0].lower() if text.strip() else ""
    if re.search(r'(^|[;,\t"])feld_id("|;|,|\t|$)', head):
        return KIND_TEMPLATE
    if name.endswith((".csv", ".txt", ".tsv")):
        return KIND_CSV
    if name.endswith(".pdf"):
        raise SourceProblem("Die Datei endet auf .pdf, ist aber keine gültige PDF-Datei. Bitte den Bericht neu "
                            "herunterladen oder als PDF speichern.")
    raise SourceProblem("Dateiart nicht erkannt. " + SUPPORTED_TEXT)


# --------------------------------------------------------------------------- Struktur
@dataclass
class Cell:
    raw: Any
    ref: str       # Blatt!Zelle / Zeile n, Spalte m / JSON-Pfad


@dataclass
class Column:
    col_id: str
    header: str
    year: Optional[int]
    qualifier: str = ""


@dataclass
class Row:
    label: str
    section: str
    cells: dict[str, Cell]


@dataclass
class RawTable:
    table_id: str
    name: str                       # Blatt bzw. Abschnitt
    title: str
    columns: list[Column] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)
    unit: Optional[str] = None
    currency: Optional[str] = None
    statement: str = "Anhang"       # Bilanz / GuV / Kapitalflussrechnung / Anhang
    excluded: str = ""              # Grund, warum die Tabelle nicht verwendet wird (z. B. HGB-Einzelabschluss)


@dataclass
class RawItem:
    item_id: str
    table_id: str
    table_name: str
    statement: str
    label: str
    section: str
    qualifier: str
    values: dict[int, Cell]
    unit: Optional[str]
    currency: Optional[str]

    def display(self, years: tuple[int, ...] = ()) -> str:
        vals = " | ".join(f"{y}: {cell_text(self.values[y].raw) or 'leer'}" for y in sorted(self.values, reverse=True)
                          if not years or y in years)
        head = self.label + (f" – {self.qualifier}" if self.qualifier else "")
        sec = f"{self.section} › " if self.section else ""
        ref = next(iter(self.values.values())).ref
        return f"{sec}{head} [{vals}] · {ref}"


@dataclass
class RawSource:
    kind: str
    filename: str
    doc_hash: str
    tables: list[RawTable]
    hints: dict[str, str] = field(default_factory=dict)   # Angaben zum Berichtsrahmen aus der Datei
    notes: list[str] = field(default_factory=list)
    convention: str = "de"

    def years(self) -> list[int]:
        return sorted({c.year for t in self.tables if not t.excluded for c in t.columns if c.year})


def cell_text(x: Any) -> str:
    if x is None:
        return ""
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    if isinstance(x, float):
        return repr(round(x, 6)).replace(".", ",")
    return re.sub(r"\s+", " ", str(x).replace("\xa0", " ")).strip()


C_EMPTY, C_DASH, C_NA, C_NOTSEP, C_NUM, C_TEXT = "leer", "strich", "nicht anwendbar", "nicht separat", "zahl", "text"
_NA = re.compile(r"^(nicht anwendbar|n\s*/\s*a|n\.\s?a\.|entfällt|not applicable)$", re.I)


def classify_cell(raw: Any, convention: str = "de") -> tuple[str, Optional[float]]:
    if isinstance(raw, bool):
        return C_TEXT, None
    if isinstance(raw, (int, float)):
        return (C_EMPTY, None) if raw != raw else (C_NUM, float(raw))
    txt = cell_text(raw)
    if not txt:
        return C_EMPTY, None
    if txt in ("-", *DASHES):
        return C_DASH, None
    if _NA.match(txt):
        return C_NA, None
    if re.search(r"nicht (separat|gesondert)|enthalten in", txt, re.I):
        return C_NOTSEP, None
    if re.fullmatch(r"[(\-–—−‒+]?\s*[\d.,'\s]*\d\s*\)?\s*(€|eur|mio\.?|tsd\.?|%)?", txt, re.I):
        num = parse_number(txt, convention)
        return (C_NUM, num + 0.0) if num is not None else (C_TEXT, None)
    return C_TEXT, None


# --------------------------------------------------------------------------- Tabellen erkennen
YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_LABEL_HEAD = re.compile(r"position|posten|bezeichnung|angabe|mio|tsd|teur|mrd|eur|€|^jahr|label|item|^in |anhang|"
                         r"erläuterung|aktiva|passiva|^$", re.I)
_UNIT_TEXT = re.compile(r"mio\.?|million|tsd\.?|tausend|teur|t€|mrd\.?|milliard|€ ?m\b|eur ?m\b|\bin (euro|eur|€)", re.I)
_HGB = re.compile(r"\bhgb\b|handelsgesetz|einzelabschluss|jahresabschluss der", re.I)
_GROUP = re.compile(r"konzern|ifrs|consolidated|315e|\bcfs\b", re.I)
_CLOSING = re.compile(r"^(stand|buchwerte?|nettobuchwerte?|zum)?\s*(am|zum)?\s*31\.?\s*(12|dez)", re.I)
STATEMENT_PATTERNS = [
    ("Kapitalflussrechnung", r"kapitalfluss|cash.?flow.?(rechnung|statement)|cash-?flows"),
    ("GuV", r"gewinn-?\s*und\s*-?\s*verlust|\bguv\b|income.?statement|stat-income|profit (or|and) loss"),
    ("Bilanz", r"bilanz(?!gewinn|ierung)|balance.?sheet|financial.?position|fin-position"),
]
_NOT_STATEMENT = re.compile(r"free.?cash|segment|gesamtergebnis|compr-income|comprehensive|quartal|mehrjahr|region|"
                            r"zehnjahr|total-assets|total-liab|überblick", re.I)


def _classify(name: str, title: str) -> tuple[str, str]:
    text = f"{name} {title}"
    if _HGB.search(text) and not _GROUP.search(text):
        return "Anhang", "HGB-/Einzelabschluss – nicht mit Konzernwerten vermischen"
    if not _NOT_STATEMENT.search(text):
        for stmt, pat in STATEMENT_PATTERNS:   # Blatt-/Abschnittsname hat Vorrang vor dem Titel
            if re.search(pat, name, re.I):
                return stmt, ""
        for part in title.split("\n"):         # im Titel nur am Anfang („Konzernbilanz (IFRS) …“)
            for stmt, pat in STATEMENT_PATTERNS:
                if re.match(rf"\s*(konzern-?\s*|consolidated )?(?:{pat})", part, re.I):
                    return stmt, ""
    return "Anhang", ""


def _header_year(x: Any) -> Optional[int]:
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return int(x) if float(x).is_integer() and 1990 <= x <= 2100 else None
    if hasattr(x, "year") and not isinstance(x, str):
        return x.year
    ys = [int(y) for y in YEAR_RE.findall(str(x or ""))]
    return max(ys) if ys and len(str(x)) < 60 else None


def _label_column(grid: list[list[Any]], head_row: int, first_year_col: int) -> int:
    """Bezeichnungsspalte = Spalte links der Beträge mit den meisten Texten in den folgenden Zeilen."""
    counts = [0] * max(first_year_col, 1)
    for row in grid[head_row + 1:head_row + 26]:
        for c in range(min(len(counts), len(row))):
            if isinstance(row[c], str) and re.search(r"[A-Za-zÄÖÜäöü]{3}", row[c]):
                counts[c] += 1
    return counts.index(max(counts))


def grid_tables(name: str, grid: list[list[Any]], ref) -> list[RawTable]:
    """Zerlegt ein Tabellenblatt in Tabellenblöcke. `ref(r, c)` liefert die Fundstelle (0-basierte Indizes)."""
    out: list[RawTable] = []
    pending: list[str] = []          # Texte oberhalb einer Tabelle (Titel, Einheit)
    sheet_unit: tuple[Optional[str], Optional[str]] = (None, None)
    cur: Optional[RawTable] = None
    text_head: Optional[dict[int, str]] = None
    label_col, section, last_was_header = 0, "", False

    def new_table(title: str) -> RawTable:
        stmt, excl = _classify(name, title)
        t = RawTable(f"{name}#{len(out) + 1}", name, title, statement=stmt, excluded=excl, unit=sheet_unit[0],
                     currency=sheet_unit[1])
        out.append(t)
        return t

    for r, row in enumerate(grid[:MAX_ROWS]):
        filled = [(c, x) for c, x in enumerate(row[:MAX_COLS]) if cell_text(x) and cell_text(x) != "x"]
        if not filled:
            last_was_header = False
            continue
        texts = [cell_text(x) for _, x in filled]
        for t in texts:
            if len(t) < 200 and _UNIT_TEXT.search(t) and len(filled) <= 3:
                u, cy = normalize_unit_text(t)
                if u:
                    sheet_unit = (u, cy or sheet_unit[1])
        year_cells = {c: _header_year(x) for c, x in filled if _header_year(x)}
        first_c, first_x = filled[0]
        others = [(c, x) for c, x in filled if c != first_c]
        numeric_others = [c for c, x in others if isinstance(x, (int, float)) and not isinstance(x, bool)
                          and c not in year_cells]
        plain_years = all(isinstance(row[c], (int, float)) or re.fullmatch(r"\s*(19|20)\d{2}\s*", str(row[c]))
                          for c in year_cells)
        year_in_first = first_c in year_cells
        head_label_ok = year_in_first and first_c > 0 or _LABEL_HEAD.search(cell_text(first_x)) is not None or cur is None
        is_header = bool(year_cells) and not numeric_others and (set(year_cells) - {0}) and \
            len(set(year_cells) - ({first_c} if first_c == 0 else set())) >= 1 and (len(filled) >= 2 or first_c > 0) and \
            (not plain_years or head_label_ok) and not (cur is not None and not plain_years and
                                                        isinstance(first_x, str) and first_c == label_col
                                                        and any(classify_cell(x)[0] == C_NUM for _, x in others))
        if is_header:
            title = "\n".join(pending[-3:])
            cur = new_table(title)
            pending, section, text_head = [], "", None
            ycols = sorted(year_cells)
            label_col = _label_column(grid, r, ycols[0] if ycols[0] > 0 else ycols[-1])
            for i, c in enumerate(ycols):
                hdr = cell_text(row[c])
                qual = re.sub(r"\s+", " ", re.sub(r"(31\.\s?(12\.|dez(ember|\.)?)|1\.\s?jan(uar|\.)?|bis|(19|20)\d{2}|gj|fy|"
                                                  r"geschäftsjahr|stand|\bzum\b|^\W+|\W+$)", " ", hdr, flags=re.I)).strip(" .–-")
                end = ycols[i + 1] if i + 1 < len(ycols) else None
                cur.columns.append(Column(str(c), hdr, year_cells[c], qual))
                cur.columns[-1].__dict__["_span_end"] = end
            last_was_header = True
            continue
        label = cell_text(row[label_col]) if label_col < len(row) else ""
        # zweite Kopfzeile (z. B. „Buchwert | Zeitwert“ unter verbundenen Jahresspalten)
        if last_was_header and cur is not None and not label and all(isinstance(x, str) and classify_cell(x)[0] == C_TEXT
                                                                     for _, x in filled):
            base = list(cur.columns)
            cols = []
            for c, x in filled:
                owner = [b for b in base if int(b.col_id) <= c]
                if owner:
                    txt = re.sub(r"-\s", "", cell_text(x))
                    cols.append(Column(str(c), f"{owner[-1].header} – {txt}", owner[-1].year, txt))
            cur.columns = cols or cur.columns
            last_was_header = False
            continue
        last_was_header = False
        if cur is not None and label:
            cells = {col.col_id: Cell(row[int(col.col_id)], ref(r, int(col.col_id))) for col in cur.columns
                     if int(col.col_id) < len(row) and cell_text(row[int(col.col_id)])}
            extra = [cell_text(x) for c, x in filled if label_col < c < min(int(col.col_id) for col in cur.columns)
                     and isinstance(x, str) and classify_cell(x)[0] == C_TEXT and len(cell_text(x)) > 6]
            if cells and any(classify_cell(c.raw)[0] != C_TEXT for c in cells.values()):
                empty = {col.col_id: Cell(None, ref(r, int(col.col_id))) for col in cur.columns
                         if col.col_id not in cells}
                cur.rows.append(Row(label + (f" · {' · '.join(extra)}" if extra else ""), section, {**cells, **empty}))
                continue
            if len(filled) == 1 and len(label) < 110:
                section = label.rstrip(":")
                pending = [label]
                if _classify(name, label)[0] != "Anhang" or len(cur.rows) > 0:
                    pass
                continue
        # transponierte Tabelle: Spalten = Positionen, Zeile = „Stand 31.12.JJJJ“
        if text_head and _CLOSING.search(label or texts[0]) and _header_year(label or texts[0]):
            yr = int(YEAR_RE.findall(label or texts[0])[0])
            t = out[-1] if out and out[-1].__dict__.get("_transposed") == id(text_head) else None
            if t is None:
                t = new_table("\n".join(pending[-3:]))
                t.__dict__["_transposed"] = id(text_head)
                for c, h in text_head.items():
                    t.rows.append(Row(h, "", {}))
            if not any(col.year == yr for col in t.columns):
                t.columns.append(Column(f"z{r}", label or texts[0], yr))
                for rw, c in zip(t.rows, text_head):
                    rw.cells[f"z{r}"] = Cell(row[c] if c < len(row) else None, ref(r, c))
            continue
        if len(filled) >= 3 and all(isinstance(x, str) and classify_cell(x)[0] == C_TEXT for _, x in filled):
            text_head = {c: cell_text(x) for c, x in filled[1:]}
            cur = None if not year_cells else cur
            continue
        if len(filled) <= 2:
            pending.append(texts[0][:200])
            if cur is not None and first_c != label_col:
                cur = None
    return [t for t in out if t.rows]


# --------------------------------------------------------------------------- Dateien lesen
def _read_xlsx(data: bytes) -> tuple[list[RawTable], list[str]]:
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    except Exception as exc:  # noqa: BLE001
        raise SourceProblem(f"Die Excel-Datei ist nicht lesbar ({exc.__class__.__name__}). Bitte in Excel öffnen, als "
                            ".xlsx speichern und erneut hochladen.") from exc
    tables, notes = [], []
    for ws in wb.worksheets:
        try:
            ws.reset_dimensions()
        except AttributeError:
            pass
        grid = []
        for i, row in enumerate(ws.iter_rows(values_only=True, max_col=MAX_COLS)):
            if i >= MAX_ROWS:
                notes.append(f"Blatt „{ws.title}“: nur die ersten {MAX_ROWS} Zeilen gelesen.")
                break
            grid.append(list(row))
        title = ws.title
        tables += grid_tables(title, grid, lambda r, c, s=title: f"{s}!{get_column_letter(c + 1)}{r + 1}")
    wb.close()
    return tables, notes


def _grid_from_long(rows: list[list[Any]]) -> Optional[tuple[int, int, int]]:
    """CSV im langen Format (Position | Jahr | Wert): Spaltenindizes oder None."""
    head = [cell_text(x).lower() for x in rows[0]] if rows else []
    def find(*names):
        return next((i for i, h in enumerate(head) if h in names), None)
    lab, yr, val = find("position", "bezeichnung", "posten", "label", "name", "item"), find("jahr", "year", "geschäftsjahr"), \
        find("wert", "value", "betrag", "amount")
    return (lab, yr, val) if None not in (lab, yr, val) else None


def _read_csv(data: bytes, filename: str) -> list[RawTable]:
    text = _decode(data)
    try:
        sep = csv.Sniffer().sniff("\n".join(text.splitlines()[:15]), delimiters=";,\t|").delimiter
    except csv.Error:
        sep = ";"
    rows = list(csv.reader(io.StringIO(text), delimiter=sep))
    name = re.sub(r"\.\w+$", "", filename.split("/")[-1])
    ref = lambda r, c: f"Zeile {r + 1}, Spalte {c + 1}"  # noqa: E731
    long = _grid_from_long(rows)
    if long:
        lab, yr, val = long
        t = RawTable(f"{name}#1", name, name)
        t.statement, t.excluded = _classify(name, "")
        by: dict[str, Row] = {}
        for r, row in enumerate(rows[1:], start=1):
            y = _header_year(row[yr]) if yr < len(row) else None
            if lab >= len(row) or not cell_text(row[lab]) or not y:
                continue
            if not any(c.col_id == str(y) for c in t.columns):
                t.columns.append(Column(str(y), str(y), y))
            rw = by.setdefault(cell_text(row[lab]), Row(cell_text(row[lab]), "", {}))
            rw.cells.setdefault(str(y), Cell(row[val] if val < len(row) else None, ref(r, val)))
        t.rows = list(by.values())
        return [t] if t.rows else []
    return grid_tables(name, rows, ref)


_J_LABEL = ("bezeichnung", "position", "posten", "label", "name", "item", "titel", "title", "feld_id", "feld", "field_id")
_J_VALUE = ("wert", "value", "betrag", "amount", "value_original")
_J_YEAR = ("jahr", "year", "geschaeftsjahr", "geschäftsjahr", "fiscal_year", "periode", "period")
_J_YEARS = ("jahre", "years", "perioden", "periods", "spalten", "columns", "header")
_J_ROWS = ("zeilen", "rows", "daten", "data", "tabelle")
_J_UNIT = ("einheit", "unit")
_J_CUR = ("waehrung", "währung", "currency")
_J_META = {"company": ("unternehmen", "company", "firma", "gesellschaft", "konzern"),
           "standard": ("standard", "rechnungslegung", "rechnungslegungsstandard", "accounting_standard"),
           "statement_type": ("abschlussart", "abschluss", "statement_type"),
           "fiscal_year": _J_YEAR, "currency": _J_CUR, "unit": _J_UNIT,
           "pl_method": ("guv_verfahren", "verfahren", "pl_method")}
_YEAR_KEY = re.compile(r"^(?:fy|gj|jahr|year|wert|stand)?[_\s-]*(?:31\.?12\.?)?((?:19|20)\d{2})(?:-12-31)?(?:e|a)?$", re.I)
_YEAR_SUFFIX = re.compile(r"^(.*?\D)[_\s-]*((?:19|20)\d{2})$")


def _pretty(key: str) -> str:
    s = re.sub(r"[_]+", " ", str(key)).strip()
    for a, b in (("ae", "ä"), ("oe", "ö"), ("ue", "ü")):  # technische Schlüssel ohne Umlaute
        s = re.sub(rf"(?<![aeäq]){a}(?!r?r\b)", b, s, flags=re.I) if "_" in str(key) or str(key).islower() else s
    return s


def _read_json(obj: Any, filename: str) -> tuple[list[RawTable], dict[str, str]]:
    tables: dict[str, RawTable] = {}
    order: list[RawTable] = []
    hints: dict[str, str] = {}
    root = re.sub(r"\.\w+$", "", filename.split("/")[-1])

    def table(ctx: tuple[str, ...], unit, cur) -> RawTable:
        name = " / ".join(ctx) or root
        if name not in tables:
            stmt, excl = _classify(name, "")
            tables[name] = RawTable(f"{name}#1", name, name, statement=stmt, excluded=excl, unit=unit, currency=cur)
            tables[name].__dict__["_rows"] = {}
            order.append(tables[name])
        return tables[name]

    def add(ctx, label, year, raw, path, unit, cur, qual=""):
        if isinstance(raw, bool) or (isinstance(raw, str) and classify_cell(raw)[0] == C_TEXT):
            return
        t = table(ctx, unit, cur)
        cid = f"{year or 'ohne Jahr'}|{qual}"
        if not any(c.col_id == cid for c in t.columns):
            t.columns.append(Column(cid, str(year) if year else "ohne Jahresangabe", year, qual))
        rw = t.__dict__["_rows"].get(label)
        if rw is None:
            rw = t.__dict__["_rows"][label] = Row(_pretty(label), "", {})
            t.rows.append(rw)
        rw.cells.setdefault(cid, Cell(raw, path))

    def scalar(x) -> bool:
        return x is None or isinstance(x, (int, float, str, bool))

    def walk(node, path, ctx, label, year, years, unit, cur):
        if isinstance(node, dict):
            low = {str(k).lower(): k for k in node}
            def pick(names, typ=object):
                return next((node[low[n]] for n in names if n in low and isinstance(node[low[n]], typ)
                             and not isinstance(node[low[n]], bool)), None)
            u_txt = " ".join(str(x) for x in (pick(_J_UNIT, str), pick(_J_CUR, str)) if x)
            if u_txt:
                u, cy = normalize_unit_text(u_txt)
                unit, cur = u or unit, cy or cur
            yl = pick(_J_YEARS, list)
            if yl and any(_header_year(x) for x in yl):
                years = [_header_year(x) for x in yl]
                rk = next((low[k] for k in _J_ROWS if k in low and isinstance(node[low[k]], list)), None)
                if rk and node[rk] and all(isinstance(x, list) for x in node[rk]):
                    grid = [yl if len(yl) == len(node[rk][0]) else ["", *yl]] + node[rk]
                    order.extend(grid_tables(" / ".join(ctx) or root, grid, lambda r, c, p=path, k=rk:
                                             f"{p}.{k}[{r - 1}][{c}]"))
                    return
            y_here = _header_year(pick(_J_YEAR)) if pick(_J_YEAR) is not None else None
            lab_here = pick(_J_LABEL, str)
            if lab_here and lab_here.strip() and any(
                    _YEAR_KEY.match(str(k)) or str(k).lower() in _J_VALUE or isinstance(v, (dict, list))
                    for k, v in node.items() if v != lab_here):
                for k, v in node.items():
                    kl, m = str(k).lower(), _YEAR_KEY.match(str(k))
                    if m and scalar(v):
                        add(ctx, lab_here, int(m.group(1)), v, f"{path}.{k}", unit, cur)
                    elif kl in _J_VALUE and scalar(v):
                        add(ctx, lab_here, y_here or year, v, f"{path}.{k}", unit, cur)
                    elif isinstance(v, (dict, list)) and v is not yl:
                        numeric = isinstance(v, list) and v and all(scalar(x) for x in v)
                        inner = isinstance(v, dict) and any(_YEAR_KEY.match(str(x)) for x in v)
                        walk(v, f"{path}.{k}", ctx if numeric or inner else (*ctx, lab_here), lab_here if numeric or inner
                             else None, y_here or year, years, unit, cur)
                return
            for k, v in node.items():
                m = _YEAR_KEY.match(str(k))
                sub = f"{path}.{k}"
                kl = str(k).lower()
                if m:
                    if scalar(v):
                        if label:
                            add(ctx, label, int(m.group(1)), v, sub, unit, cur)
                    else:
                        walk(v, sub, ctx, label, int(m.group(1)), years, unit, cur)
                elif scalar(v):
                    if kl in _J_VALUE and label:
                        add(ctx, label, y_here or year, v, sub, unit, cur)
                    elif any(kl in names for names in _J_META.values()):
                        continue
                    else:
                        ms = _YEAR_SUFFIX.match(str(k))
                        add(ctx if not label else (*ctx, label), ms.group(1).strip("_ -") if ms else str(k),
                            int(ms.group(2)) if ms else (y_here or year), v, sub, unit, cur)
                elif v is not yl:
                    child_is_value = isinstance(v, dict) and v and all(
                        _YEAR_KEY.match(str(x)) or str(x).lower() in (*_J_VALUE, *_J_YEAR, *_J_UNIT, *_J_CUR, "quelle",
                                                                      "seite", "source") for x in v)
                    numeric = isinstance(v, list) and years and len(v) == len(years) and all(scalar(x) for x in v)
                    walk(v, sub, (*ctx, label) if label else ctx, str(k), y_here or year, years, unit, cur) \
                        if (child_is_value or numeric) else walk(v, sub, (*ctx, *([label] if label else []), str(k)), None,
                                                                 y_here or year, years, unit, cur)
        elif isinstance(node, list):
            if label and years and len(node) == len(years) and all(scalar(x) for x in node):
                for i, x in enumerate(node):
                    if years[i]:
                        add(ctx, label, years[i], x, f"{path}[{i}]", unit, cur)
            elif node and all(isinstance(x, list) for x in node):
                order.extend(grid_tables(" / ".join(ctx) or root, node, lambda r, c, p=path: f"{p}[{r}][{c}]"))
            else:
                for i, x in enumerate(node):
                    if isinstance(x, (dict, list)):
                        walk(x, f"{path}[{i}]", ctx, label, year, years, unit, cur)

    def collect(node, depth=0):
        if not isinstance(node, dict) or depth > 2:
            return
        for k, v in node.items():
            for key, names in _J_META.items():
                if str(k).lower() in names and isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
                    hints.setdefault(key, str(v).strip())
            if isinstance(v, dict) and (depth == 0 or str(k).lower() in ("meta", "metadaten", "kopf", "header", "info")):
                collect(v, depth + 1)

    collect(obj)
    walk(obj, "$", (), None, None, None, None, None)
    return [t for t in order if t.rows], hints


def read_source(data: bytes, filename: str, kind: Optional[str] = None) -> RawSource:
    if len(data) > MAX_BYTES:
        raise SourceProblem("Die Datei ist zu groß (über 60 MB). Bitte nur die benötigten Tabellen exportieren.")
    kind = kind or detect_kind(data, filename)
    hints, notes = {}, []
    if kind == KIND_XLSX:
        tables, notes = _read_xlsx(data)
    elif kind == KIND_CSV:
        tables = _read_csv(data, filename)
    elif kind == KIND_RAW_JSON:
        tables, hints = _read_json(_load_json(data), filename)
    else:
        raise SourceProblem(f"{KIND_LABELS.get(kind, kind)} wird nicht über die Zuordnung eingelesen.")
    if not any(not t.excluded for t in tables):
        why = "nur Tabellen eines HGB-Einzelabschlusses gefunden" if tables else \
            "keine Tabelle mit Bezeichnungen, Jahren und Beträgen gefunden"
        raise SourceProblem(
            f"{KIND_LABELS[kind]} erkannt, aber {why}. Benötigt werden Positionen mit Bezeichnung, eine Jahresangabe je "
            "Spalte (z. B. 31.12.2024) und Beträge des IFRS-Konzernabschlusses. Nächster Schritt: Datei entsprechend "
            "anpassen, die Vorlage der App ausfüllen oder den Geschäftsbericht als PDF hochladen.")
    texts = [str(c.raw) for t in tables for r in t.rows for c in r.cells.values() if isinstance(c.raw, str)]
    excluded = sorted({t.name for t in tables if t.excluded})
    if excluded:
        notes.append("Nicht verwendet (HGB-/Einzelabschluss, wird nicht mit Konzernwerten vermischt): "
                     + ", ".join(excluded[:8]))
    src = RawSource(kind, filename, hashlib.sha256(data).hexdigest(), tables, hints, notes,
                    detect_decimal_convention(texts) if texts else "de")
    if src.hints.get("unit"):            # „Mio. EUR“ -> Einheit und Währung getrennt
        u, cy = normalize_unit_text(src.hints.pop("unit"))
        if u:
            src.hints["unit"] = u
        if cy:
            src.hints.setdefault("currency", cy)
    fy = _header_year(src.hints.pop("fiscal_year", None))
    if fy and fy in src.years():
        src.hints["fiscal_year"] = str(fy)
    for key, val in _guess_frame(src).items():
        src.hints.setdefault(key, val)
    return src


def _guess_frame(src: RawSource) -> dict[str, str]:
    """Angaben, die sich aus Titeln ergeben – nur Vorbelegung, der Mensch bestätigt."""
    out: dict[str, str] = {}
    head = " ".join(f"{t.name} {t.title}" for t in src.tables if not t.excluded)
    if re.search(r"\bifrs\b", head, re.I):
        out["standard"] = "IFRS"
    if re.search(r"konzern|consolidated", head, re.I):
        out["statement_type"] = "Konzernabschluss"
    labels = " ".join(r.label.lower() for t in src.tables if t.statement == "GuV" and not t.excluded for r in t.rows)
    ukv = re.search(r"umsatzkosten|kosten der umgesetzten leistungen|cost of sales", labels)
    gkv = re.search(r"materialaufwand|bestandsveränderung", labels)
    if bool(ukv) != bool(gkv):
        out["pl_method"] = "Umsatzkostenverfahren" if ukv else "Gesamtkostenverfahren"
    main = [t for t in src.tables if t.statement in ("Bilanz", "GuV") and not t.excluded]
    years = [c.year for t in (main or src.tables) for c in t.columns if c.year]
    if years:
        out["fiscal_year"] = str(max(years))
    for key, attr in (("unit", "unit"), ("currency", "currency")):
        vals = [getattr(t, attr) for t in (main or src.tables) if getattr(t, attr)]
        if vals:
            out[key] = max(set(vals), key=vals.count)
    return out


def items_of(src: RawSource, year_overrides: Optional[dict[tuple[str, str], Optional[int]]] = None) -> list[RawItem]:
    """Auswählbare Positionen; `year_overrides` {(table_id, col_id): Jahr} sind Korrekturen des Menschen."""
    ov = year_overrides or {}
    out: list[RawItem] = []
    for t in src.tables:
        if t.excluded:
            continue
        for i, r in enumerate(t.rows):
            groups: dict[str, dict[int, Cell]] = {}
            for col in t.columns:
                y = ov.get((t.table_id, col.col_id), col.year)
                if y and col.col_id in r.cells:
                    groups.setdefault(col.qualifier, {}).setdefault(int(y), r.cells[col.col_id])
            for q, vals in groups.items():
                if any(classify_cell(c.raw)[0] != C_EMPTY for c in vals.values()):
                    out.append(RawItem(f"{t.table_id}|{i}|{q}", t.table_id, t.name, t.statement, r.label, r.section, q, vals,
                                       t.unit, t.currency))
    return out


# --------------------------------------------------------------------------- Zuordnungsvorschlag (feste Regeln)
def norm_label(s: str) -> str:
    s = re.sub(r"\s+", " ", (s or "").replace("\xad", "").replace("\xa0", " ")).strip().lower()
    s = re.sub(r"[–—−‒]", "-", s)
    s = re.sub(r"(?<=[a-zäöüß)])\s?[¹²³⁴\d]{1,2}$", "", s)      # Fußnotenziffern
    return s.rstrip(" :*")


_BIL, _GUV, _KFR, _ANH = ("Bilanz",), ("GuV",), ("Kapitalflussrechnung",), ("Anhang", "Kapitalflussrechnung", "GuV")
# feld_id: (zulässige Abschnitte, Muster für die vollständige Bezeichnung, Sicherheit)
RULES: dict[str, tuple[tuple[str, ...], str]] = {
    "fluessige_mittel": (_BIL, r"flüssige mittel|zahlungsmittel( und zahlungsmitteläquivalente)?|cash and cash equivalents"),
    "kurzfr_finanzanlagen": (_BIL, r"kurzfristige (finanzanlagen|wertpapiere)|short-term financial assets"),
    "ford_lul": (_BIL, r"forderungen aus lieferungen und leistungen|(trade|accounts) receivables?"),
    "sonst_kurzfr_fin_vw": (_BIL, r"((sonstige|übrige) )?kurzfristige finanzielle vermögenswerte|(sonstige|übrige) finanzielle "
                                  r"vermögenswerte ?- ?kurzfristig|other current financial assets"),
    "vorraete": (_BIL, r"vorräte|inventories"),
    "ertragsteuerforderungen": (_BIL, r"forderungen aus ertragsteuern|(kurzfristige )?(ertrag)?steuerforderungen|"
                                      r"ertragsteuererstattungsansprüche|income tax receivables?"),
    "sonst_kurzfr_vw": (_BIL, r"(sonstige|übrige) kurzfristige vermögenswerte|(sonstige|übrige) vermögenswerte ?- ?"
                              r"kurzfristig|other current assets"),
    "zur_veraeusserung_vw": (_BIL, r"zur veräußerung gehaltene (langfristige )?vermögenswerte.*|assets (classified as )?"
                                   r"held for sale"),
    "kurzfr_aktiva": (_BIL, r"(summe )?kurzfristige (aktiva|vermögenswerte)( gesamt| insgesamt)?|total current assets"),
    "sachanlagen": (_BIL, r"sachanlagen|property, plant and equipment"),
    "nutzungsrechte": (_BIL, r"nutzungsrechte.*|right-of-use assets"),
    "goodwill": (_BIL, r"(geschäfts- oder )?firmenwerte?( \(goodwill\))?|geschäfts- oder firmenwert|goodwill"),
    "sonst_immat_vw": (_BIL, r"(sonstige|übrige|andere) immaterielle vermögenswerte|other intangible assets"),
    "immat_vw_gesamt": (_BIL, r"immaterielle vermögenswerte( insgesamt)?|intangible assets"),
    "langfr_finanzanlagen": (_BIL, r"langfristige (finanzanlagen|wertpapiere)|finanzanlagen|long-term financial assets"),
    "equity_beteiligungen": (_BIL, r"nach der equity-methode (bilanzierte|bewertete) .*|(anteile an )?assoziierten? "
                                   r"unternehmen|investments accounted for using the equity method"),
    "sonst_langfr_fin_vw": (_BIL, r"((sonstige|übrige) )?langfristige finanzielle vermögenswerte|(sonstige|übrige) "
                                  r"finanzielle vermögenswerte ?- ?langfristig|other non-current financial assets"),
    "aktive_lat_steuern": (_BIL, r"(aktive )?latente steuer(ansprüche|forderungen)|aktive latente steuern|deferred tax "
                                 r"assets"),
    "sonst_langfr_vw": (_BIL, r"(sonstige|übrige) langfristige vermögenswerte|(sonstige|übrige) vermögenswerte ?- ?"
                              r"langfristig|other non-current assets"),
    "langfr_aktiva": (_BIL, r"(summe )?langfristige (aktiva|vermögenswerte)( gesamt| insgesamt)?|total non-current assets"),
    "bilanzsumme": (_BIL, r"(summe )?(aktiva|passiva)( insgesamt| gesamt)?|bilanzsumme|total assets"),
    "eigenkapital": (_BIL, r"(gesamtes |summe )?eigenkapital( gesamt| insgesamt)?|total equity"),
    "langfr_passiva": (_BIL, r"(summe )?langfristige(s)? (passiva|schulden|verbindlichkeiten|fremdkapital)( gesamt| "
                             r"insgesamt)?|total non-current liabilities"),
    "pensionsrueckstellungen": (_BIL, r"(rückstellungen für )?pensionen und ähnliche verpflichtungen|pensionsrückstellungen"),
    "kurzfr_passiva": (_BIL, r"(summe )?kurzfristige(s)? (passiva|schulden|verbindlichkeiten|fremdkapital)( gesamt| "
                             r"insgesamt)?|total current liabilities"),
    "kurzfr_rueckstellungen": (_BIL, r"(sonstige )?kurzfristige rückstellungen|sonstige rückstellungen ?- ?kurzfristig"),
    "schulden_veraeusserung": (_BIL, r"zur veräußerung gehaltene (verbindlichkeiten|schulden).*"),
    "verb_lul": (_BIL, r"verbindlichkeiten aus lieferungen und leistungen|(trade|accounts) payables?"),
    "umsatz": (_GUV, r"umsatzerlöse?|umsatz|net sales|revenues?"),
    "lizenz_provision": (_GUV, r"lizenz- und provisionserträge|royalty and commission income"),
    "sonst_betr_ertraege": (_GUV, r"sonstige betriebliche erträge|other operating income"),
    "umsatzkosten": (_GUV, r"umsatzkosten|kosten der umgesetzten leistungen|cost of (sales|goods sold)"),
    "vertriebskosten": (_GUV, r"(marketing- und )?vertriebs(kosten|aufwendungen)|marketing and selling expenses"),
    "verwaltungskosten": (_GUV, r"(allgemeine )?verwaltungs(kosten|aufwendungen)|general and administrative expenses"),
    "fue_kosten": (_GUV, r"forschungs- und entwicklungs(kosten|aufwendungen)|research and development expenses"),
    "sonst_betr_aufwendungen": (_GUV, r"(sonstige|übrige) betriebliche aufwendungen"),
    "betriebsergebnis": (_GUV, r"betriebsergebnis|betriebliches ergebnis( \(ebit\))?|operating profit"),
    "finanzertraege": (_GUV, r"finanzerträge|financial income"),
    "finanzaufwendungen": (_GUV, r"finanzaufwendungen|financial expenses"),
    "finanzergebnis": (_GUV, r"finanzergebnis|financial result"),
    "ergebnis_vor_steuern": (_GUV, r"(gewinn|ergebnis) vor (ertrag)?steuern( \(ebt\))?|income before taxes"),
    "ertragsteuern": (_GUV, r"ertragsteuern|steuern vom einkommen und vom ertrag|income taxes"),
    "ergebnis_aufgegeben": (_GUV, r"(gewinn|verlust|ergebnis)[/a-z ]* aus aufgegebenen geschäftsbereichen.*"),
    "jahresergebnis": (_GUV, r"gewinn/verlust|jahresüberschuss(/-fehlbetrag)?|jahresergebnis|konzernergebnis|"
                             r"konzernjahresüberschuss|net income"),
    "ergebnis_minderheiten": (_GUV, r"(davon )?(ergebnisanteil|auf)? ?(nicht beherrschende(r)? anteile|anteile ohne "
                                    r"beherrschenden einfluss)( entfallend.*)?"),
    "wertminderung_ford_netto": (_GUV, r"wertminderungs(aufwendungen|aufwand) \(netto\) auf forderungen.*"),
    "zinsaufwand": (_ANH, r"zinsaufwand|zinsaufwendungen|interest expense"),
    "abschreibungen_netto": (_ANH, r"abschreibungen(/| und )wertminderungen und zuschreibungen.*|abschreibungen und "
                                   r"wertminderungen,? \(?netto\)?.*"),
    "abschreibungen_brutto": (_KFR, r"abschreibungen und wertminderungs?(aufwendungen|en)|abschreibungen auf "
                                    r"(immaterielle vermögenswerte und sachanlagen|sachanlagen und immaterielle "
                                    r"vermögenswerte)|depreciation, amortization and impairment losses"),
    "wertaufholungen_brutto": (_KFR, r"wertaufholungen|zuschreibungen|reversals of impairment losses"),
    "materialaufwand": (_ANH, r"materialaufwand|cost of materials"),
    "personalaufwand": (_ANH, r"personalaufwand|personalaufwendungen|personnel expenses"),
    "ertrag_aufloesung_rst": (_ANH, r"erträge aus der auflösung von .*rückstellungen.*"),
    "ertrag_anlagenabgang": (_ANH, r"(erträge|gewinne) aus (dem )?(abgang von anlagevermögen|anlagenabgängen).*"),
    "operativer_cashflow": (_KFR, r"(mittelzufluss|cashflow) aus (betrieblicher tätigkeit|(der )?(laufender?|operativer?) "
                                  r"geschäftstätigkeit)|net cash generated from operating activities"),
}
_RULES = {k: (stmts, re.compile(rf"(?:{pat})")) for k, (stmts, pat) in RULES.items()}
_FV_COL = re.compile(r"zeitwert|marktwert|fair value", re.I)
_BOOK_COL = re.compile(r"buch-?\s*wert|carrying", re.I)


@dataclass
class Suggestion:
    item_id: Optional[str]
    certainty: str            # „eindeutig“ / „prüfen“ / „kein Vorschlag“
    reason: str


def _same_values(a: RawItem, b: RawItem) -> bool:
    ys = set(a.values) & set(b.values)
    return bool(ys) and all(classify_cell(a.values[y].raw)[1] == classify_cell(b.values[y].raw)[1] for y in ys)


def suggest_mapping(items: list[RawItem], fiscal_year: int) -> dict[str, Suggestion]:
    """Feste Bezeichnungsregeln. Mehrere abweichende Treffer -> kein Vorschlag (Mensch wählt)."""
    out: dict[str, Suggestion] = {}
    labels = [(it, norm_label(it.label)) for it in items if fiscal_year in it.values]
    no_statements = not any(it.statement in ("Bilanz", "GuV") for it in items)   # Datei ohne erkennbare Abschnitte
    for fid, (stmts, rx) in _RULES.items():
        hits = [it for it, lab in labels if (it.statement in stmts or no_statements) and not it.qualifier
                and rx.fullmatch(lab)]
        distinct: list[RawItem] = []
        for it in hits:
            if not any(_same_values(it, d) for d in distinct):
                distinct.append(it)
        if not hits:
            continue
        if len(distinct) > 1:
            out[fid] = Suggestion(None, "prüfen", f"{len(distinct)} passende Positionen mit unterschiedlichen Beträgen – "
                                                  "bitte selbst auswählen")
            continue
        in_main = hits[0].statement in ("Bilanz", "GuV") and hits[0].statement in stmts
        out[fid] = Suggestion(hits[0].item_id, "eindeutig" if in_main else "prüfen",
                              f"Bezeichnung „{hits[0].label}“ in {hits[0].table_name}"
                              + ("" if in_main else " (nicht aus Bilanz/GuV: Abgrenzung prüfen)"))
    # Zeitwerttabelle: Anleihen zu fortgeführten Anschaffungskosten, getrennt nach Fristigkeit
    fv = [it for it in items if it.qualifier and fiscal_year in it.values
          and re.search(r"eurobond|anleihe|schuldschein", it.label, re.I)
          and re.search(r"fortgeführte", it.label, re.I)]
    for term, key in (("langfristig", "lang"), ("kurzfristig", "kurz")):
        for suffix, rx in (("buchwert", _BOOK_COL), ("zeitwert", _FV_COL)):
            hits = [it for it in fv if norm_label(it.section).startswith(term) and rx.search(it.qualifier)
                    and not (suffix == "buchwert" and _FV_COL.search(it.qualifier))]
            if len(hits) == 1:
                out[f"finverb_{key}_{suffix}"] = Suggestion(
                    hits[0].item_id, "prüfen", "Anleihen in der Tabelle Buchwerte/beizulegende Zeitwerte; weitere "
                                               "Finanzverbindlichkeiten mit Zeitwertangabe ggf. als zweite Position ergänzen")
    return out


def relevant_tables(src: RawSource, mapping: dict[str, Suggestion]) -> list[str]:
    """Tabellen für die Vorauswahl: Hauptrechnungen und Tabellen mit Vorschlägen."""
    used = {(s.item_id or "").split("|")[0] for s in mapping.values()}
    return [t.table_id for t in src.tables if not t.excluded and (t.statement != "Anhang" or t.table_id in used)]


# --------------------------------------------------------------------------- Analysefall bilden
CHOICE_NA = "nicht anwendbar"
CHOICE_NOTSEP = "nicht separat ausgewiesen"


@dataclass
class MapEntry:
    item_id: Optional[str] = None
    extra_id: Optional[str] = None        # zweite Position, wird durch festen Code addiert
    choice: str = ""                      # CHOICE_NA / CHOICE_NOTSEP
    unit: Optional[str] = None            # Korrektur der Einheit für diese Zeile


def _own(item_value: Optional[str], detected: Optional[str], chosen: Optional[str]) -> Optional[str]:
    """Abweichende Angabe einer einzelnen Tabelle behalten; sonst gilt die Festlegung des Menschen."""
    return item_value if item_value and item_value != detected else (chosen or item_value)


def build_case(src: RawSource, items: list[RawItem], mapping: dict[str, MapEntry], frame: dict[str, str],
               dash_is_zero: bool = False) -> AnalysisCase:
    """Vom Menschen bestätigte Zuordnung -> Analysefall mit Rohwerten (jeder Wert ist danach noch einzeln zu prüfen)."""
    t = int(frame["fiscal_year"])
    by_id = {it.item_id: it for it in items}
    if not any(m.item_id in by_id for m in mapping.values()):
        raise SourceProblem("Es ist noch keine Position zugeordnet. Bitte mindestens die Bilanz- und GuV-Positionen "
                            "zuordnen.")
    doc = SourceDocument("datei", src.filename, src.doc_hash, KIND_LABELS[src.kind], fiscal_year=t)
    case = AnalysisCase(case_id=f"tab-{src.doc_hash[:10]}", doc_hash=src.doc_hash, filename=src.filename, mode=MODE_TABLE,
                        meta=empty_meta(), documents=[doc])
    for key, val in frame.items():
        mf = case.meta.get(key)
        if mf is not None and val:
            mf.value, mf.source, mf.uncertain, mf.confirmed = str(val), "bei der Zuordnung vom Menschen festgelegt", \
                False, True
    case.meta["comparison_years"].value, case.meta["comparison_years"].uncertain = str(t - 1), False
    case.meta["comparison_years"].source = "Vorjahresspalte der Datei"
    cur_default, unit_default = frame.get("currency") or None, frame.get("unit") or None
    source = f"{KIND_LABELS[src.kind]}: {src.filename}"

    for f in extraction_fields():
        m = mapping.get(f.field_id) or MapEntry()
        item, extra = by_id.get(m.item_id or ""), by_id.get(m.extra_id or "")
        years = [t, t - 1] + ([t - 2] if item and t - 2 in item.values and f.field_id == "umsatz" else [])
        for y in years:
            v = ExtractedValue(field_id=f.field_id, fiscal_year=y, source=source, source_doc_id=doc.doc_id,
                               source_doc_hash=src.doc_hash, source_filename=src.filename, status=STATUS_TABLE,
                               stichtag=f"31.12.{y}" if f.kind == KIND_STOCK else None,
                               currency=_own(item.currency if item else None, src.hints.get("currency"), cur_default),
                               unit=m.unit or _own(item.unit if item else None, src.hints.get("unit"), unit_default))
            if f.kind == KIND_PER_SHARE:
                v.unit = "EUR je Aktie" if (v.currency or "EUR") == "EUR" else "Einheiten"
            elif f.kind == KIND_COUNT:
                v.unit = {"Tsd.": "Tsd. Stück", "Mrd.": "Mrd. Stück", "Einheiten": "Stück"}.get(m.unit or "", "Mio. Stück")
            case.values.append(v)
            if m.choice in (CHOICE_NA, CHOICE_NOTSEP):
                v.availability = AV_NOT_APPLICABLE if m.choice == CHOICE_NA else AV_NOT_SEPARATE
                v.note = "bei der Zuordnung vom Menschen festgelegt"
                continue
            if item is None:
                v.status, v.availability = STATUS_MISSING, AV_MISSING
                v.note = "keiner Position der Datei zugeordnet (fehlt, nicht 0)"
                continue
            parts = [(it, it.values.get(y)) for it in (item, extra) if it is not None]
            v.label_original = " + ".join(it.label + (f" – {it.qualifier}" if it.qualifier else "") for it, _ in parts)
            refs = [c.ref for _, c in parts if c is not None]
            v.source_ref = " + ".join(refs)
            v.value_as_printed = " + ".join(cell_text(c.raw) if c is not None else "–" for _, c in parts)
            v.evidence = "; ".join(f"{c.ref}: {(it.section + ' › ') if it.section else ''}{it.label} = "
                                   f"{cell_text(c.raw) or '(leer)'}" for it, c in parts if c is not None)[:300]
            total, state = 0.0, None
            for it, c in parts:
                kind, num = classify_cell(c.raw, src.convention) if c is not None else (C_EMPTY, None)
                if kind == C_DASH and dash_is_zero:
                    kind, num = C_NUM, 0.0
                    v.note = "Strich in der Quelle – laut Festlegung bei der Zuordnung = 0"
                if kind == C_NUM:
                    total += num
                elif state is None or it is item:
                    state = kind
            if state is None:
                v.value_original = total
                if extra is not None:
                    v.note = (v.note + " Summe aus zwei Positionen (fester Code).").strip()
            elif state == C_NA:
                v.availability = AV_NOT_APPLICABLE
            elif state == C_NOTSEP:
                v.availability = AV_NOT_SEPARATE
            elif state == C_EMPTY:
                v.status, v.availability = STATUS_MISSING, AV_MISSING
                v.note = "leere Zelle bzw. kein Wert für dieses Jahr (fehlt, nicht 0)"
            elif state == C_DASH:
                v.status, v.availability = STATUS_UNCLEAR, AV_MISSING
                v.note = "Strich in der Quelle – 0 oder nicht vorhanden? Bitte in Schritt 1 festlegen"
            else:
                v.status, v.availability = STATUS_UNCLEAR, AV_MISSING
                v.note = "Zelleninhalt nicht als Zahl lesbar"
    neg = case.get("umsatzkosten", t) or case.get("materialaufwand", t)
    if neg is not None and (neg.value_original or 0) < 0:
        for y in (t, t - 1):
            v = case.get("wertminderung_ford_netto", y)
            if v is not None and v.value_original:
                v.status = STATUS_UNCLEAR
                v.note = "Die Datei zeigt Aufwendungen negativ – Vorzeichen prüfen (Aufwand positiv, Ertrag negativ)"
    case.import_mapping = {fid: {"position": m.item_id, "weitere": m.extra_id, "festlegung": m.choice, "einheit": m.unit}
                           for fid, m in mapping.items() if m.item_id or m.choice}
    n = propose_standard_reclasses(case, Inputs(case), [t - 1, t], origin="Standardregel")
    found = sum(1 for v in case.values if v.value_original is not None)
    case.messages.append(("info", f"„{src.filename}“ eingelesen: {found} Beträge aus {len(case.import_mapping)} "
                                  f"zugeordneten Feldern, {n} Umbuchungsvorschläge. Jeder Wert ist noch einzeln zu prüfen."))
    for x in src.notes:
        case.messages.append(("info", x))
    return case


def field_choices() -> list[str]:
    return [f.field_id for f in extraction_fields() if f.field_id in FIELD_BY_ID]
