"""Ablauf nach Abbildung 1 der Konzeption (5 Schritte) und Freigabe nach dem Vier-Augen-Prinzip.

Reine Logik ohne Oberfläche und ohne KI: Schrittstatus, Prüfstatus der Werte, Konflikte im Berichtsrahmen,
vorläufige Kennzeichnung, Prüfliste und Statuswechsel (Entwurf -> in Prüfung -> freigegeben bzw. Rückfrage).
Es gibt keine Benutzerkonten; Namen werden eingetragen, gleiche Namen verhindern die Freigabe.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from .calc.engine import AnalysisResult, case_fingerprint
from .fields import SCOPE_CORE
from .models import (
    QUAL_REQUIRED,
    RC_ACCEPTED,
    RC_REJECTED,
    WF_DRAFT,
    WF_QUERY,
    WF_RELEASED,
    WF_REVIEW,
    AnalysisCase,
    ExtractedValue,
)

# Angaben des Berichtsrahmens, die vor jeder Berechnung eindeutig sein müssen
CRITICAL_META = ["standard", "statement_type", "fiscal_year", "currency", "unit", "pl_method"]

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

    extra = json.dumps([[v.key, v.confirmed] for v in case.values] + [case.qualitative, case.industry_confirmed],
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
    return out


def values_to_confirm(case: AnalysisCase) -> list[ExtractedValue]:
    """Pflichtfelder (Kernumfang) der Analysejahre t und t−1."""
    years = set(case.analysis_years())
    return [v for v in case.values if v.fiscal_year in years and v.fdef is not None and v.fdef.scope == SCOPE_CORE]


def unconfirmed(case: AnalysisCase) -> list[ExtractedValue]:
    return [v for v in values_to_confirm(case) if not v.confirmed]


def confirm_values(case: AnalysisCase, values: list[ExtractedValue], name: str) -> int:
    now, n = _now(), 0
    for v in values:
        if not v.confirmed:
            v.confirmed_at, v.confirmed_by = now, name.strip()
            n += 1
    if n:
        case.change_log.append({"zeit": now, "feld": "Prüfstatus Rohwerte", "jahr": None, "original": None, "alt": None,
                                "neu": f"{n} geprüft und übernommen", "grund": f"Bestätigung durch {name or '–'}"})
    return n


def unconfirm_value(case: AnalysisCase, v: ExtractedValue) -> None:
    v.confirmed_at, v.confirmed_by = None, ""


# --------------------------------------------------------------------------- Schrittstatus
@dataclass
class StepState:
    number: int
    title: str
    done: bool
    detail: str


def step_states(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[StepState]:
    blockers = frame_blockers(case)
    open_vals = unconfirmed(case)
    s1 = bool(case.values) and not blockers and not open_vals
    d1 = ("keine Rohwerte" if not case.values else
          f"Berichtsrahmen offen: {len(blockers)}" if blockers else
          f"{len(open_vals)} Werte noch nicht geprüft" if open_vals else "Werte geprüft und übernommen")
    n_prop = res.open_reclass_count() if res else 0
    s2 = bool(case.values) and n_prop == 0
    d2 = f"{n_prop} Umbuchungsvorschläge offen" if n_prop else "Umbuchungen entschieden"
    if res and res.reserves_open():
        d2 += " · stille Reserven teils nicht ermittelbar (vorläufig)"
    if res and res.goodwill_open():
        d2 += " · Goodwill nicht separat erfasst (vorläufig)"
    s3 = case.industry_confirmed
    d3 = "Vergleichsbranche gewählt" if s3 else "Vergleichsbranche noch nicht gewählt"
    s4 = bool(case.qualitative.get(QUAL_REQUIRED))
    d4 = "Ergebnisse bewertet" if s4 else "Bewertung der Ergebnisse fehlt"
    wf = case.workflow
    s5 = wf.status == WF_RELEASED
    d5 = wf.status + (f" (Prüfer: {wf.reviewer})" if wf.reviewer and wf.status in (WF_REVIEW, WF_RELEASED) else "")
    flags = [s1, s2, s3, s4, s5]
    details = [d1, d2, d3, d4, d5]
    return [StepState(n, t, flags[i], details[i]) for i, (n, t) in enumerate(STEPS)]


def ready_for_review(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[str]:
    """Gründe, warum die Analyse noch nicht zur Prüfung übergeben werden kann (Schritte 1–4)."""
    return [f"Schritt {s.number} ({s.title}): {s.detail}" for s in step_states(case, res)[:4] if not s.done]


def provisional_reasons(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[str]:
    out = []
    if frame_blockers(case):
        out.append("Berichtsrahmen nicht bestätigt")
    n = len(unconfirmed(case))
    if n:
        out.append(f"{n} Pflichtwerte nicht geprüft")
    if res is not None:
        if res.open_reclass_count():
            out.append(f"{res.open_reclass_count()} Umbuchungsvorschläge offen")
        for y, groups in res.reserves_open().items():
            out.append(f"stille Reserven/Lasten {y} nicht ermittelbar ({', '.join(groups)})")
        if res.goodwill_open():
            out.append("Goodwill nicht separat erfasst (" + ", ".join(map(str, res.goodwill_open())) + ")")
    if case.workflow.status != WF_RELEASED:
        out.append(f"nicht freigegeben (Status: {case.workflow.status})")
    return out


# --------------------------------------------------------------------------- Prüfliste und Freigabe
def checklist_items(case: AnalysisCase, res: Optional[AnalysisResult]) -> list[tuple[str, str]]:
    n_acc = sum(1 for r in case.reclassifications if r.status == RC_ACCEPTED)
    n_rej = sum(1 for r in case.reclassifications if r.status == RC_REJECTED)
    failed = [c for c in res.all_controls() if c.ok is False] if res else []
    reserves = res.reserves_open() if res else {}
    from .industry import load_datasets

    ds = load_datasets().get(case.industry_dataset or "")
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
    if wf.status == WF_RELEASED and wf.released_fingerprint != release_fingerprint(case):
        wf.status, wf.released_fingerprint, wf.released_at = WF_DRAFT, None, None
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
    wf.editor, wf.status, wf.checklist = editor.strip(), WF_REVIEW, {}
    wf.history.append({"zeit": _now(), "aktion": "zur Prüfung übergeben", "person": wf.editor, "notiz": ""})
    return None


def release(case: AnalysisCase, res: Optional[AnalysisResult], reviewer: str, checklist: dict[str, bool]) -> Optional[str]:
    wf = case.workflow
    if wf.status != WF_REVIEW:
        return "Freigabe nur im Status „in Prüfung“ möglich."
    if not reviewer.strip():
        return "Bitte den Namen der prüfenden Person eintragen."
    if _norm(reviewer) == _norm(wf.editor):
        return "Bearbeitende und prüfende Person sind identisch – Freigabe nach dem Vier-Augen-Prinzip nicht möglich."
    open_items = [label for key, label in checklist_items(case, res) if not checklist.get(key)]
    if open_items:
        return "Prüfliste unvollständig: " + "; ".join(open_items)
    wf.reviewer, wf.checklist = reviewer.strip(), dict(checklist)
    wf.status, wf.released_at = WF_RELEASED, _now()
    wf.released_fingerprint = release_fingerprint(case)
    wf.query_note = ""
    wf.history.append({"zeit": wf.released_at, "aktion": "freigegeben", "person": wf.reviewer, "notiz": ""})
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
