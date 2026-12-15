"""Einstiegspunkt der Bilanzanalyse-App.

Start lokal:  .venv/bin/python -m streamlit run app.py
"""
import streamlit as st

from bilanzanalyse.state import ensure_initialized, get_case
from bilanzanalyse.ui.pages import build_pages
from bilanzanalyse.ui.style import inject_css, sidebar_header

st.set_page_config(page_title="Bilanzanalyse", page_icon=":material/analytics:", layout="wide")
inject_css()
ensure_initialized()  # erste Sitzung: Demofall adidas 2024 (hinterlegte Beispieldaten, kein API-Aufruf)
pages = build_pages()
sidebar_header(get_case())
nav = st.navigation(
    {"Analyseablauf": [pages["report"], pages["data"]],
     "Aufbereitung": [pages["structure"], pages["split"]],
     "Auswertung": [pages["overview"], pages["metrics"], pages["roi"], pages["industry"], pages["qual"],
                    pages["export"]]},
    position="sidebar",
)
nav.run()
