"""AIS 무결성 분석 대시보드 v2 — 엔트리포인트.

실행: cd dashboard2 && streamlit run app.py   (port 8503 — 기존 dashboard(8502)와 동시 실행 가능)
설계: docs/dashboard2_설계.md
"""
import streamlit as st

st.set_page_config(page_title="AIS 무결성 분석 v2", page_icon="🛰️", layout="wide")

pages = [
    # AIS·ASM 을 한 화면에서 "전체 중 얼마나"로 보는 곳. DB 가 아니라 판정
    # 산출물(output/datagen/*.parquet)을 읽으므로 즉시 뜬다.
    #
    # <b>이 페이지를 기본으로 둔다.</b> 보고주기 분석은 열리자마자 원문 전량을
    # 규칙엔진에 통과시키는데, ais_datagen_s1(1.29M 행)에서는 100% CPU·2.2GB 로
    # 10분 넘게 물린다. Streamlit 은 한 세션에서 스크립트를 하나씩 돌리므로 그동안
    # 다른 페이지도 못 뜬다. 무거운 계산은 사용자가 그 탭을 눌렀을 때만 시작한다.
    st.Page("pages/p5_rulebase.py", title="rulebase 결과", icon="🧭",
            url_path="rulebase", default=True),
    st.Page("pages/p1_reporting.py", title="보고주기 분석", icon="📋",
            url_path="reporting"),
    st.Page("pages/p2_rssi_snr.py", title="RSSI/SNR 분석", icon="📶"),
    st.Page("pages/p3_ml.py", title="ML 분석 결과", icon="🤖"),
    st.Page("pages/p4_summary.py", title="결과 종합", icon="🗂️"),
]
st.navigation(pages).run()
