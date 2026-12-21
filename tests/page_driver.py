"""Hilfsskript für AppTest: rendert die per Session-State gewählte Seite (simuliert Navigation)."""
import streamlit as st

from bilanzanalyse.ui import pages as p
from bilanzanalyse.ui.style import inject_css

inject_css()
p.build_pages()
FUNCS = {"report": p.page_report, "data": p.page_data, "structure": p.page_structure, "split": p.page_split,
         "industry": p.page_industry, "metrics": p.page_metrics, "roi": p.page_roi, "qual": p.page_qual,
         "review": p.page_review, "export": p.page_export}
FUNCS[st.session_state.get("_test_page", "report")]()
