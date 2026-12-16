"""Planung kleiner Extraktionsbatches (deterministisch, ohne Modellaufrufe).

Statt alle ausgewählten Seiten mit sämtlichen Feldern in einem Auftrag zu senden, wird je Abschlussbestandteil
(Bilanz, GuV, Kapitalflussrechnung) bzw. je Anhangthema geplant:

1. Seiten bilden Seitengruppen: zusammenhängende Seiten desselben Bestandteils (Tabelle + Folgeseite) bleiben
   zusammen, damit Jahresüberschriften und Einheiten mitgesendet werden.
2. Seitengruppen werden nach Textumfang (`SAIA_BATCH_CHARS`) zu Seitenpaketen gebündelt. Eine Gruppe, die allein
   größer ist, wird trotzdem vollständig gesendet und als „übergroß“ markiert – Seiten werden nie weggelassen.
3. Die Felder eines Bestandteils werden in gleich große Gruppen mit höchstens `SAIA_BATCH_FIELDS` Feldern geteilt.
4. Jede Kombination aus Seitenpaket und Feldgruppe ist ein Batch mit eigenem, kleinem Ausgabebudget.

Bei abgeschnittener Antwort teilt `split_fields` den betroffenen Batch begrenzt (höchstens `MAX_SPLIT_DEPTH`-mal)
in zwei Hälften, statt mehr Tokens anzufordern.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

from .fields import STAGE_MAIN, STAGE_NOTES, FieldDef

MAIN_GROUPS = ("Bilanz", "GuV", "Kapitalflussrechnung")
MAX_SPLIT_DEPTH = 2
TOKENS_BASE = 500            # Metaangaben, JSON-Gerüst, Warnungen
TOKENS_PER_ITEM = 150        # je Feld und Jahr (kurzer Beleg)
TOKENS_PER_NOT_FOUND = 40
YEARS_PER_FIELD = 2          # Geschäftsjahr und Vorjahr


@dataclass
class Batch:
    batch_id: str
    stage: str
    group: str
    doc_role: str
    pages: list[int]
    field_ids: list[str]
    chars: int = 0
    oversize: bool = False
    depth: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def answer_budget(n_fields: int, reserve: int, cap: int) -> int:
    """Ausgabebudget je Batch: kurze JSON-Antwort plus ggf. Reserve für die Denkphase, begrenzt durch `cap`."""
    need = TOKENS_BASE + n_fields * (YEARS_PER_FIELD * TOKENS_PER_ITEM + TOKENS_PER_NOT_FOUND)
    return int(min(cap, need + reserve))


def page_groups(pages: list[int]) -> list[list[int]]:
    """Zusammenhängende Seiten (p, p+1, …) bilden eine Gruppe (Tabelle mit Folgeseiten)."""
    groups: list[list[int]] = []
    for p in sorted(set(pages)):
        if groups and p == groups[-1][-1] + 1:
            groups[-1].append(p)
        else:
            groups.append([p])
    return groups


def pack_pages(groups: list[list[int]], page_chars: Callable[[int], int], max_chars: int) -> list[tuple[list[int], int, bool]]:
    """Seitengruppen nach Textumfang bündeln. Gibt (Seiten, Zeichen, übergroß) zurück; keine Seite fällt weg."""
    packs: list[tuple[list[int], int, bool]] = []
    cur: list[int] = []
    cur_chars = 0
    for g in groups:
        gc = sum(page_chars(p) for p in g)
        if cur and cur_chars + gc > max_chars:
            packs.append((cur, cur_chars, False))
            cur, cur_chars = [], 0
        if not cur and gc > max_chars:
            packs.append((list(g), gc, True))
            continue
        cur = cur + list(g)
        cur_chars += gc
    if cur:
        packs.append((cur, cur_chars, False))
    return packs


def chunk_fields(field_ids: list[str], max_fields: int) -> list[list[str]]:
    """Gleich große Feldgruppen mit höchstens `max_fields` Feldern (Reihenfolge des Katalogs bleibt erhalten)."""
    if not field_ids:
        return []
    n = math.ceil(len(field_ids) / max_fields)
    size = math.ceil(len(field_ids) / n)
    return [field_ids[i:i + size] for i in range(0, len(field_ids), size)]


def _main_group_of(label: str) -> Optional[str]:
    for g in MAIN_GROUPS:
        if label.startswith(g):
            return g
    return None


def plan_main(selected_pages: list[int], page_selection_info: list[dict], fields: list[FieldDef],
              page_chars: Callable[[int], int], max_fields: int, max_chars: int, doc_role: str,
              prefix: str = "H") -> list[Batch]:
    """Batches für die Haupttabellen: je Bestandteil nur dessen Seiten (inkl. Folgeseiten) und Felder."""
    label = {r["pdf_page"]: r["statement"] for r in page_selection_info if r["pdf_page"] in selected_pages}
    pages_by_group: dict[str, list[int]] = {g: [] for g in MAIN_GROUPS}
    for p in selected_pages:
        g = _main_group_of(label.get(p, "")) or ""
        if g:
            pages_by_group[g].append(p)
    unassigned = [p for p in selected_pages if not any(p in v for v in pages_by_group.values())]
    batches: list[Batch] = []
    for g in MAIN_GROUPS:
        fids = [f.field_id for f in fields if f.statement == g]
        pages = sorted(set(pages_by_group[g] + unassigned))  # nicht zuordenbare Seiten gehen überall mit
        if not fids:
            continue
        if not pages:  # kein Seitenkandidat: Felder trotzdem gegen alle ausgewählten Seiten prüfen
            pages = sorted(selected_pages)
        packs = pack_pages(page_groups(pages), page_chars, max_chars)
        chunks = chunk_fields(fids, max_fields)
        for pi, (pp, chars, over) in enumerate(packs, 1):
            for fi, chunk in enumerate(chunks, 1):
                bid = f"{prefix}-{g[:3]}-S{pi}-F{fi}"
                batches.append(Batch(bid, STAGE_MAIN, g, doc_role, pp, chunk, chars, over))
    other = [f.field_id for f in fields if f.statement not in MAIN_GROUPS]
    if other:  # Felder ohne eigenen Bestandteil gegen alle Seiten
        for pi, (pp, chars, over) in enumerate(pack_pages(page_groups(selected_pages), page_chars, max_chars), 1):
            for fi, chunk in enumerate(chunk_fields(other, max_fields), 1):
                batches.append(Batch(f"{prefix}-Son-S{pi}-F{fi}", STAGE_MAIN, "Sonstige", doc_role, pp, chunk, chars,
                                     over))
    return batches


def plan_notes(note_pages: list[int], scores: list[dict], fields: list[FieldDef], page_chars: Callable[[int], int],
               max_fields: int, max_chars: int, doc_role: str, prefix: str = "A",
               label: str = "Anhang") -> list[Batch]:
    """Anhangbatches: Felder werden nach ihren Trefferseiten (Thema) gruppiert; jeder Batch erhält nur die Seiten,
    auf denen die Suchbegriffe seiner Felder vorkommen. Ausgewählte Seiten ohne Feldzuordnung gehen nicht verloren."""
    hit: dict[str, list[int]] = {}
    for s in scores:
        if s["pdf_page"] in note_pages:
            for fid in s["fields"]:
                hit.setdefault(fid, []).append(s["pdf_page"])
    fids = [f.field_id for f in fields]
    with_pages = [f for f in fids if hit.get(f)]
    without = [f for f in fids if not hit.get(f)]
    # Thema = erste (beste) Trefferseite; Felder mit gleicher Seitenmenge bleiben zusammen
    topics: dict[tuple[int, ...], list[str]] = {}
    for f in with_pages:
        topics.setdefault(tuple(sorted(set(hit[f]))), []).append(f)
    batches: list[Batch] = []
    n = 0
    for pages_t, flist in sorted(topics.items(), key=lambda kv: kv[0]):
        packs = pack_pages(page_groups(list(pages_t)), page_chars, max_chars)
        for pi, (pp, chars, over) in enumerate(packs, 1):
            for fi, chunk in enumerate(chunk_fields(flist, max_fields), 1):
                n += 1
                batches.append(Batch(f"{prefix}-{n:02d}", STAGE_NOTES, f"{label} S. " + ",".join(map(str, pages_t)), doc_role,
                                     pp, chunk, chars, over))
    covered = {p for b in batches for p in b.pages}
    rest_pages = [p for p in note_pages if p not in covered]
    if without and note_pages:
        # Felder ohne Seitentreffer: gegen alle ausgewählten Anhangseiten (paketweise)
        for pi, (pp, chars, over) in enumerate(pack_pages(page_groups(note_pages), page_chars, max_chars), 1):
            for fi, chunk in enumerate(chunk_fields(without, max_fields), 1):
                n += 1
                batches.append(Batch(f"{prefix}-{n:02d}", STAGE_NOTES, f"{label} (ohne Seitentreffer)", doc_role, pp, chunk,
                                     chars, over))
    elif rest_pages and fids:
        n += 1
        pp = rest_pages
        batches.append(Batch(f"{prefix}-{n:02d}", STAGE_NOTES, f"{label} (übrige Seiten)", doc_role, pp, fids[:max_fields],
                             sum(page_chars(p) for p in pp), sum(page_chars(p) for p in pp) > max_chars))
    return batches


def split_fields(b: Batch) -> list[Batch]:
    """Betroffenen Batch begrenzt verkleinern: Feldliste halbieren (gleiche Seiten)."""
    if len(b.field_ids) < 2 or b.depth >= MAX_SPLIT_DEPTH:
        return []
    mid = math.ceil(len(b.field_ids) / 2)
    return [Batch(f"{b.batch_id}{s}", b.stage, b.group, b.doc_role, list(b.pages), part, b.chars, b.oversize,
                  b.depth + 1) for s, part in (("a", b.field_ids[:mid]), ("b", b.field_ids[mid:]))]


def split_pages(b: Batch, page_chars: Callable[[int], int]) -> list[Batch]:
    """Bei Kontextüberschreitung: Seitengruppen auf zwei Batches verteilen (keine Seite fällt weg)."""
    groups = page_groups(b.pages)
    if len(groups) < 2 or b.depth >= MAX_SPLIT_DEPTH:
        return []
    mid = math.ceil(len(groups) / 2)
    parts = [sum(groups[:mid], []), sum(groups[mid:], [])]
    return [Batch(f"{b.batch_id}{s}", b.stage, b.group, b.doc_role, pp, list(b.field_ids),
                  sum(page_chars(p) for p in pp), b.oversize, b.depth + 1) for s, pp in zip(("p", "q"), parts)]


__all__ = ["Batch", "answer_budget", "page_groups", "pack_pages", "chunk_fields", "plan_main", "plan_notes",
           "split_fields", "split_pages", "MAX_SPLIT_DEPTH"]
