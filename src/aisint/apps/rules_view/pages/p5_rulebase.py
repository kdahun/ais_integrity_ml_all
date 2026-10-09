"""페이지 ⑤ rulebase 결과 — AIS·ASM 위배 토폴로지.

"전체 중 얼마나"를 한 화면에서 본다. 선박 단위와 메시지 단위를 나눠 보여주는
이유는 둘이 전혀 다른 이야기를 하기 때문이다 — 소수의 배가 대량으로 위반하면
선박 비율은 낮은데 메시지 비율은 높다.

<b>DB 를 쓰지 않는다.</b> run_rules.py · run_asm.py 가 남긴 판정 산출물
(output/datagen/*.parquet)만 읽는다. 규칙 재판정은 이 화면의 일이 아니고,
1.29M 행을 원격 DB 에서 다시 끌어오면 화면이 수 분간 멈춘다.
"""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from aisint.core import config

DATAGEN = config.OUTPUT / "datagen"

# 화면에 쓸 짧은 이름. 코드값 그대로 두면 토폴로지 라벨이 넘친다.
KO = {
    "RI_TOO_FAST": "보고주기 과속", "RI_UNDER_REPORT": "보고주기 미달",
    "RI_INTERVAL_BAD": "보고간격 이상", "TIMEOUT_NOT_DECREMENTED": "타임아웃 미감소",
    "TIMEOUT_REINIT_OUT_OF_RANGE": "타임아웃 재초기화", "SLOT_NUM_MISMATCH": "슬롯번호 불일치",
    "SLOT_NUM_OFFSET_SYNC": "슬롯 동기 오프셋", "SLOT_CHAIN_BAD": "슬롯 체인 이상",
    "CH_NO_ALTERNATION": "채널 미교차", "CH_SINGLE_CHANNEL": "단일 채널",
    "INTRUSION_OFFENSE": "예약 침범",
    "INTRUSION_HABITUAL": "상습 침범", "FATDMA_INTRUSION": "FATDMA 침범",
    "SLOT_UNVERIF_PENDING": "슬롯 미검증",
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
    "SLOT_RESELECT_OUT_OF_SI": "슬롯 재선택 이탈", "SLOT_SYNC_OFFSET_DIST": "동기 오프셋 이상",
    "TIMEOUT_DIST_BAD": "타임아웃 분포 이상",
    "ASM_INCREMENT_BAD": "증분값 위반", "ASM_PREDICT_MISMATCH": "예고 불일치",
    "ASM_CHAIN_OVERSIZE": "체인 과다", "ASM_BUDGET_EXCEEDED": "슬롯예산 초과",
    "ASM_QUIET_TIME_BAD": "침묵시간 위반", "ASM_SLOT_INTRUSION_AIS": "선택규칙 위반",
}
ko = lambda c: KO.get(c, c)

NAVY, BLUE, TEAL, ORANGE, GREY = "#21295C", "#065A82", "#1C7293", "#FF6B35", "#B9C2CE"

st.title("rulebase 결과")
st.caption("규칙엔진이 AIS·ASM 전체에서 무엇을 위배로 판정했는지 — 선박 단위와 "
           "메시지 단위로 나눠 봅니다. run_rules.py · run_asm.py 산출물을 읽습니다.")


# 생성기 결함으로 신뢰할 수 없는 코드. 규칙이 틀린 게 아니라 <b>생성기가 실제
# 예약의 10배를 선언</b>해서 정상 송신이 전부 침범으로 잡힌다(RESULTS §4-1).
# ML 라벨에서도 빼 둔 코드라 기본으로 제외한다 — 그대로 두면 AIS 위배의 85% 를
# 이 하나가 차지해 화면이 통째로 오해를 부른다.
DEFECTIVE = {"FATDMA_INTRUSION": "생성기 Msg 20 이 실제 예약의 10배를 선언 (RESULTS §4-1)"}


# ── 산출물 → 요약 ────────────────────────────────────────────────────
# <b>캐시는 요약만 담는다.</b> DataFrame 을 캐시에 넣으면 st.cache_data 가 적중
# 때마다 사본을 뜨는데, events.parquet 이 100만 행 × 49열이라 위젯을 누를 때마다
# 화면이 몇 초씩 멈춘다. 무거운 것은 함수 안에서 끝내고 작은 dict 만 내보낸다.
@st.cache_data(show_spinner="판정 산출물 읽는 중...")
def summarize(mtimes: tuple, drop_defective: bool):
    """{"AIS": {...}, "ASM": {...}} — 없는 링크는 키가 빠진다."""
    def rd(name):
        p = DATAGEN / name
        return pd.read_parquet(p) if p.exists() else None

    def one(msg, evs):
        """evs 는 (이벤트표, 시각컬럼명) 목록 — 엔진이 여럿이면 합쳐서 센다."""
        if msg is None:
            return None
        parts = []
        for ev, tcol in evs:
            if ev is None or tcol not in ev.columns:
                continue
            v = ev[ev["kind"] == "violation"] if "kind" in ev.columns else ev
            if drop_defective:
                v = v[~v["code"].isin(DEFECTIVE)]
            # 엔진마다 시각 컬럼 이름이 다르다(룰베이스 time / 위협·ASM vsi_time).
            # 공통 이름 _t 로 맞춰야 두 표를 한 축에서 셀 수 있다.
            parts.append(v[["mmsi", "code", tcol]].rename(columns={tcol: "_t"}))
        if not parts:
            return None
        v = pd.concat(parts, ignore_index=True)
        n_msg, n_ves = len(msg), int(msg["mmsi"].nunique())
        # 위배 '메시지' 수는 이벤트 수가 아니다 — 한 메시지에 코드가 여러 개
        # 붙을 수 있어 이벤트를 그대로 세면 메시지 수보다 커진다. 키로 중복 제거.
        bad_msg = len(v.drop_duplicates(subset=["mmsi", "_t"]))
        bad_ves = int(v["mmsi"].nunique())
        # 엔진마다 판정한 범위가 다르면(한쪽이 낡은 산출물이면) 위배가 모수를
        # 넘는다. 조용히 100% 를 넘겨 보여주느니 눈에 띄게 표시한다.
        stale = bad_ves > n_ves or bad_msg > n_msg
        return dict(n_ves=n_ves, bad_ves=min(bad_ves, n_ves),
                    n_msg=n_msg, bad_msg=min(bad_msg, n_msg), stale=stale,
                    by_code=v["code"].value_counts().to_dict())

    out = {}
    # AIS 는 엔진이 둘이다 — 룰베이스(보고주기·슬롯 20종)와 위협 엔진(제어·DOS·
    # 스푸핑 11종). 둘을 합쳐야 "AIS 에서 무엇을 잡았나"가 온전해진다.
    # AIS 메시지 모수는 둘 중 <b>더 많이 판정한 쪽</b>을 쓴다. run_rules 와
    # run_threat 을 서로 다른 DB·시점에 돌리면 범위가 어긋나는데, 작은 쪽을
    # 모수로 삼으면 위배율이 100% 를 넘는다.
    base = max((f for f in (rd("df.parquet"), rd("threat_df.parquet")) if f is not None),
               key=len, default=None)
    ais = one(base,
              [(rd("events.parquet"), "time"),
               (rd("threat_events.parquet"), "vsi_time")])
    if ais:
        out["AIS"] = ais
    asm = one(rd("asm_df.parquet"), [(rd("asm_events.parquet"), "vsi_time")])
    if asm:
        out["ASM"] = asm
    return out


drop = st.checkbox("생성기 결함 코드 제외", value=True,
                   help=" · ".join(f"{ko(c)}: {why}" for c, why in DEFECTIVE.items()))

files = ["df.parquet", "events.parquet", "asm_df.parquet", "asm_events.parquet"]
mt = tuple((DATAGEN / f).stat().st_mtime if (DATAGEN / f).exists() else 0 for f in files)
summary = summarize(mt, drop)

if not summary:
    st.info("판정 산출물이 없습니다. 먼저 아래를 실행하세요.\n\n"
            "```\nAIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_rules.py\n"
            "AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_asm.py\n```")
    st.stop()

A, S = summary.get("AIS"), summary.get("ASM")

if drop:
    st.caption("⚠ " + " / ".join(f"**{ko(c)}** 제외 — {why}" for c, why in DEFECTIVE.items()))

if any(d and d.get("stale") for d in (A, S)):
    st.warning("판정 산출물의 범위가 서로 다릅니다 — 위배가 모수를 넘어 값을 잘랐습니다. "
               "같은 DB 로 `run_rules.py` · `run_threat.py` · `run_asm.py` 를 "
               "모두 다시 돌리면 맞습니다.")

# ── 상단 — 큰 숫자 넷 ────────────────────────────────────────────────
# 백분율을 값으로 올리고 실수는 delta 로 내린다. "63,407 / 535,630 건" 을 값에
# 넣으면 4칸 배치에서 잘린다 — 발표 화면에서 숫자가 잘리면 안 된다.
def cards(link, d):
    c1, c2 = st.columns(2)
    c1.metric(f"{link} · 위배 선박", f"{d['bad_ves']/d['n_ves']*100:.1f}%",
              f"{d['bad_ves']:,} / {d['n_ves']:,} 척", delta_color="off")
    c2.metric(f"{link} · 위배 메시지", f"{d['bad_msg']/d['n_msg']*100:.1f}%",
              f"{d['bad_msg']:,} / {d['n_msg']:,} 건", delta_color="off")


if A: cards("AIS", A)
else: st.info("AIS 판정 산출물 없음")
if S: cards("ASM", S)
else: st.info("ASM 판정 산출물 없음")

st.divider()

# ── 코드별 위배 — 가로 막대 ──────────────────────────────────────────
# Sankey 로도 그려 봤는데 코드가 15종을 넘으면 띠가 실처럼 얇아져 라벨이 서로
# 겹친다. "무엇이 얼마나"는 길이 비교가 제일 빠르다.
st.subheader("코드별 위배 건수")
c1, c2 = st.columns([1, 2])
show = c1.radio("링크", ["둘 다", "AIS", "ASM"], horizontal=True)
top_n = c2.slider("표시 개수", 5, 30, 15, help="건수 상위부터. 나머지는 표에 있습니다.")

rows = []
for d, name in ((A, "AIS"), (S, "ASM")):
    if not d or (show != "둘 다" and show != name):
        continue
    for code, n in d["by_code"].items():
        rows.append({"링크": name, "코드": ko(code), "원본 코드": code, "건수": n})

if not rows:
    st.info("표시할 위배가 없습니다.")
else:
    bars = pd.DataFrame(rows).sort_values("건수", ascending=True).tail(top_n)
    fig = go.Figure()
    for name, color in (("AIS", BLUE), ("ASM", ORANGE)):
        part = bars[bars["링크"] == name]
        if part.empty:
            continue
        fig.add_bar(y=part["코드"], x=part["건수"], name=name, orientation="h",
                    marker_color=color,
                    text=[f"{v:,}" for v in part["건수"]], textposition="outside",
                    hovertemplate="%{y}<br>%{x:,}건<extra></extra>")
    fig.update_layout(
        height=max(320, 26 * len(bars) + 120), barmode="stack",
        margin=dict(l=10, r=60, t=10, b=30),
        xaxis=dict(title="위배 건수", gridcolor="#EEE", zeroline=False),
        yaxis=dict(title=None), font=dict(size=13),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0),
        plot_bgcolor="white",
    )
    st.plotly_chart(fig, width="stretch")

st.caption("한 메시지에 코드가 여러 개 붙을 수 있어, 코드별 건수의 합은 위 '위배 "
           "메시지' 수보다 큽니다 — 위 카드는 중복을 지운 값입니다.")

# ── 전체 목록 ────────────────────────────────────────────────────────
with st.expander("코드 전체 목록"):
    tab = []
    for d, name in ((A, "AIS"), (S, "ASM")):
        if not d:
            continue
        for code, n in sorted(d["by_code"].items(), key=lambda kv: -kv[1]):
            tab.append({"링크": name, "코드": ko(code), "원본 코드": code, "위배 건수": n})
    st.dataframe(pd.DataFrame(tab), width="stretch", hide_index=True)
