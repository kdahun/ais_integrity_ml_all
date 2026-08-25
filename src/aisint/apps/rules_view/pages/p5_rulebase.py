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
    "CH_ALTERNATION_FAIL": "채널 교차 실패", "INTRUSION_OFFENSE": "예약 침범",
    "INTRUSION_HABITUAL": "상습 침범", "FATDMA_INTRUSION": "FATDMA 침범",
    "SLOT_UNVERIF_PENDING": "슬롯 미검증",
    "CONTROL_UNAUTHORIZED_MMSI": "비인가 제어", "CONTROL_SPOOF_STATION": "해안국 사칭",
    "SLOT_FLOOD": "슬롯 점거", "GHOST_FLEET": "유령 선단",
    "INTERROGATION_FLOOD": "인터로게이션 폭주", "SPOOF_POSITION": "위치 위조",
    "SPOOF_STATIC_TX": "정지선박 송신", "ON_LAND": "육상 위치",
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

    def one(msg, ev, ev_keys):
        if msg is None or ev is None:
            return None
        v = ev[ev["kind"] == "violation"] if "kind" in ev.columns else ev
        if drop_defective:
            v = v[~v["code"].isin(DEFECTIVE)]
        n_msg = len(msg)
        # 위배 '메시지' 수는 이벤트 수가 아니다 — 한 메시지에 코드가 여러 개
        # 붙을 수 있어 이벤트를 그대로 세면 메시지 수보다 커진다. 키로 중복 제거.
        bad_msg = len(v.drop_duplicates(subset=[k for k in ev_keys if k in v.columns]))
        return dict(n_ves=int(msg["mmsi"].nunique()), bad_ves=int(v["mmsi"].nunique()),
                    n_msg=n_msg, bad_msg=min(bad_msg, n_msg),
                    by_code=v["code"].value_counts().to_dict())

    out = {}
    if (a := one(rd("df.parquet"), rd("events.parquet"), ["mmsi", "time"])):
        out["AIS"] = a
    if (s := one(rd("asm_df.parquet"), rd("asm_events.parquet"),
                 ["mmsi", "vsi_time", "vsi_slot", "channel"])):
        out["ASM"] = s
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

# ── 토폴로지 (Sankey) ────────────────────────────────────────────────
st.subheader("위배 토폴로지")
unit = st.radio("단위", ["메시지", "선박"], horizontal=True, label_visibility="collapsed",
                help="선박 단위는 '한 번이라도 위배한 배'를 셉니다. 소수의 배가 "
                     "대량 위반하면 두 값이 크게 벌어집니다.")
top_n = st.slider("코드 표시 개수", 3, 12, 6, help="나머지는 '기타'로 묶습니다.")

labels, colors, src, tgt, val = [], [], [], [], []


def node(name, color):
    labels.append(name); colors.append(color)
    return len(labels) - 1


total = sum((d["n_msg"] if unit == "메시지" else d["n_ves"]) for d in (A, S) if d)
n_root = node(f"전체 {total:,}{'건' if unit == '메시지' else '척'}", NAVY)

for d, name, color in ((A, "AIS", BLUE), (S, "ASM", TEAL)):
    if not d:
        continue
    tot = d["n_msg"] if unit == "메시지" else d["n_ves"]
    bad = d["bad_msg"] if unit == "메시지" else d["bad_ves"]
    n_link = node(f"{name}  {tot:,}", color)
    src.append(n_root); tgt.append(n_link); val.append(tot)

    n_ok = node(f"{name} 정상  {tot-bad:,}", GREY)
    src.append(n_link); tgt.append(n_ok); val.append(tot - bad)

    n_bad = node(f"{name} 위배  {bad:,}", ORANGE)
    src.append(n_link); tgt.append(n_bad); val.append(bad)

    # 코드별 — 이벤트 기준이라 합이 위배 메시지 수와 다를 수 있다(다중 라벨).
    # 비율을 맞추려고 위배 총량에 스케일한다.
    cc = sorted(d["by_code"].items(), key=lambda kv: -kv[1])
    head, tail = cc[:top_n], cc[top_n:]
    total_ev = sum(n for _, n in cc)
    scale = bad / total_ev if total_ev else 0
    for code, n in head:
        nid = node(f"{ko(code)}  {n:,}", color)
        src.append(n_bad); tgt.append(nid); val.append(max(n * scale, 0.1))
    if tail:
        rest = sum(n for _, n in tail)
        nid = node(f"기타 {len(tail)}종  {rest:,}", GREY)
        src.append(n_bad); tgt.append(nid); val.append(max(rest * scale, 0.1))

fig = go.Figure(go.Sankey(
    arrangement="snap",
    node=dict(label=labels, color=colors, pad=16, thickness=18,
              line=dict(color="white", width=0.5)),
    link=dict(source=src, target=tgt, value=val, color="rgba(150,160,175,0.28)"),
))
fig.update_layout(height=560, margin=dict(l=10, r=10, t=10, b=10),
                  font=dict(size=13))
st.plotly_chart(fig, width="stretch")

st.caption("코드별 굵기는 이벤트 수를 위배 총량에 맞춰 비례 배분한 것입니다 — "
           "한 메시지에 코드가 여러 개 붙을 수 있어 단순 합이 위배 메시지 수를 넘습니다.")

# ── 코드별 표 ────────────────────────────────────────────────────────
st.subheader("코드별 위배 건수")
rows = []
for d, name in ((A, "AIS"), (S, "ASM")):
    if not d:
        continue
    for code, n in sorted(d["by_code"].items(), key=lambda kv: -kv[1]):
        rows.append({"링크": name, "코드": ko(code), "원본 코드": code, "위배 건수": n})
tbl = pd.DataFrame(rows).sort_values(["링크", "위배 건수"], ascending=[True, False])
st.dataframe(tbl, width="stretch", hide_index=True)
