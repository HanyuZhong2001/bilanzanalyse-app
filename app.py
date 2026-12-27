"""Einstiegspunkt der Bilanzanalyse-App.

Start lokal:  .venv/bin/python -m streamlit run app.py
Navigation in fünf Schritten nach Abbildung 1 der Konzeption (Daten einlesen, Daten aufbereiten, Kennzahlen
berechnen, ROI-Baum, Prüfung und Freigabe).
"""
import streamlit as st

from bilanzanalyse.state import ensure_initialized, get_case, get_result
from bilanzanalyse.ui.pages import NAV_SECTIONS, build_pages
from bilanzanalyse.ui.style import inject_css, sidebar_header
from bilanzanalyse.workflow import case_status, frame_blockers, step_states, sync_release

st.set_page_config(page_title="Bilanzanalyse", page_icon=":material/analytics:", layout="wide")
inject_css()
ensure_initialized()  # neue Sitzung ohne Analysefall; Demofall nur per Button
pages = build_pages()
case = get_case()
steps = status = None
if case is not None:
    sync_release(case)  # Änderungen an Daten, Rahmen oder Zuordnung heben eine Freigabe auf
    res = get_result(case) if case.values and not frame_blockers(case) else None
    steps = step_states(case, res)
    status = case_status(case, res)
sidebar_header(case, steps, status)
nav = st.navigation({title: [pages[k] for k in keys] for title, keys in NAV_SECTIONS}, position="sidebar")
nav.run()
