"""Ablauf nach Abbildung 1 der Konzeption (5 Schritte) und Freigabe nach dem Vier-Augen-Prinzip.

Reine Logik ohne Oberfläche und ohne KI. Vier Fragen werden getrennt beantwortet (`case_status`):
1. Daten vollständig?            -> `data_gaps` (fehlende Angaben mit betroffenen Kennzahlen)
2. Vom Menschen geprüft?         -> `unconfirmed`, Einzelprüfung und Testfunktion „Alle Werte abhaken“ getrennt vermerkt
3. Bearbeitungs-/Freigabestand?  -> `Workflow.status`
4. Demo-/Testdaten?              -> `is_test_run`

Freigaben: „freigegeben“ (alle Pflichtprüfungen und -daten), „mit Einschränkungen freigegeben“ (dokumentierte Lücken,
von der prüfenden Person ausdrücklich akzeptiert) und „Testfreigabe (Testbetrieb)“ (simulierte Testdaten).
Widersprüche im Berichtsrahmen sperren jede Freigabe. Es gibt keine Benutzerkonten; Namen werden eingetragen, gleiche
Namen verhindern die Freigabe.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from .calc.engine import AnalysisResult, case_fingerprint
from .calc.inputs import Inputs
from .calc.ratios import METRIC_BY_ID, METRICS
from .calc.structure import RESERVE_GROUPS
from .definitions import trace_for
from .fields import FIELD_CATALOG, SCOPE_CORE
from .methods import RECLASS_RULES
from .models import (
    AV_MISSING,
    AV_NOT_SEPARATE,
    CONFIRM_SINGLE,
    CONFIRM_TEST,
    CONFIRM_UNKNOWN,
    QUAL_REQUIRED,
    RC_ACCEPTED,
    RC_REJECTED,
    RELEASE_STATUSES,
    TEST_MARK,
    WF_DRAFT,
    WF_LIMITED,
    WF_QUERY,
    WF_RELEASED,
    WF_REVIEW,
    WF_TEST,
    AnalysisCase,
    ExtractedValue,
)

# Angaben des Berichtsrahmens, die vor jeder Berechnung eindeutig sein müssen
CRITICAL_META = ["company", "standard", "statement_type", "fiscal_year", "currency", "unit", "pl_method"]

STEPS = [
    (1, "Daten einlesen"),
    (2, "Daten aufbereiten"),
    (3, "Kennzahlen berechnen"),
    (4, "ROI-Baum"),
    (5, "Prüfung und Freigabe"),
]


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def release_fingerprint(case: AnalysisCase) -> str:
    """Datenstand der Freigabe: Rechengrundlage, Prüfstatus der Werte und Bewertung der Ergebnisse."""
    import hashlib
    import json

    extra = json.dumps([[[v.key, v.confirmed, v.confirm_mode] for v in case.values],
                        {k: [m.value, m.confirmed] for k, m in case.meta.items()}, case.qualitative,
                        case.industry_confirmed, case.workflow.limitations, case.import_mapping],
                       sort_keys=True, default=str)
    return case_fingerprint(case) + hashlib.sha256(extra.encode()).hexdigest()[:8]


def _norm(name: str) -> str:
    return " ".join((name or "").split()).casefold()


# --------------------------------------------------------------------------- Schritt 1
def frame_blockers(case: AnalysisCase) -> list[str]:
    """Kritische Rahmenangaben, die fehlen oder unsicher/widersprüchlich und nicht vom Menschen bestätigt sind."""
    out = []
    for k in CRITICAL_META:
        mf = case.meta[k]
        if not mf.value:
            out.append(f"{mf.label}: nicht erkannt")
        elif mf.uncertain and not mf.confirmed:
            out.append(f"{mf.label}: „{mf.value}“ unsicher" + (f" – {mf.note}" if mf.note else ""))
        elif k == "standard" and "IFRS" not in mf.value.upper():
            out.append(f"{mf.label}: „{mf.value}“ wird nicht unterstützt (nur IFRS-Konzernabschlüsse)")
        elif k == "statement_type" and "konzern" not in mf.value.lower():
            out.append(f"{mf.label}: „{mf.value}“ wird nicht unterstützt (nur IFRS-Konzernabschlüsse)")
    return out


def values_to_confirm(case: AnalysisCase) -> list[ExtractedValue]:
    """Pflichtfelder (Kernumfang) der Analysejahre t und t−1."""
    years = set(case.analysis_years())
    return [v for v in case.values if v.fiscal_year in years and v.fdef is not None and v.fdef.scope == SCOPE_CORE]


def is_checked(v: ExtractedValue) -> bool:
    """Einzeln geprüft oder per Testfunktion abgehakt (ältere Exporte ohne Prüfart gelten als nicht geprüft)."""
    return v.confirmed and v.confirm_mode in (CONFIRM_SINGLE, CONFIRM_TEST)


def unconfirmed(case: AnalysisCase) -> list[ExtractedValue]:
    """Vorhandene Pflichtwerte ohne Prüfung. Fehlende Werte sind Datenlücken (`data_gaps`), keine offenen Prüfungen."""
    return [v for v in values_to_confirm(case) if v.availability != AV_MISSING and not is_checked(v)]


@dataclass
class CheckCounts:
    total: int        # vorhandene Pflichtwerte
    single: int       # einzeln geprüft
    test: int         # per Testfunktion „Alle Werte abhaken“
    open: int
    missing: int      # Pflichtwerte ohne Angabe


def check_counts(case: AnalysisCase) -> CheckCounts:
    vals = values_to_confirm(case)
    avail = [v for v in vals if v.availability != AV_MISSING]
    single = sum(1 for v in avail if v.checked_individually)
    test = sum(1 for v in avail if v.confirmed_as_test)
    return CheckCounts(len(avail), single, test, len(avail) - single - test, len(vals) - len(avail))


def confirm_values(case: AnalysisCase, values: list[ExtractedValue], name: str, mode: str = CONFIRM_SINGLE) -> int:
    """Prüfung vermerken. Eine Einzelprüfung ersetzt eine Testbestätigung, nie umgekehrt."""
    now, n = _now(), 0
    for v in values:
        if v.checked_individually or (mode == CONFIRM_TEST and v.confirmed_as_test):
            continue
        v.confirmed_at, v.confirmed_by, v.confirm_mode = now, name.strip(), mode
        n += 1
    if n:
        test = mode == CONFIRM_TEST
        case.change_log.append({"zeit": now, "feld": "Prüfstatus Rohwerte", "jahr": None, "original": None, "alt": None,
                                "neu": f"{n} mit „Alle Werte abhaken“ bestätigt (Testfunktion)" if test
                                else f"{n} geprüft und übernommen", "grund": f"Bestätigung durch {name or '–'}"})
    return n


def unconfirm_value(case: AnalysisCase, v: ExtractedValue) -> None:
    v.confirmed_at, v.confirmed_by, v.confirm_mode = None, "", ""


def is_test_run(case: AnalysisCase) -> bool:
    """Simulierte Testdaten; die Testfunktion „Alle Werte abhaken“ wird nur im PDF-Bericht vermerkt (`bulk_note`)."""
    return case.is_test_data


def bulk_note(case: AnalysisCase) -> str:
    """Einzeiliger Hinweis für den PDF-Bericht, wenn Werte per Testfunktion abgehakt wurden."""
    n = check_counts(case).test
    return f"Hinweis: {n} Werte wurden mit der Testfunktion „Alle Werte abhaken“ bestätigt, nicht einzeln geprüft." if n else ""


# --------------------------------------------------------------------------- Datenlücken
DIVIDEND_FIELDS = ("dividendensumme", "dividende_je_aktie", "aktienanzahl_mio", "dividende_je_vorzugsaktie",
                   "aktienanzahl_vorzug_mio")
FINANCE_FIELDS = ("finanzertraege", "finanzaufwendungen", "finanzergebnis")
# Ohne diese Beträge ist eine Teilgröße nicht berechenbar – auch „nicht separat“/„nicht anwendbar“ bleibt dann eine Lücke
NEEDED_FIELDS = ("bilanzsumme", "langfr_aktiva", "kurzfr_aktiva", "vorraete", "eigenkapital", "langfr_passiva", "kurzfr_passiva",
                 "umsatz", "betriebsergebnis", "ergebnis_vor_steuern", "jahresergebnis", "zinsaufwand", "abschreibungen_netto")
# Wirkung der stillen Reserven/Lasten je Gruppe (Verbindlichkeiten: EK und FK; Vermögenswerte: AV, EK, SBS)
RESERVE_AFFECTS = {"verb_lang": ["F1", "F3"], "verb_kurz": ["F1", "F2", "F3", "F5"], "verm_ac": ["F1", "F5", "E3", "ROI"]}
RULE_FIELDS = {r.field_id: r.from_pot for r in RECLASS_RULES}


@dataclass
class Gap:
    key: str
    label: str
    years: list[int]
    affected: list[str]          # Kennzahlen bzw. „Erfolgsspaltung …“
    note: str = ""
    fields: tuple[str, ...] = ()

    @property
    def text(self) -> str:
        return f"{self.label} ({', '.join(map(str, self.years))})"


_NAME_BY_CODE = {m.code: m.name for m in METRICS}


def _metric_name(code: str) -> str:
    return "ROI" if code == "ROI" else _NAME_BY_CODE.get(code, code)


def affected_metrics(field_id: str) -> list[str]:
    from .trace import _raw_fields

    out = []
    for m in METRICS:
        tr = trace_for(m.metric_id)
        if tr and field_id in _raw_fields(tr.terms):
            out.append(m.code)
    if field_id in RULE_FIELDS:
        out = ["Erfolgsspaltung C/D"] + (["E5", "ROI"] if RULE_FIELDS[field_id] == "A" else []) \
            + [c for c in out if c not in ("E5", "ROI")]
    return out


def data_gaps(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[Gap]:
    """Fehlende Pflichtangaben (nach fester Ableitung), nicht ermittelbare Korrekturen – jeweils mit Wirkung."""
    if not case.values:
        return []
    inp = Inputs(case)
    years = res.years if res is not None else case.analysis_years()
    found: dict[str, Gap] = {}

    def add(key: str, label: str, y: int, affected: list[str], note: str = "", fields: tuple[str, ...] = ()) -> None:
        g = found.setdefault(key, Gap(key, label, [], [_metric_name(a) for a in affected], note, fields))
        g.years.append(y)

    reserve_fields = {f for g in RESERVE_GROUPS for f in g[2:4]}
    for y in years:
        s = res.structures.get(y) if res else None
        sp = res.splits.get(y) if res else None
        incomplete = res is not None and bool(s.missing or sp.missing
                                              or any(not res.metric(m, y).available for m in res.selected))
        for f in FIELD_CATALOG:
            fid = f.field_id
            if f.scope != SCOPE_CORE or fid in reserve_fields or fid in DIVIDEND_FIELDS or fid in FINANCE_FIELDS:
                continue
            ref = inp.get(fid, y)
            if fid == "goodwill" and ref.availability == AV_NOT_SEPARATE:
                add(fid, "Goodwill nicht beziffert (nur in einer Sammelposition)", y, affected_metrics(fid),
                    "Kürzung vom Eigenkapital nicht berücksichtigt", (fid,))
                continue
            if ref.value is not None or (ref.counts_as_zero_in_sum and not (fid in NEEDED_FIELDS and incomplete)):
                continue
            if fid == "zur_veraeusserung_vw" and s is not None and s.ifrs5_vw is not None:
                continue  # Zwischensumme geht ohne Rest auf
            add(fid, f.name, y, affected_metrics(fid), ref.reason, (fid,))
        if sp is not None and sp.b_reported is None:
            # Ein Betrag genügt: der Saldo „Finanzergebnis“ laut GuV
            add("finanzergebnis", "Finanzergebnis laut GuV", y, ["Erfolgsspaltung (Topf B)"], "Topf B nicht berechenbar",
                ("finanzergebnis",))
        div = s.dividend if s is not None else None
        if s is not None and (div is None or div.value is None):
            add("dividende", "Dividendenvorschlag für das Geschäftsjahr", y, affected_metrics("dividendensumme"),
                (div.note if div else ""), DIVIDEND_FIELDS)
        if s is not None:
            for key, label, fb, ff, _kind, _mat in RESERVE_GROUPS:
                if any(it.key == key and it.amount is None for it in s.reserve_items):
                    add(f"reserve_{key}", f"Stille Reserven/Lasten: {label}", y, RESERVE_AFFECTS[key],
                        "Korrektur nicht ermittelbar und nicht berücksichtigt (nicht 0)", (fb, ff))
            for it in s.reserve_items:
                if it.amount is None and it.key not in {g[0] for g in RESERVE_GROUPS}:
                    add(f"reserve_{it.key}", it.label, y, ["F1", "F3"], "Zusatzinstrument ohne Buch-/Zeitwert")
    def rank(g: Gap) -> int:                     # erst was Rechnungen blockiert, zuletzt reine Kontrollangaben
        return 0 if g.key in NEEDED_FIELDS + ("finanzergebnis", "goodwill", "dividende") else \
            1 if g.key.startswith("reserve_") else 2 if g.affected else 3

    return sorted(found.values(), key=rank)


def gap_reasons(case: AnalysisCase) -> dict[str, str]:
    return {x.get("key", ""): x.get("begründung", "") for x in case.workflow.limitations}


def set_gap_reasons(case: AnalysisCase, gaps: list[Gap], reasons: dict[str, str]) -> None:
    """Einschränkungen mit Wirkung und Begründung festhalten; Einträge geschlossener Lücken entfallen."""
    case.workflow.limitations = [
        {"key": f"{g.key}|{'/'.join(map(str, g.years))}", "lücke": g.text, "betroffen": ", ".join(g.affected) or "Kontrollen",
         "wirkung": g.note, "begründung": (reasons.get(g.key) or "").strip()} for g in gaps]


def current_reasons(case: AnalysisCase, gaps: list[Gap]) -> dict[str, str]:
    """Begründungen zu den aktuell bestehenden Lücken; bei geänderten Jahren ist neu zu begründen."""
    stored = gap_reasons(case)
    return {g.key: stored.get(f"{g.key}|{'/'.join(map(str, g.years))}", "") for g in gaps}


def gaps_without_reason(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[Gap]:
    gaps = data_gaps(case, res)
    rs = current_reasons(case, gaps)
    return [g for g in gaps if not rs[g.key].strip()]


def release_kind(case: AnalysisCase, res: Optional[AnalysisResult]) -> str:
    """Art der Freigabe, die beim aktuellen Stand möglich ist."""
    if is_test_run(case):
        return WF_TEST
    return WF_LIMITED if data_gaps(case, res) else WF_RELEASED


def is_released(case: AnalysisCase) -> bool:
    return case.workflow.status in RELEASE_STATUSES


# --------------------------------------------------------------------------- Schrittstatus
@dataclass
class StepState:
    number: int
    title: str
    done: bool
    detail: str
    provisional: bool = False     # erledigt, aber mit Datenlücken 

    @property
    def symbol(self) -> str:
        return "⬜" if not self.done else ("🟡" if self.provisional else "✅")

    @property
    def state_text(self) -> str:
        return "offen" if not self.done else ("vorläufig" if self.provisional else "erledigt")


def step_states(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[StepState]:
    blockers = frame_blockers(case)
    open_vals = unconfirmed(case)
    gaps = data_gaps(case, res)
    raw_gaps = [g for g in gaps if not g.key.startswith("reserve_")]
    testing = is_test_run(case)
    s1 = bool(case.values) and not blockers and not open_vals
    d1 = ("keine Rohwerte" if not case.values else
          f"Berichtsrahmen offen: {len(blockers)}" if blockers else
          f"{len(open_vals)} vorhandene Werte noch nicht geprüft" if open_vals else
          "simulierte Testdaten" if testing else "vorhandene Werte geprüft")
    if raw_gaps:
        d1 += f" · {len(raw_gaps)} Angaben fehlen"
    n_prop = res.open_reclass_count() if res else 0
    s2 = bool(case.values) and res is not None and n_prop == 0
    d2 = (f"{n_prop} Umbuchungsvorschläge offen" if n_prop else
          "Umbuchungen entschieden" if s2 else "noch nicht berechenbar")
    p2 = False
    if res and res.reserves_open():
        d2, p2 = d2 + " · stille Reserven/Lasten teils nicht ermittelbar", True
    if any(g.key == "goodwill" for g in gaps):
        d2, p2 = d2 + " · Goodwill fehlt", True
    if res and any(res.structures[y].missing or res.splits[y].missing for y in res.years):
        d2, p2 = d2 + " · Teilgrößen nicht berechenbar", True
    if s2 and open_vals:
        d2 += " · Werte aus Schritt 1 noch nicht geprüft"
    s3 = case.industry_confirmed
    d3 = "Vergleichsbranche gewählt" if s3 else "Vergleichsbranche noch nicht gewählt"
    not_comp = [_metric_name(METRIC_BY_ID[m].code) for m in res.selected if not res.metric(m, res.t).available] if res and res.t else []
    if not_comp:
        d3 += " · nicht berechenbar: " + ", ".join(not_comp)
    s4 = bool(case.qualitative.get(QUAL_REQUIRED))
    d4 = "Ergebnisse bewertet" if s4 else "Bewertung der Ergebnisse fehlt"
    roi = res.roi.get(res.t).get("roi") if res and res.t and res.roi.get(res.t) else None
    p4 = roi is not None and roi.value is None
    wf = case.workflow
    s5 = is_released(case)
    d5 = wf.status + (f" (Prüfer: {wf.reviewer})" if wf.reviewer and (s5 or wf.status == WF_REVIEW) else "")
    flags = [s1, s2, s3, s4, s5]
    details = [d1, d2, d3, d4, d5]
    prov = [bool(raw_gaps) or testing, p2 or (s2 and bool(open_vals)), bool(not_comp), p4, wf.status != WF_RELEASED]
    return [StepState(n, t, flags[i], details[i], prov[i]) for i, (n, t) in enumerate(STEPS)]


def ready_for_review(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[str]:
    """Gründe, warum die Analyse noch nicht zur Prüfung übergeben werden kann (Schritte 1–4, Lücken ohne Begründung)."""
    out = [f"Schritt {s.number} ({s.title}): {s.detail}" for s in step_states(case, res)[:4] if not s.done]
    for g in gaps_without_reason(case, res):
        out.append(f"Einschränkung ohne Begründung: {g.text}")
    return out


def unchecked_preview(case: AnalysisCase) -> str:
    """Text der Kennzeichnung „Ungeprüfte Vorschau“; leer, wenn alle vorhandenen Pflichtwerte abgehakt sind."""
    if not case.values:
        return ""
    c = check_counts(case)
    if c.open:
        return (f"Ungeprüfte Vorschau – {c.open} von {c.total} vorhandenen Pflichtwerten sind noch nicht geprüft. "
                "Ansehen gilt nicht als Bestätigung und nicht als Freigabe.")
    return ""


def provisional_reasons(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[str]:
    out = []
    if frame_blockers(case):
        out.append("Berichtsrahmen nicht bestätigt")
    n = len(unconfirmed(case))
    if n:
        out.append(f"{n} Pflichtwerte nicht geprüft")
    if is_test_run(case):
        out.append("simulierte Testdaten")
    if res is not None and res.open_reclass_count():
        out.append(f"{res.open_reclass_count()} Umbuchungsvorschläge offen")
    for g in data_gaps(case, res):
        out.append(f"{g.text} fehlt" if not g.key.startswith(("reserve_", "goodwill"))
                   else f"{g.text} nicht ermittelbar" if g.key != "goodwill" else g.text)
    if not is_released(case):
        out.append(f"nicht freigegeben (Status: {case.workflow.status})")
    return out


def case_status(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[tuple[str, str, str]]:
    """Vier getrennte Angaben zum Stand: (Bezeichnung, Text, Ampel ok/offen/hinweis)."""
    c, gaps = check_counts(case), data_gaps(case, res)
    data = ("Daten", "keine Rohwerte" if not case.values else f"{len(gaps)} {'Lücke' if len(gaps) == 1 else 'Lücken'}" if gaps else "vollständig",
            "ok" if case.values and not gaps else "offen")
    text = f"{c.total - c.open} von {c.total} geprüft"
    check = ("Menschliche Prüfung", text, "ok" if c.total and not c.open else "offen")
    state = ("Bearbeitung/Freigabe", case.workflow.status, "ok" if case.workflow.status == WF_RELEASED else
             "hinweis" if is_released(case) else "offen")
    mode = " · ".join(x for x in ("Demofall" if case.is_demo else "", "Testdaten" if case.is_test_data else "",
                                  ) if x)
    return [data, check, state, ("Betriebsart", mode or "regulär", "hinweis" if mode else "ok")]


# --------------------------------------------------------------------------- Prüfliste und Freigabe
def checklist_items(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[tuple[str, str]]:
    n_acc = sum(1 for r in case.reclassifications if r.status == RC_ACCEPTED)
    n_rej = sum(1 for r in case.reclassifications if r.status == RC_REJECTED)
    failed = [c for c in res.all_controls() if c.ok is False] if res else []
    reserves = res.reserves_open() if res else {}
    from .industry import load_datasets

    ds = load_datasets().get(case.industry_dataset or "") if case.industry_confirmed else None
    return [
        ("stichprobe", "Stichprobe: mindestens fünf Werte anhand der Fundstelle (Seite, Textstelle) im Bericht "
                       "nachgeprüft"),
        ("rahmen", "Berichtsrahmen geprüft (IFRS-Konzernabschluss, Geschäftsjahr, Einheit, GuV-Verfahren)"),
        ("reserven", "Stille Reserven/Lasten bei Finanzinstrumenten geprüft"
                     + (f" – nicht ermittelbar: {', '.join(str(y) for y in reserves)}" if reserves else "")),
        ("umbuchungen", f"Zuordnungen der Erfolgsspaltung geprüft ({n_acc} übernommen, {n_rej} verworfen)"),
        ("branche", "Wahl der Vergleichsbranche geprüft (" + (ds.meta["branche"] if ds else "kein Datensatz") + ")"),
        ("warnungen", "Offene Warnungen und Kontrollen geprüft"
                      + (f" ({len(failed)} Kontrolle(n) nicht erfüllt)" if failed else " (alle Kontrollen erfüllt)")),
        ("bewertung", "Bewertung der Ergebnisse nachvollzogen"),
    ]


def sync_release(case: AnalysisCase) -> bool:
    """Eine Freigabe gilt nur für den freigegebenen Datenstand; spätere Änderungen setzen auf Entwurf zurück."""
    wf = case.workflow
    if is_released(case) and wf.released_fingerprint != release_fingerprint(case):
        wf.status, wf.released_fingerprint, wf.released_at = WF_DRAFT, None, None
        wf.limits_accepted, wf.checklist = False, {}
        wf.history.append({"zeit": _now(), "aktion": "Freigabe aufgehoben", "person": "",
                           "notiz": "Daten nach der Freigabe geändert"})
        return True
    return False


def submit(case: AnalysisCase, res: Optional[AnalysisResult], editor: str) -> Optional[str]:
    wf = case.workflow
    if not editor.strip():
        return "Bitte den Namen der bearbeitenden Person eintragen."
    if wf.status not in (WF_DRAFT, WF_QUERY):
        return f"Übergabe nur aus „{WF_DRAFT}“ oder „{WF_QUERY}“ möglich (aktuell: {wf.status})."
    missing = ready_for_review(case, res)
    if missing:
        return "Noch nicht vollständig: " + "; ".join(missing)
    gaps = data_gaps(case, res)
    set_gap_reasons(case, gaps, current_reasons(case, gaps))   # Stand der Einschränkungen bei der Übergabe
    wf.editor, wf.status, wf.checklist, wf.limits_accepted = editor.strip(), WF_REVIEW, {}, False
    wf.history.append({"zeit": _now(), "aktion": "zur Prüfung übergeben", "person": wf.editor, "notiz": ""})
    return None


def release(case: AnalysisCase, res: Optional[AnalysisResult], reviewer: str, checklist: dict[str, bool],
            accept_limits: bool = False) -> Optional[str]:
    wf = case.workflow
    if wf.status != WF_REVIEW:
        return "Freigabe nur im Status „in Prüfung“ möglich."
    if not reviewer.strip():
        return "Bitte den Namen der prüfenden Person eintragen."
    if _norm(reviewer) == _norm(wf.editor):
        return "Bearbeitende und prüfende Person sind identisch – Freigabe nach dem Vier-Augen-Prinzip nicht möglich."
    missing = ready_for_review(case, res)   # seit der Übergabe geänderte Daten erneut prüfen
    if missing:
        return "Freigabe nicht möglich: " + "; ".join(missing)
    open_items = [label for key, label in checklist_items(case, res) if not checklist.get(key)]
    if open_items:
        return "Prüfliste unvollständig: " + "; ".join(open_items)
    gaps = data_gaps(case, res)
    if gaps and not accept_limits:
        return (f"Es bestehen {len(gaps)} Einschränkung(en). Bitte ausdrücklich akzeptieren oder die Analyse mit einer "
                "Rückfrage zurückgeben.")
    set_gap_reasons(case, gaps, current_reasons(case, gaps))
    wf.reviewer, wf.checklist, wf.limits_accepted = reviewer.strip(), dict(checklist), bool(gaps)
    wf.status, wf.released_at = release_kind(case, res), _now()
    wf.released_fingerprint = release_fingerprint(case)
    wf.query_note = ""
    wf.history.append({"zeit": wf.released_at, "aktion": wf.status, "person": wf.reviewer,
                       "notiz": f"{len(gaps)} Einschränkung(en) akzeptiert" if gaps else ""})
    return None


def send_back(case: AnalysisCase, reviewer: str, note: str) -> Optional[str]:
    wf = case.workflow
    if wf.status != WF_REVIEW:
        return "Rückfrage nur im Status „in Prüfung“ möglich."
    if not reviewer.strip():
        return "Bitte den Namen der prüfenden Person eintragen."
    if _norm(reviewer) == _norm(wf.editor):
        return "Bearbeitende und prüfende Person sind identisch."
    if not note.strip():
        return "Bitte die Rückfrage an die bearbeitende Person formulieren."
    wf.reviewer, wf.status, wf.query_note = reviewer.strip(), WF_QUERY, note.strip()
    wf.history.append({"zeit": _now(), "aktion": "Rückfrage", "person": wf.reviewer, "notiz": wf.query_note})
    return None


def import_problems(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[str]:
    """Voraussetzungen eines importierten Bearbeitungs-/Freigabestatus prüfen (nicht nur dem Statusfeld vertrauen)."""
    wf = case.workflow
    if wf.status in (WF_DRAFT, WF_QUERY):
        return []
    if wf.status != WF_REVIEW and wf.status not in RELEASE_STATUSES:
        return [f"unbekannter Status „{wf.status}“"]
    out = list(ready_for_review(case, res))
    if not wf.editor.strip():
        out.append("bearbeitende Person fehlt")
    if wf.status in RELEASE_STATUSES:
        if not wf.reviewer.strip() or _norm(wf.reviewer) == _norm(wf.editor):
            out.append("keine zweite prüfende Person")
        if any(not wf.checklist.get(k) for k, _ in checklist_items(case, res)):
            out.append("Prüfliste unvollständig")
        if data_gaps(case, res) and not wf.limits_accepted:
            out.append("Einschränkungen nicht akzeptiert")
        if wf.status != release_kind(case, res):
            out.append(f"Freigabeart passt nicht zum Datenstand (möglich: {release_kind(case, res)})")
        if wf.released_fingerprint != release_fingerprint(case):
            out.append("Datenstand weicht vom freigegebenen Stand ab")
    return out


def validate_import(case: AnalysisCase) -> list[str]:
    """Prüfart älterer Exporte kennzeichnen und nicht belegte Status auf „Entwurf“ zurücksetzen."""
    from .calc.engine import analyze

    for v in case.values:
        if v.confirmed and v.confirm_mode not in (CONFIRM_SINGLE, CONFIRM_TEST):
            v.confirm_mode = CONFIRM_TEST if TEST_MARK in (v.confirmed_by or "") else CONFIRM_UNKNOWN
        elif not v.confirmed:
            v.confirm_mode = ""
    msgs = []
    old = sum(1 for v in values_to_confirm(case) if v.confirm_mode == CONFIRM_UNKNOWN)
    if old:
        msgs.append(f"{old} Werte stammen aus einem älteren Export ohne Angabe, ob sie einzeln oder gesammelt bestätigt "
                    "wurden. Sie gelten als nicht geprüft; bitte in Schritt 1 einzeln prüfen.")
    res = analyze(case) if case.values and not frame_blockers(case) else None
    problems = import_problems(case, res)
    if problems:
        wf = case.workflow
        old_status = wf.status
        wf.history.append({"zeit": _now(), "aktion": "Status beim Import zurückgesetzt", "person": "",
                           "notiz": f"{old_status}: " + "; ".join(problems[:6])})
        wf.status, wf.released_at, wf.released_fingerprint = WF_DRAFT, None, None
        wf.checklist, wf.limits_accepted = {}, False
        msgs.append(f"Der Status „{old_status}“ wurde nicht übernommen und auf „{WF_DRAFT}“ gesetzt: "
                    + "; ".join(problems[:4]) + (" …" if len(problems) > 4 else "") + ".")
    return msgs
