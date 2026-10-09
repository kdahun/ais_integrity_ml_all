"""페이지 ⑥ ML 분석 결과 — 학습 · 평가 · 실해역 적용 · 미분류 군집.

ML 파이프라인이 남긴 산출물을 <b>전부</b> 한 곳에서 본다. 지금까지 이 결과들은
터미널 출력과 JSON 으로만 존재해서, 돌린 사람 말고는 볼 방법이 없었다.

읽는 것 (전부 output/datagen/)
    ml_report.json      · asm_ml_report.json      학습 — 코드별 F1 · 임계 · 양성 수
    ml_eval.json        · asm_ml_eval.json        평가 — 룰 대비 검출 · ML만 발견
    real_compare.json                             실해역 989,129행 적용
    unknown_clusters.json                         거리 게이트 → DBSCAN 서류철

<b>DB 를 쓰지 않는다.</b> 전부 파일이라 즉시 뜬다.
"""
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from aisint.core import config

D = config.OUTPUT / "datagen"

NAVY, BLUE, TEAL, ORANGE, GREY = "#21295C", "#065A82", "#1C7293", "#FF6B35", "#B9C2CE"

KO = {
    "RI_TOO_FAST": "보고주기 과속", "RI_UNDER_REPORT": "보고주기 미달",
    "RI_INTERVAL_BAD": "보고간격 이상", "SLOT_NUM_MISMATCH": "슬롯번호 불일치",
    "SLOT_NUM_OFFSET_SYNC": "슬롯 동기 오프셋", "SLOT_CHAIN_BAD": "슬롯 체인 이상",
    "CH_NO_ALTERNATION": "채널 미교차", "CH_SINGLE_CHANNEL": "단일 채널",
    "INTRUSION_OFFENSE": "예약 침범", "INTRUSION_HABITUAL": "상습 침범",
    "TIMEOUT_NOT_DECREMENTED": "타임아웃 미감소",
    "TIMEOUT_REINIT_OUT_OF_RANGE": "타임아웃 재초기화",
    "CONTROL_UNAUTHORIZED_MMSI": "비인가 제어", "CONTROL_SPOOF_STATION": "해안국 사칭",
    "GHOST_FLEET": "유령 선단(옛)",
    "SPOOF_POSITION": "위치 위조",
    "SPOOF_STATIC_TX": "정지선박 송신",
    # 2026-10-09 코드 재정의 15코드 (현행 — 위협 엔진 CODES 순서)
    "UNAUTH_CONTROL_MSG": "비인가 제어 메시지", "SPOOF_BASE_STATION": "정식 국 사칭",
    "SLOT_FLOOD": "슬롯 홍수", "INTERROGATION_FLOOD": "질의 홍수",
    "REPORT_RATE_FAST": "보고주기 과속", "REPORT_INTERVAL_OFFGRID": "보고주기 격자 밖", "REPORT_RATE_SLOW": "보고주기 과소",
    "NAV_INPUT_INVALID": "항해 입력 이상", "SPOOF_POSITION_RSSI": "위치 사칭(세기)", "SPOOF_POSITION_JUMP": "위치 점프",
    "SPOOF_STATIC_DATA": "정적정보 사칭", "ON_LAND": "육상 위치", "CH_ALTERNATION_FAIL": "채널 교대 실패",
    "SLOT_MAP_VIOLATION": "슬롯 점유표 위반", "SLOT_TIMEOUT_BAD": "time-out 이상",
    # 2026-09-30 개명·신설 — 옛 29코드 이름은 옛 산출물(ds_011 이전 표·예측) 표시용으로만 남긴다
        "SPOOF_ASM_RSSI": "ASM 사칭(세기)", "SPOOF_CLONE": "복제 송신", "SPOOF_TELEPORT": "순간이동",
    "SPOOF_BASE_STATION:FOREIGN": "관할 밖 기지국",
    "UNAUTH_BASE_STATION": "무허가 기지국", "UNAUTH_ASSIGNMENT": "무허가 할당",
    "UNAUTH_CHANNEL_MGMT": "무허가 채널관리", "UNAUTH_RESERVATION": "무허가 예약",
    "SLOT_RESELECT_OUT_OF_SI": "슬롯 재선택 이탈",
    "SLOT_SYNC_OFFSET_DIST": "동기 오프셋 이상", "TIMEOUT_DIST_BAD": "타임아웃 분포 이상",
    "ASM_INCREMENT_BAD": "증분값 위반", "ASM_PREDICT_MISMATCH": "예고 불일치",
    "ASM_CHAIN_OVERSIZE": "체인 과다", "ASM_BUDGET_EXCEEDED": "슬롯예산 초과",
    "ASM_QUIET_TIME_BAD": "침묵시간 위반", "ASM_SLOT_INTRUSION_AIS": "선택규칙 위반",
}
ko = lambda c: KO.get(c, c)

st.title("ML 분석 결과")
st.caption("코드별 XGBoost 학습 → 생성 데이터 평가 → 실해역 적용 → 미분류 군집화. "
           "train_ml.py · eval_ml.py · apply_real.py · unknown_cluster.py 산출물입니다.")


@st.cache_data(show_spinner="ML 산출물 읽는 중...")
def load(mtimes: tuple):
    def rd(name):
        p = D / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    return {n: rd(n) for n in FILES}


FILES = ["ml_report.json", "ml_eval.json", "asm_ml_report.json", "asm_ml_eval.json",
         "real_compare.json", "unknown_clusters.json",
         "ml_features.json", "asm_ml_features.json"]
mt = tuple((D / f).stat().st_mtime if (D / f).exists() else 0 for f in FILES)
J = load(mt)

if not any(J.values()):
    st.info("ML 산출물이 없습니다. 아래를 먼저 실행하세요.\n\n"
            "```\n./venv/bin/python scripts/datagen/train_ml.py\n"
            "./venv/bin/python scripts/datagen/eval_ml.py\n"
            "./venv/bin/python scripts/datagen/apply_real.py\n"
            "./venv/bin/python scripts/datagen/unknown_cluster.py\n```")
    st.stop()


def hbar(df, xcol, ycol, color, title, xlabel, fmt="{:,.0f}"):
    """가로 막대 한 장. 코드가 20종을 넘어도 길이 비교로 읽힌다."""
    d = df.sort_values(xcol, ascending=True)
    fig = go.Figure(go.Bar(
        y=d[ycol], x=d[xcol], orientation="h", marker_color=color,
        text=[fmt.format(v) for v in d[xcol]], textposition="outside",
        hovertemplate="%{y}<br>%{x}<extra></extra>"))
    fig.update_layout(height=max(300, 26 * len(d) + 110),
                      margin=dict(l=10, r=70, t=30, b=30), title=title,
                      xaxis=dict(title=xlabel, gridcolor="#EEE", zeroline=False),
                      yaxis=dict(title=None), font=dict(size=13),
                      plot_bgcolor="white")
    st.plotly_chart(fig, width="stretch")


t1, t2, t3, t4 = st.tabs(["① 학습", "② 평가 (생성 데이터)", "③ 실해역 적용", "④ 미분류 군집"])

# ══════════════════════════════════════════════════════════════════
# ① 학습
# ══════════════════════════════════════════════════════════════════
with t1:
    st.markdown("#### 코드별 모델 학습 결과")
    st.caption("멀티라벨이라 코드마다 독립 이진 분류기를 둡니다. `valid F1` 은 "
               "**정확도가 아니라 룰 재현도**입니다 — 규칙 라벨로 학습하고 규칙 "
               "라벨로 평가하므로, 규칙의 결정경계를 얼마나 잘 흉내 냈는지를 잽니다.")
    rows = []
    for key, link in (("ml_report.json", "AIS"), ("asm_ml_report.json", "ASM")):
        for r in (J.get(key) or []):
            rows.append({"링크": link, "코드": ko(r["code"]), "원본": r["code"],
                         "학습됨": bool(r.get("trained")),
                         "학습 양성": r.get("train_pos", 0),
                         "valid F1": r.get("valid_f1"),
                         "임계": r.get("threshold")})
    if not rows:
        st.info("학습 보고서가 없습니다.")
    else:
        rep = pd.DataFrame(rows)
        tr = rep[rep["학습됨"]]
        c1, c2, c3 = st.columns(3)
        c1.metric("학습된 코드", f"{len(tr)} / {len(rep)}",
                  "양성 200건 미만은 건너뜀", delta_color="off")
        c2.metric("feature 수 (AIS / ASM)",
                  f"{len(J.get('ml_features.json') or [])} / "
                  f"{len(J.get('asm_ml_features.json') or [])}",
                  "모집단이 달라 표를 나눔", delta_color="off")
        hi = tr[tr["valid F1"] >= 0.7]
        c3.metric("F1 ≥ 0.7 인 코드", f"{len(hi)} / {len(tr)}",
                  "규칙을 잘 재현한 코드", delta_color="off")

        if len(tr):
            hbar(tr.assign(라벨=tr["코드"] + " (" + tr["링크"] + ")"),
                 "valid F1", "라벨", BLUE,
                 "코드별 valid F1 (룰 재현도)", "F1", "{:.3f}")
        with st.expander("전체 표 — 학습 양성 · 임계값 포함"):
            st.dataframe(rep.sort_values(["링크", "valid F1"], ascending=[True, False]),
                         width="stretch", hide_index=True)

# ══════════════════════════════════════════════════════════════════
# ② 평가 — 생성 데이터 (정답지 대비)
# ══════════════════════════════════════════════════════════════════
with t2:
    st.markdown("#### 정답지 대비 검출률 — 규칙 vs ML")
    st.caption("생성 데이터에는 정답이 100% 붙어 있어 여기서만 정량이 나옵니다. "
               "`★ ML만 발견` 은 **규칙이 아무 코드도 못 붙인 자리**에서 ML 이 "
               "집어낸 정답 건수입니다.")
    ev = []
    for key, link in (("ml_eval.json", "AIS"), ("asm_ml_eval.json", "ASM")):
        for r in (J.get(key) or []):
            ev.append({"링크": link, "코드": ko(r["code"]), "원본": r["code"],
                       "룰 검출률": r.get("rule_recall"), "ML 검출률": r.get("ml_recall"),
                       "★ ML만 발견": r.get("ml_only_correct", 0),
                       "오탐": r.get("ml_only_wrong", 0),
                       "정답 수": r.get("truth_pos", 0)})
    if not ev:
        st.info("평가 결과가 없습니다.")
    else:
        E = pd.DataFrame(ev)
        found, wrong = int(E["★ ML만 발견"].sum()), int(E["오탐"].sum())
        c1, c2, c3 = st.columns(3)
        c1.metric("★ 룰이 침묵한 자리에서 ML 이 집은 정답", f"{found:,}건")
        c2.metric("그 자리에서 헛집은 것", f"{wrong:,}건")
        c3.metric("그 구간 정밀도",
                  f"{found/(found+wrong)*100:.1f}%" if found + wrong else "—",
                  "낮습니다 — 최종 판정이 아니라 검토 후보입니다", delta_color="off")

        # 룰 vs ML 나란히. ML 이 룰을 5%p 넘게 앞선 코드만 강조한다.
        pairs = E.dropna(subset=["룰 검출률", "ML 검출률"]).copy()
        if len(pairs):
            pairs["라벨"] = pairs["코드"] + " (" + pairs["링크"] + ")"
            pairs = pairs.sort_values("ML 검출률")
            fig = go.Figure()
            fig.add_bar(y=pairs["라벨"], x=pairs["룰 검출률"] * 100, orientation="h",
                        name="규칙엔진", marker_color=GREY)
            fig.add_bar(y=pairs["라벨"], x=pairs["ML 검출률"] * 100, orientation="h",
                        name="ML", marker_color=[
                            ORANGE if m > r + 0.05 else BLUE
                            for m, r in zip(pairs["ML 검출률"], pairs["룰 검출률"])])
            fig.update_layout(height=max(340, 42 * len(pairs) + 120), barmode="group",
                              margin=dict(l=10, r=40, t=30, b=30),
                              xaxis=dict(title="정답지 대비 검출률 %", gridcolor="#EEE"),
                              yaxis=dict(title=None), font=dict(size=13),
                              legend=dict(orientation="h", y=1.02, x=0),
                              plot_bgcolor="white")
            st.plotly_chart(fig, width="stretch")
            st.caption("주황 = ML 이 규칙을 5%p 넘게 앞선 코드. 규칙이 약한 곳이 "
                       "아니라 **관측 한계에 막힌 곳**입니다.")
        with st.expander("전체 표"):
            st.dataframe(E, width="stretch", hide_index=True)

# ══════════════════════════════════════════════════════════════════
# ③ 실해역 적용
# ══════════════════════════════════════════════════════════════════
with t3:
    rc = J.get("real_compare.json")
    if not rc:
        st.info("실해역 적용 결과가 없습니다 — `apply_real.py` 를 실행하세요.")
    else:
        st.markdown("#### 실해역 데이터에 그대로 적용")
        st.warning("⚠ 실해역에는 **정답이 없습니다.** 아래 숫자로는 발견인지 오탐인지 "
                   "가릴 수 없습니다. 정량 성능은 ②의 생성 데이터에서만 나옵니다. "
                   "발표·보고에 이 한계를 반드시 함께 쓰세요.")
        by = pd.DataFrame(rc["by_code"])
        by["코드"] = by["code"].map(ko)
        c1, c2, c3 = st.columns(3)
        c1.metric("적용한 실해역 행", f"{rc['rows']:,}행", "수신국 4곳", delta_color="off")
        c2.metric("규칙만 잡은 것", f"{int(by['rule_only'].sum()):,}건",
                  "ML 이 놓친 자리", delta_color="off")
        c3.metric("ML만 잡은 것", f"{int(by['ml_only'].sum()):,}건",
                  "규칙이 침묵한 자리 — 대부분 과검출", delta_color="off")

        d = by.sort_values("ml_pos", ascending=True)
        fig = go.Figure()
        fig.add_bar(y=d["코드"], x=d["rule_only"], orientation="h",
                    name="규칙만", marker_color=NAVY)
        fig.add_bar(y=d["코드"], x=d["agree"], orientation="h",
                    name="둘 다 일치", marker_color=TEAL)
        fig.add_bar(y=d["코드"], x=d["ml_only"], orientation="h",
                    name="ML만", marker_color=ORANGE)
        fig.update_layout(height=max(340, 30 * len(d) + 120), barmode="stack",
                          margin=dict(l=10, r=40, t=30, b=30),
                          xaxis=dict(title="행 수", gridcolor="#EEE"),
                          yaxis=dict(title=None), font=dict(size=13),
                          legend=dict(orientation="h", y=1.02, x=0),
                          plot_bgcolor="white")
        st.plotly_chart(fig, width="stretch")
        st.caption("`SLOT_FLOOD` · `GHOST_FLEET` · `SPOOF_POSITION` 처럼 규칙이 0건인 "
                   "코드는 실해역 규칙엔진에 그 코드가 없어서입니다 — ML 이 새로 "
                   "붙인 것이고, 정답이 없어 검증되지 않았습니다.")
        with st.expander("전체 표"):
            st.dataframe(by[["코드", "code", "rule_pos", "ml_pos", "agree",
                             "rule_only", "ml_only"]],
                         width="stretch", hide_index=True)

# ══════════════════════════════════════════════════════════════════
# ④ 미분류 군집
# ══════════════════════════════════════════════════════════════════
with t4:
    uc = J.get("unknown_clusters.json")
    if not uc:
        st.info("군집 결과가 없습니다 — `unknown_cluster.py` 를 실행하세요.")
    else:
        st.markdown("#### 규칙이 아무 코드도 못 붙인 행을 묶는다")
        st.caption("분류기는 규칙 라벨을 배우므로 규칙이 모르는 것은 못 찾습니다. "
                   "거리 게이트는 **라벨을 쓰지 않고** '정상에서 얼마나 먼가'만 보므로 "
                   "이름 없는 이상도 찾아냅니다.")

        # unknown_cluster.py 가 2026-09-07 부터 여러 군집 방식을 한 번에 돌린다.
        # 서류철이 methods[<방식>] 아래로 내려갔다. 예전 평면 구조도 그대로 읽는다.
        methods = uc.get("methods")
        if methods:
            rows = []
            for name, m in methods.items():
                if "error" in m:
                    rows.append({"방식": name, "종류": "—", "군집": None, "잡음%": None,
                                 "순도": None, "ARI": None, "실루엣": None,
                                 "초": None, "비고": m["error"][:40]})
                    continue
                rows.append({
                    "방식": name, "종류": m.get("kind", ""), "군집": m["clusters"],
                    "잡음%": m["noise_pct"], "순도": m.get("purity"),
                    "ARI": m.get("ari"), "실루엣": m.get("silhouette"),
                    "초": m.get("seconds"), "비고": m.get("title", ""),
                })
            cmp_df = pd.DataFrame(rows)
            st.markdown("##### 선형 vs 비선형 — 같은 게이트, 군집 방식만 교체")
            st.caption(
                "DBSCAN 은 밀도 기반이지만 거리를 **원래 feature 축 그대로의 표준화 "
                "유클리드**로 잽니다. 그것을 선형 기준선으로 두고, 공간을 비선형으로 "
                "바꾸거나 비등방 군집을 허용하는 방식들과 견줍니다. 생성 데이터라 "
                "정답지가 있으므로 **순도**(군집 하나가 한 정답으로 얼마나 깨끗한가)와 "
                "**ARI**(군집 나눔 전체가 정답 나눔과 얼마나 같은가)로 줄 세웁니다. "
                "순도는 잘게 쪼갤수록 쉽게 오르니, 방식 비교에는 우연 수준이 0 인 "
                "ARI 가 더 공정합니다.")
            st.dataframe(cmp_df.sort_values("ARI", ascending=False, na_position="last"),
                         width="stretch", hide_index=True)

            usable = [k for k, v in methods.items() if "error" not in v]
            default = max(usable, key=lambda k: methods[k].get("ari") or -1) \
                if usable else None
            pick = st.selectbox("서류철을 볼 방식", usable,
                                index=usable.index(default) if default else 0,
                                key="p6_cluster_method")
            m = methods[pick]
            uc = {**uc, "clusters": m["clusters"], "noise": m["noise"],
                  "dossiers": m.get("dossiers", [])}
        else:
            pick = "dbscan"

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("판정 풀", f"{uc['pool']:,}행", "라벨 없는 비-train", delta_color="off")
        c2.metric("Unknown", f"{uc['unknown']:,}행",
                  f"{uc['unknown']/uc['pool']*100:.2f}% · 문턱 {uc['gate']:.2f}",
                  delta_color="off")
        c3.metric("군집", f"{uc['clusters']}개",
                  f"{pick} · eps {uc['eps']:.2f} · min {uc['min_samples']}",
                  delta_color="off")
        c4.metric("잡음", f"{uc['noise']:,}행", "군집에 안 든 행", delta_color="off")

        st.markdown(f"##### 군집별 서류철 — {pick}")
        st.caption("`정답지 라벨` 은 그 군집에 실제로 무엇이 들어 있었는지입니다 — "
                   "군집화는 이 라벨을 보지 않고 만들어졌습니다.")
        if not uc.get("dossiers"):
            st.info("이 방식은 군집을 만들지 못했습니다.")
            st.stop()
        dos = []
        for d in uc["dossiers"]:
            zs = " · ".join(f"{z['feature']} {z['z']:.1f}" for z in d["z_profile"][:3])
            tl = d.get("truth_labels") or {}
            dos.append({
                "군집": d["cluster"], "행": d["rows"], "선박": d["vessels"],
                "지속일": d.get("days"), "이상도(중앙값)": d.get("gate_score_median"),
                "대표 축 (정상 대비 z)": zs,
                "정답지 라벨": ", ".join(f"{k} {v}" for k, v in tl.items()) or "—",
            })
        DF = pd.DataFrame(dos).sort_values("행", ascending=False)
        st.dataframe(DF, width="stretch", hide_index=True)

        # 규칙이 0건 잡은 코드가 군집에 들어 있으면 그게 이 실험의 성과다.
        rule_zero = {"TIMEOUT_NOT_DECREMENTED", "CH_ALTERNATION_FAIL", "RI_UNDER_REPORT",
                     "TIMEOUT_REINIT_OUT_OF_RANGE", "CH_NO_ALTERNATION",
                     "INTRUSION_OFFENSE"}
        hits = [d for d in uc["dossiers"]
                if set(d.get("truth_labels") or {}) & rule_zero]
        if hits:
            names = ", ".join(
                f"군집 {d['cluster']}({', '.join(set(d['truth_labels']) & rule_zero)})"
                for d in hits)
            st.success(f"★ **규칙엔진이 0건 잡은 위반이 군집으로 회수됐습니다** — {names}. "
                       "분류기가 못 하는 일을 게이트+군집화가 해낸 실증입니다.")
