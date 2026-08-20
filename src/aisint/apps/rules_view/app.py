"""AIS 무결성 분석 대시보드 v2 — 엔트리포인트.

실행: cd dashboard2 && streamlit run app.py   (port 8503 — 기존 dashboard(8502)와 동시 실행 가능)
설계: docs/dashboard2_설계.md
"""
import streamlit as st

st.set_page_config(page_title="AIS 무결성 분석 v2", page_icon="🛰️", layout="wide")

pages = [
    st.Page("pages/p1_reporting.py", title="보고주기 분석", icon="📋", default=True),
    st.Page("pages/p2_rssi_snr.py", title="RSSI/SNR 분석", icon="📶"),
    st.Page("pages/p3_ml.py", title="ML 분석 결과", icon="🤖"),
    st.Page("pages/p4_summary.py", title="결과 종합", icon="🗂️"),
]
st.navigation(pages).run()
