"""Einstiegspunkt der Bilanzanalyse-App.

Start lokal:  python -m streamlit run app.py
"""
import streamlit as st

from bilanzanalyse.state import get_case
from bilanzanalyse.ui.pages import build_pages
from bilanzanalyse.ui.style import inject_css, sidebar_header

st.set_page_config(page_title="Bilanzanalyse", page_icon=":material/analytics:", layout="wide")
inject_css()
pages = build_pages()
sidebar_header(get_case())
nav = st.navigation(
    {"Analyseablauf": [pages["report"], pages["data"], pages["prep"]],
     "Auswertung": [pages["overview"], pages["metrics"], pages["export"]]},
    position="sidebar",
)
nav.run()
