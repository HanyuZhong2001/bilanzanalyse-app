"""Gestaltung: blaue Seitenleiste, heller Hintergrund, weiße Karten, Statusfarben."""
from __future__ import annotations

from html import escape

import streamlit as st

from ..models import STATUS_COLORS, STATUS_LABELS, AnalysisCase

CSS = """
<style>
:root { --ba-blue:#1f3fbf; --ba-blue-dark:#16308f; --ba-bg:#f4f6fb; --ba-text:#1b2437; --ba-muted:#5b6478; }
.stApp { background: var(--ba-bg); }
section[data-testid="stSidebar"] > div { background: linear-gradient(180deg, var(--ba-blue) 0%, var(--ba-blue-dark) 100%); }
section[data-testid="stSidebar"] * { color: #ffffff; }
section[data-testid="stSidebar"] a[data-testid="stSidebarNavLink"] { border-radius: 10px; }
section[data-testid="stSidebar"] a[aria-current="page"],
section[data-testid="stSidebar"] a[data-testid="stSidebarNavLink"]:hover { background: rgba(255,255,255,0.18); }
/* Karten: Container mit key "card_..." */
div[class*="st-key-card"] { background:#ffffff; border-radius:14px; padding:1.1rem 1.3rem;
  box-shadow: 0 1px 3px rgba(20,40,90,.08), 0 4px 14px rgba(20,40,90,.05); border:1px solid #e3e8f3; }
div[class*="st-key-card"] h3, div[class*="st-key-card"] h4 { color: var(--ba-blue); margin-top:0; }
h1 { color: var(--ba-text); font-weight: 600; }
.ba-brand { font-size:1.55rem; font-weight:700; letter-spacing:.2px; margin:.2rem 0 0 0; }
.ba-sub { font-size:.78rem; opacity:.85; margin-bottom:.6rem; }
.ba-casebox { background: rgba(255,255,255,.12); border:1px solid rgba(255,255,255,.25); border-radius:12px;
  padding:.6rem .8rem; font-size:.8rem; line-height:1.35; margin:.4rem 0 .8rem 0; }
.ba-casebox b { font-weight:600; }
.ba-chip { display:inline-block; padding:.12rem .55rem; border-radius:999px; font-size:.75rem; font-weight:600;
  color:#fff; margin:0 .25rem .25rem 0; white-space:nowrap; }
.ba-tile-label { color: var(--ba-blue); font-weight:600; font-size:1.02rem; }
.ba-tile-value { font-size:1.65rem; font-weight:600; color: var(--ba-text); margin:.1rem 0; }
.ba-tile-sub { color: var(--ba-muted); font-size:.8rem; }
.ba-placeholder { color:#8a94a6; font-style: italic; font-size:.95rem; }
.ba-headline { display:flex; flex-wrap:wrap; gap:1.6rem; font-size:.9rem; color:var(--ba-muted); }
.ba-headline b { color: var(--ba-text); font-size:1rem; }
table.ba-table { width:100%; border-collapse:collapse; font-size:.86rem; }
table.ba-table th { text-align:right; border-bottom:2px solid #2b3550; padding:.35rem .5rem; font-weight:600; }
table.ba-table th:first-child, table.ba-table td:first-child { text-align:left; }
table.ba-table td { text-align:right; padding:.32rem .5rem; border-bottom:1px solid #e6eaf2; font-variant-numeric: tabular-nums; }
table.ba-table tr.ba-sum td { font-weight:600; }
.ba-dot { display:inline-block; width:.55rem; height:.55rem; border-radius:50%; margin-left:.35rem; vertical-align:middle; }
.ba-demobanner { background:#e6f4f5; border:1px solid #0f7c8c; color:#0b5560; border-radius:10px; padding:.5rem .8rem;
  font-weight:600; margin-bottom:.6rem; }
.ba-note { color: var(--ba-muted); font-size:.74rem; font-weight:400; }
table.ba-table tr.ba-rest td { background:#fff4e5; }
table.ba-table tr.ba-korr td:first-child { padding-left:1.1rem; }
table.ba-table tr.ba-hint td { color: var(--ba-muted); font-size:.8rem; }
.ba-scroll, div[data-testid="stVegaLiteChart"] { overflow-x:auto; }
.ba-scroll { container-type:inline-size; }
@container (max-width:360px) {
  table.ba-table th, table.ba-table td { padding:4px 5px; font-size:.78rem; overflow-wrap:anywhere; }
  table.ba-table td:not(:first-child), table.ba-table th:not(:first-child) { white-space:nowrap; }
}
table.ba-table td.ba-nw, .ba-nw { white-space:nowrap; }
/* schmale Fenster: Seitenleiste überdeckt den Inhalt nicht dauerhaft, Inhalt nutzt die volle Breite */
@media (max-width: 900px) {
  .block-container { padding-left: 1rem !important; padding-right: 1rem !important; }
}
.ba-testbanner { background:#fff4e5; border:1px solid #f0b45a; color:#7a4a00; border-radius:10px; padding:.5rem .8rem;
  font-weight:600; margin-bottom:.6rem; }
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def chip(status: str, text: str | None = None) -> str:
    color = STATUS_COLORS.get(status, "#8a94a6")
    return f'<span class="ba-chip" style="background:{color}">{escape(text or STATUS_LABELS.get(status, status))}</span>'


def dot(status: str) -> str:
    return f'<span class="ba-dot" title="{escape(STATUS_LABELS.get(status, status))}" ' \
           f'style="background:{STATUS_COLORS.get(status, "#8a94a6")}"></span>'


def status_legend() -> None:
    st.markdown(" ".join(chip(s) for s in STATUS_LABELS), unsafe_allow_html=True)


def test_banner(case: AnalysisCase | None) -> None:
    if case is not None and case.is_test_data:
        st.markdown('<div class="ba-testbanner">TESTDATENSATZ – simulierte Werte eines fiktiven Unternehmens, '
                    'keine Extraktion aus einem PDF.</div>', unsafe_allow_html=True)


def sidebar_header(case: AnalysisCase | None, steps=None, status=None) -> None:
    with st.sidebar:
        st.markdown('<div class="ba-brand">Bilanzanalyse</div>'
                    '<div class="ba-sub">Analysevorschlag zur fachlichen Prüfung</div>', unsafe_allow_html=True)
        if case is None:
            st.markdown('<div class="ba-casebox">Keine Analyse geladen.<br>Start unter „Geschäftsbericht hochladen“.'
                        '</div>', unsafe_allow_html=True)
            return
        m = case.meta
        progress = ""
        if steps:
            marks = {"erledigt": "✔", "vorläufig": "◐", "offen": "○"}
            progress = "<hr style='margin:.4rem 0;opacity:.3'>" + "<br>".join(
                f'{marks[s.state_text]} {s.number} {escape(s.title)}'
                + (" <span style='opacity:.75'>(vorläufig)</span>" if s.state_text == "vorläufig" else "") for s in steps)
        state = "<br>".join(f"{escape(k)}: <b>{escape(v)}</b>" for k, v, _ in status) if status else \
            f"Status: <b>{escape(case.workflow.status)}</b>"
        st.markdown(
            '<div class="ba-casebox">'
            f'<b>{escape(m["company"].value or "Unternehmen unklar")}</b><br>'
            f'{escape(m["standard"].value or "?")} · {escape(m["statement_type"].value or "?")}<br>'
            f'Geschäftsjahr: <b>{escape(m["fiscal_year"].value or "?")}</b><br>'
            f'Einheit: {escape(case.unit_label())}<br>'
            f'<span style="opacity:.8">{escape("Demofall – hinterlegte Beispieldaten" if case.is_demo else case.filename)}'
            f'</span><hr style="margin:.4rem 0;opacity:.3">{state}{progress}'
            '</div>', unsafe_allow_html=True)
