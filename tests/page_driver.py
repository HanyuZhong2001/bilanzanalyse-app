"""Hilfsskript für AppTest: rendert die per Session-State gewählte Seite (simuliert Navigation)."""
import streamlit as st

from bilanzanalyse.ui import pages as p

p.build_pages()
FUNCS = {"report": p.page_report, "data": p.page_data, "prep": p.page_prep,
         "overview": p.page_overview, "metrics": p.page_metrics, "export": p.page_export}
FUNCS[st.session_state.get("_test_page", "report")]()
