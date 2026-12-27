"""ROI-Kennzahlensystem (Formelblatt Abschnitt 5, Folie 180).

Beide Äste verwenden dieselbe Erfolgsgröße A (Jahresendwerte, keine Durchschnitte):
ROI = (A / Umsatz) × (Umsatz / SBS) = (A / EK) × (EK / SBS) = A / SBS.
Detailzweige werden nur gezeigt, soweit belegte Werte vorliegen; Restgrößen sind als solche
gekennzeichnet. Es werden keine Materialkosten o. Ä. erfunden.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ..methods import MethodProfile
from .inputs import Inputs
from .split import SplitResult
from .structure import Control, StructureResult


@dataclass
class Node:
    node_id: str
    label: str
    value: Optional[float]
    unit: str              # "quote", "faktor", "betrag"
    formula: str = ""
    kind: str = "kennzahl"  # kennzahl / betrag / rest / fehlt
    note: str = ""
    parent: Optional[str] = None
    hypothesis: str = "○"


@dataclass
class RoiTree:
    year: int
    nodes: list[Node] = field(default_factory=list)
    controls: list[Control] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def get(self, node_id: str) -> Optional[Node]:
        return next((n for n in self.nodes if n.node_id == node_id), None)


def _q(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def build_roi(inp: Inputs, year: int, s: StructureResult, sp: SplitResult, profile: MethodProfile) -> RoiTree:
    t = RoiTree(year=year)
    a, u = sp.a, inp.val("umsatz", year)
    sbs, ek = s.sbs, s.ek
    roi = _q(a, sbs)
    ur, ku = _q(a, u), _q(u, sbs)
    ekr, ekq = _q(a, ek), _q(ek, sbs)
    n = t.nodes
    n.append(Node("roi", "ROI", roi, "quote", "A / SBS", hypothesis="↑"))
    n.append(Node("ur", "Umsatzrentabilität (bereinigt)", ur, "quote", "A / Umsatz", parent="roi", hypothesis="↑"))
    n.append(Node("ku", "Kapitalumschlag", ku, "faktor", "Umsatz / SBS", parent="roi", hypothesis="↑"))
    ekr_note = "Baumgröße A/EK (vor Zinsen); nicht gleich E8 = (A+B)/EK"
    if ek is not None and ek < 0:
        ekr_note += "; EK negativ – nicht wie üblich interpretierbar"
    n.append(Node("ekr", "EK-Rentabilität (Baum)", ekr, "quote", "A / EK", note=ekr_note, parent="roi",
                  hypothesis="↑"))
    n.append(Node("ekq", "EK-Quote (bereinigt)", ekq, "quote", "EK / SBS", parent="roi", hypothesis="↑"))
    # rechter Ast: Erfolg
    n.append(Node("a", "Topf A (ordentlicher Betriebserfolg)", a, "betrag", "Betriebsleistung − Betriebsaufwand (bereinigt)",
                  "betrag", sp.state_label if sp.n_proposed else "", parent="ur"))
    n.append(Node("umsatz", "Umsatz", u, "betrag", "", "betrag", parent="ur"))
    bl, ba = sp.betriebsleistung, sp.betriebsaufwand
    n.append(Node("bl", "Betriebsleistung (bereinigt)", bl, "betrag", "Umsatz + Lizenz-/Provisionserträge + sonstige "
                  "betriebliche Erträge − umgebuchte Erträge", "betrag", sp.bl_note, parent="a"))
    if bl is not None and u is not None:
        n.append(Node("bl_rest", "Sonstige Betriebsleistung (Restgröße)", bl - u, "betrag",
                      "Betriebsleistung (bereinigt) − Umsatz", "rest", parent="bl"))
    n.append(Node("ba", "Betriebsaufwand (bereinigt)", ba, "betrag",
                  "UKV: Betriebsleistung laut GuV − Betriebsergebnis, ± umgebuchte Aufwendungen/Erträge", "betrag",
                  parent="a"))
    mat, pers, afa = (inp.get(f, year) for f in ("materialaufwand", "personalaufwand", "planmaessige_afa"))
    if ba is not None:
        if mat.value is not None and pers.value is not None and afa.value is not None:
            for nid, r in (("mat", mat), ("pers", pers), ("afa", afa)):
                n.append(Node(nid, r.name, r.value, "betrag", "Anhang (Kostenarten)", "betrag", parent="ba"))
            n.append(Node("ba_rest", "Sonstige betriebliche Aufwendungen (Restgröße)",
                          ba - mat.value - pers.value - afa.value, "betrag",
                          "Betriebsaufwand (bereinigt) − Material − Personal − planmäßige AfA", "rest", parent="ba"))
        else:
            miss = [r for r in (mat, pers, afa) if r.value is None]
            for r in miss:
                n.append(Node(f"miss_{r.field_id}", r.name, None, "betrag", "", "fehlt",
                              f"nicht verfügbar ({r.reason}); keine Ersatzgröße erfunden", parent="ba"))
            fk = [inp.get(f, year) for f in ("umsatzkosten", "vertriebskosten", "fue_kosten", "verwaltungskosten",
                                             "sonst_betr_aufwendungen")]
            avail = [r for r in fk if r.value is not None]
            if avail:
                t.notes.append("Kostenarten unvollständig – Betriebsaufwand ersatzweise nach UKV-Funktionskosten laut "
                               "GuV gegliedert (Umsatzkosten sind nicht Materialaufwand).")
                for r in avail:
                    n.append(Node(f"fk_{r.field_id}", r.name + " (laut GuV)", abs(r.value), "betrag", "UKV-Funktionskosten",
                                  "betrag", parent="ba"))
                n.append(Node("ba_rest_ukv", "Bereinigungseffekte und nicht gesondert ausgewiesene Posten (Restgröße)",
                              ba - sum(abs(r.value) for r in avail), "betrag",
                              "Betriebsaufwand (bereinigt) − ausgewiesene Funktionskosten", "rest", parent="ba"))
    # linker/unterer Ast: Kapital
    n.append(Node("sbs", "Strukturbilanzsumme", sbs, "betrag", "AV + UV = EK + FK", "betrag", parent="ku"))
    n.append(Node("av", "Anlagevermögen", s.av, "betrag", parent="sbs", kind="betrag"))
    n.append(Node("uv", "Umlaufvermögen", s.uv, "betrag", parent="sbs", kind="betrag"))
    fl, fo, vo = s.fluessig, inp.val("ford_lul", year), s.vorraete
    for nid, label, v in (("fl", "Flüssige Mittel + kurzfr. Finanzanlagen", fl), ("fo", "Forderungen LuL", fo),
                          ("vo", "Vorräte", vo)):
        n.append(Node(nid, label, v, "betrag", parent="uv", kind="betrag" if v is not None else "fehlt"))
    if s.uv is not None and None not in (fl, fo, vo):
        n.append(Node("uv_rest", "Sonstiges UV (Restgröße)", s.uv - fl - fo - vo, "betrag",
                      "UV − flüssig − Forderungen LuL − Vorräte", "rest", parent="uv"))
    n.append(Node("ek", "EK bilanzanalytisch", ek, "betrag", parent="ekr", kind="betrag"))
    n.append(Node("fk", "Fremdkapital", s.fk, "betrag", parent="sbs", kind="betrag"))
    n.append(Node("lfk", "Langfristiges FK", s.langfr_fk, "betrag", parent="fk", kind="betrag"))
    n.append(Node("kfk", "Kurzfristiges FK", s.kurzfr_fk, "betrag", parent="fk", kind="betrag"))
    # Kontrollen
    if None not in (roi, ur, ku):
        t.controls.append(Control(f"ROI − Umsatzrentabilität × Kapitalumschlag {year}", ur * ku, roi, 1e-9))
    if None not in (roi, ekr, ekq):
        t.controls.append(Control(f"ROI − EK-Rentabilität × EK-Quote {year}", ekr * ekq, roi, 1e-9))
    if s.sbs is not None and s.sbs_passiva is not None:
        t.controls.append(Control(f"AV + UV − (EK + FK) {year}", s.sbs, s.sbs_passiva, profile.tolerance_balance))
    return t
