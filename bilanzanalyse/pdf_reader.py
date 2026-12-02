"""PDF-Verarbeitung: Text je Seite lesen, gedruckte Seitenzahlen ableiten.

Es wird immer das vollständige Dokument gelesen. Die Zuordnung zu den
ursprünglichen PDF-Seiten (1-basiert) bleibt in `PdfDocument.pages` erhalten.
"""
from __future__ import annotations

import hashlib
import io
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from pypdf import PdfReader
from pypdf.errors import DependencyError, FileNotDecryptedError, PdfReadError

# pypdf meldet bei Sonderschriften viele harmlose Warnungen.
logging.getLogger("pypdf").setLevel(logging.ERROR)

MIN_CHARS_PER_PAGE = 80  # darunter gilt eine Seite als (nahezu) textlos


class PdfProblem(Exception):
    """Verständliche Ablehnung einer PDF-Datei."""


@dataclass
class PdfDocument:
    doc_hash: str
    filename: str
    pages: list[str]  # Index 0 = PDF-Seite 1
    printed_labels: list[Optional[str]] = field(default_factory=list)
    printed_offset: Optional[int] = None
    text_pages: int = 0

    @property
    def page_count(self) -> int:
        return len(self.pages)

    def page_text(self, pdf_page: int) -> str:
        """Text einer PDF-Seite (1-basiert)."""
        if 1 <= pdf_page <= len(self.pages):
            return self.pages[pdf_page - 1]
        return ""

    def printed_label(self, pdf_page: int) -> Optional[str]:
        if 1 <= pdf_page <= len(self.printed_labels):
            return self.printed_labels[pdf_page - 1]
        return None


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_pdf(data: bytes, filename: str) -> PdfDocument:
    if not data or not data.lstrip()[:5].startswith(b"%PDF"):
        raise PdfProblem("Die Datei ist keine gültige PDF-Datei.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            # Viele Geschäftsberichte sind nur mit Rechteschutz (leeres Benutzerpasswort) versehen.
            try:
                ok = reader.decrypt("")
            except DependencyError as exc:  # pragma: no cover - nur bei fehlender Abhängigkeit
                raise PdfProblem(
                    "Die PDF ist verschlüsselt und benötigt das Paket 'cryptography' (siehe requirements.txt)."
                ) from exc
            if not ok:
                raise PdfProblem(
                    "Die PDF ist passwortgeschützt und kann ohne Passwort nicht gelesen werden. "
                    "Bitte eine ungeschützte Fassung des Berichts hochladen."
                )
        pages: list[str] = []
        for page in reader.pages:
            try:
                pages.append(page.extract_text() or "")
            except Exception:  # einzelne defekte Seite darf nicht alles blockieren
                pages.append("")
    except PdfProblem:
        raise
    except (FileNotDecryptedError,) as exc:
        raise PdfProblem("Die PDF ist passwortgeschützt und kann nicht gelesen werden.") from exc
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise PdfProblem(f"Die PDF-Datei ist beschädigt oder nicht lesbar ({type(exc).__name__}).") from exc

    if not pages:
        raise PdfProblem("Die PDF-Datei enthält keine Seiten.")

    text_pages = sum(1 for p in pages if len(p.strip()) >= MIN_CHARS_PER_PAGE)
    if text_pages == 0 or text_pages / len(pages) < 0.1:
        raise PdfProblem(
            "In der PDF wurde (fast) kein maschinenlesbarer Text gefunden. Vermutlich handelt es sich um "
            "einen Scan. Diese Version unterstützt nur textbasierte PDFs (keine Texterkennung/OCR)."
        )

    labels, offset = _printed_page_labels(reader, pages)
    return PdfDocument(
        doc_hash=file_hash(data),
        filename=filename,
        pages=pages,
        printed_labels=labels,
        printed_offset=offset,
        text_pages=text_pages,
    )


def _printed_page_labels(reader: PdfReader, pages: list[str]) -> tuple[list[Optional[str]], Optional[int]]:
    """Gedruckte Seitenzahlen ermitteln.

    1. PDF-eigene Seitenbezeichnungen, falls sie von der reinen Nummerierung abweichen.
    2. Sonst Heuristik: Zahl in den ersten/letzten Textzeilen mit einem über viele
       Seiten konstanten Abstand zur PDF-Seitennummer.
    """
    n = len(pages)
    try:
        labels = list(reader.page_labels)
    except Exception:
        labels = []
    if labels and len(labels) == n and any(labels[i] != str(i + 1) for i in range(n)):
        return [str(x) for x in labels], None

    offsets: Counter[int] = Counter()
    candidates: list[set[int]] = []
    for i, text in enumerate(pages):
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        edge = lines[:3] + lines[-3:]
        nums: set[int] = set()
        for ln in edge:
            for m in re.finditer(r"(?<![\d.,])(\d{1,3})(?![\d.,%])", ln):
                nums.add(int(m.group(1)))
        candidates.append(nums)
        for num in nums:
            off = (i + 1) - num
            if -5 <= off <= 15:
                offsets[off] += 1
    if not offsets:
        return [None] * n, None
    best_off, count = offsets.most_common(1)[0]
    if count < max(3, int(0.3 * n)):
        return [None] * n, None
    result: list[Optional[str]] = []
    for i, nums in enumerate(candidates):
        expected = (i + 1) - best_off
        result.append(str(expected) if expected in nums else None)
    return result, best_off
