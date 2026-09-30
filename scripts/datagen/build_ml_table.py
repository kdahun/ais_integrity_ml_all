#!/usr/bin/env python3
"""ML 학습 테이블 — 생성 데이터의 feature + 라벨 20종 + 분할.

    ./venv/bin/python scripts/datagen/build_ml_table.py

무엇을 만드나
  행 = 메시지 1건. 열 = feature(기존 52개 + 위협용 추가) + 라벨 20개 + split.

라벨은 <b>룰베이스와 threat 엔진의 판정</b>이다. 정답지가 아니다 — 실해역에 옮겼을
때 학습과 운영이 같은 형태여야 하기 때문이다(설계 §0-1 결정 1). 정답지는 채점에만
쓰고 별도 컬럼(`truth_*`)으로 붙여 둔다. 학습에서는 반드시 빼야 한다.

feature 금지 (CLAUDE.md)
  mmsi 자체 · 규칙엔진 판정값(ri_reason·actual_gap·is_violation·chain_kind) ·
  정답지 라벨. 여기서는 `FEATURE_EXCLUDE` 로 걸러 낸다.
"""
from __future__ import annotations

import argparse

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import dbconf  # noqa: E402

_dsn = dbconf.dsn()
os.environ.update(AIS_DB_HOST=_dsn["host"], AIS_DB_PORT=str(_dsn["port"]),
                  AIS_DB_USER=_dsn["user"], AIS_DB_PASSWORD=_dsn["password"],
                  AIS_DB_NAME=_dsn["dbname"])

import psycopg2  # noqa: E402

from aisint.core.enrich import enrich  # noqa: E402
from aisint.core.features import build_features  # noqa: E402
from aisint.core.ingest import SITES_SQL, load_sql  # noqa: E402
from aisint.engines.threat import rules as threat_rules  # noqa: E402

OUT = ROOT / "output" / "datagen"
TRUTH_DIR = OUT / "truth"

# 룰베이스 위반 코드. events.parquet 의 code 값 그대로
RULE_CODES = ["RI_TOO_FAST", "RI_UNDER_REPORT", "RI_INTERVAL_BAD",
              "TIMEOUT_NOT_DECREMENTED", "TIMEOUT_REINIT_OUT_OF_RANGE",
              "SLOT_NUM_MISMATCH", "SLOT_NUM_OFFSET_SYNC", "SLOT_CHAIN_BAD",
              "CH_NO_ALTERNATION", "CH_SINGLE_CHANNEL",
              "INTRUSION_OFFENSE", "INTRUSION_HABITUAL", "FATDMA_INTRUSION"]

# 학습 라벨에서 빼는 코드.
#
# FATDMA_INTRUSION — 생성 데이터에서 45만 건(전체의 86%)이 붙는다. 생성기의 Msg 20 이
# 실제로 예약한 66슬롯 대신 <b>644슬롯</b>을 선언해서다(블록의 increment 가 1·4 라
# 프레임 대부분이 예약으로 펼쳐진다). 선박이 그 자리를 정상적으로 쓰면 룰베이스는
# 규격대로 침범이라고 본다 — 룰이 틀린 게 아니라 <b>생성기가 틀렸다</b>.
# 이 라벨로 학습하면 ML 은 "거의 모든 행이 침범"을 배운다. 생성기를 고칠 때까지 뺀다.
#
# RI_TOO_FAST · SLOT_NUM_OFFSET_SYNC — 동결 룰베이스의 두 코드는 생성 데이터에서
# 라벨 노릇을 못 한다(2026-08-26 진단, RESULTS §13). RI_TOO_FAST 는 §A2-3.3.5.5
# 확인 창 전제가 주입 방식과 어긋나 정답의 2.7% 만 잡고, SLOT_NUM_OFFSET_SYNC 는
# valid/test 에서 사실상 0건이다. 오답지로 공부시키는 셈이라 빼고, 같은 기준은
# threat 쪽 분포 기반 코드(RI_DIST_BAD · SLOT_SYNC_OFFSET_DIST, 정밀 94%·99%)가
# 라벨을 맡는다. 동결본은 고치지 않는다 — TIMEOUT_DIST_BAD 때 정한 정례다.
LABEL_EXCLUDE = {"FATDMA_INTRUSION", "RI_TOO_FAST", "SLOT_NUM_OFFSET_SYNC"}
THREAT_CODES = list(threat_rules.CODES)

KEY_TIME = ["site_id", "mmsi", "vsi_time"]
KEY_FRAME = ["site_id", "mmsi", "frame", "channel", "vsi_slot"]


def parse_sites(spec: str) -> list[int] | None:
    """--site 값을 수신소 id 목록으로. "all" 이면 None(전체)."""
    if spec is None or str(spec).strip().lower() == "all":
        return None
    return [int(x) for x in str(spec).replace(" ", "").split(",") if x]


def filter_sites(df: pd.DataFrame, sites: pd.DataFrame) -> pd.DataFrame:
    """<b>수신소를 하나로 좁힌다.</b> 기본은 site 1(부산역호텔) 뿐이다.

    왜 좁히나 — 수신소마다 전파 환경이 달라 RSSI 가 뜻하는 바가 서로 다르다.
    ds_004 에서 실제로 잰 값(수신 행 기준, log10 거리 대 RSSI 의 상관):

        site 1 부산역호텔  n=2.552  corr −0.744   거리에 따라 세기가 떨어진다
        site 2 한국해양대  n=0.773  corr +0.004   정보 없음 (n<1.5 라 생성기가
                                                  거리 모델을 포기하고 분포에서 뽑는다)
        site 3 여수돌산    n=2.112  corr +0.010   정보 없음 (배의 99.8% 가 60km 밖,
                                                  중앙 63.5km — 물리적으로 못 듣는다)

    ⚠ 여수돌산의 id 가 두 곳에서 다르다 — 생성기 manifest 는 7, DB 의 rx_sites 는 3
    이다(적재기가 다시 매긴다). 여기서 쓰는 것은 <b>DB 쪽 id</b> 다. 부산역호텔만은
    양쪽 다 1 이라 기본값은 헷갈릴 일이 없다.

    site 2·7 을 함께 넣으면 수신 행의 36.9% 가 모델에게 "세기는 위치와 무관하다"고
    가르친다. 사칭 판정이 바로 그 축에 기대므로 치명적이다. 게다가 train_ml 은
    site_id 를 feature 에서 버리므로(DROP_ALWAYS) 모델은 어느 환경의 행인지
    구분할 수단조차 없다.

    site 7 은 애초에 train/valid/test 기여가 0행이라 빼도 잃는 것이 없고,
    site 2 를 빼면 train 이 줄지만 그 행의 RSSI 는 위치와 무상관 잡음이다.
    """
    keep = parse_sites(_WIN.site)
    if keep is None:
        print(f"  수신소 전체 — {sorted(df.site_id.dropna().unique().tolist())}")
        return df
    name = dict(zip(sites.site_id, sites.name)) if "name" in sites.columns else {}
    before = len(df)
    df = df[df.site_id.isin(keep)].copy()
    label = ", ".join(f"{i}({name.get(i, '?')})" for i in keep)
    print(f"  수신소 {label} 만 — {before:,}행 → {len(df):,}행 "
          f"({len(df)/before*100:.1f}%)")
    if df.empty:
        raise SystemExit(f"수신소 {keep} 에 해당하는 행이 없습니다.")
    return df


def load_db() -> tuple[pd.DataFrame, pd.DataFrame]:
    with psycopg2.connect(**_dsn) as conn:
        # load_sql: ais_msg_2 가 있는 DB 에서는 Msg 2(할당 모드)도 함께 읽는다
        df = pd.read_sql(load_sql(conn), conn)
        sites = pd.read_sql(SITES_SQL, conn)
        df = filter_sites(df, sites)
        if _WIN.since:
            df = df[df.vsi_time >= pd.Timestamp(_WIN.since)]
        if _WIN.until:
            df = df[df.vsi_time < pd.Timestamp(_WIN.until)]
        if _WIN.since or _WIN.until:
            print(f"판정 구간 {_WIN.since or '처음'} ~ {_WIN.until or '끝'}  {len(df):,}행")
    df["vsi_time"] = pd.to_datetime(df["vsi_time"])
    return df, sites


def attach_rule_labels(X: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """룰베이스 events → 코드별 0/1. 시각 키와 프레임 키를 나눠 조인한다.

    침범 2코드는 프레임·슬롯이 키다 — 시각으로 조인하면 오라벨이 난다(core/labels.py
    가 같은 이유로 두 계열을 나눈다).
    """
    ev = events.copy()
    ev["time"] = pd.to_datetime(ev["time"])
    frame_codes = ["INTRUSION_OFFENSE", "FATDMA_INTRUSION"]
    time_codes = [c for c in RULE_CODES if c not in frame_codes]

    a = (ev[ev.code.isin(time_codes)].rename(columns={"time": "vsi_time"})
         .assign(v=1).pivot_table(index=KEY_TIME, columns="code", values="v",
                                  aggfunc="max", fill_value=0)
         .reindex(columns=time_codes, fill_value=0).reset_index())
    X = X.merge(a, on=KEY_TIME, how="left")

    b = (ev[ev.code.isin(frame_codes)]
         .rename(columns={"time": "frame", "slot": "vsi_slot"})
         .assign(v=1).pivot_table(index=KEY_FRAME, columns="code", values="v",
                                  aggfunc="max", fill_value=0)
         .reindex(columns=frame_codes, fill_value=0).reset_index())
    X = X.merge(b, on=KEY_FRAME, how="left")

    for c in RULE_CODES:
        if c not in X.columns:
            X[c] = 0
        X[c] = X[c].fillna(0).astype("int8")
    return X


def _norm_key(d: pd.DataFrame) -> pd.DataFrame:
    """조인 키의 dtype 을 맞춘다.

    parquet 에서 온 문자열은 Arrow 백엔드(`ArrowStringArray`)라 numpy object 문자열과
    같은 값이어도 merge 가 어긋난다 — 조용히 일부만 붙어 라벨이 비는 사고가 난다.
    """
    d = d.copy()
    d["vsi_slot"] = d["vsi_slot"].astype("Int64")
    d["channel"] = d["channel"].astype(str)
    d["frame"] = pd.to_datetime(d["frame"])
    return d


def attach_threat_labels(X: pd.DataFrame) -> pd.DataFrame:
    t = pd.read_parquet(OUT / "threat_df.parquet")
    t = t[t.sentence_type == "VDM"]
    key = ["mmsi", "frame", "vsi_slot", "channel"]
    X = _norm_key(X)
    t = _norm_key(t)
    t = t[key + THREAT_CODES].drop_duplicates(subset=key)
    X = X.merge(t, on=key, how="left")
    for c in THREAT_CODES:
        X[c] = X[c].fillna(False).astype("int8")
    return X


def attach_truth(X: pd.DataFrame) -> pd.DataFrame:
    """정답지 — 채점 전용. 학습 feature 에서는 반드시 빼야 한다."""
    files = sorted(TRUTH_DIR.glob("*.parquet"))
    t = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    t = t[t.sentence_type == "VDM"].copy()
    t["frame"] = pd.to_datetime(t["frame"]) + pd.Timedelta(hours=9)   # UTC → KST
    t = _norm_key(t)
    key = ["mmsi", "frame", "vsi_slot", "channel"]
    t = t[key + ["anomaly_types", "vessel_labels", "split", "vessel_profile"]]
    t = t.drop_duplicates(subset=key)
    X = _norm_key(X)
    X = X.merge(t.rename(columns={"anomaly_types": "truth_msg",
                                  "vessel_labels": "truth_vessel"}),
                on=key, how="left")
    X["truth_matched"] = X["truth_msg"].notna()
    X["truth_msg"] = X["truth_msg"].fillna("")
    X["truth_vessel"] = X["truth_vessel"].fillna("")
    # 옛 벌 정답지의 라벨을 새 이름(2026-09-30 §1)으로 — 별칭 표 하나(label_alias.py)
    from label_alias import canon_str
    X["truth_msg"] = X["truth_msg"].map(canon_str)
    X["truth_vessel"] = X["truth_vessel"].map(canon_str)
    return X


def add_threat_features(X: pd.DataFrame, raw: pd.DataFrame) -> pd.DataFrame:
    """룰이 <b>안 보는</b> 축을 넣는다 — 설계 §6-4.

    기존 52개 feature 는 전부 룰베이스가 판정에 쓰는 것과 같은 축이다. 그것만으로
    학습하면 ML 은 룰의 결정경계를 근사할 뿐이고, 룰이 침묵한 자리에서 집을 것이 없다.
    실제로 그렇게 나왔다(첫 학습에서 ML 이 룰을 넘은 코드가 하나도 없었다).

    여기 넣는 것은 규칙이 보지 않거나(신호 세기·항행수역) 규칙이 단일 문턱으로만 보는
    (프레임 점유·time-out 분포) 축이다.
    """
    from aisint.engines.threat.geo import on_land

    d = raw.sort_values(["mmsi", "vsi_time"])
    g = d.groupby("mmsi")

    # ── 신호 세기·잡음비 — 룰베이스는 RSSI 를 판정에 쓰지 않는다
    feat = pd.DataFrame(index=d.index)
    feat["rssi"] = d.vsi_rssi.astype(float)
    feat["snr"] = d.vsi_snr.astype(float)
    for w in (20, 100):
        feat[f"rssi_std_{w}"] = g["vsi_rssi"].transform(
            lambda s, w=w: s.astype(float).rolling(w, min_periods=5).std())
        feat[f"rssi_mean_{w}"] = g["vsi_rssi"].transform(
            lambda s, w=w: s.astype(float).rolling(w, min_periods=5).mean())
    feat["rssi_dev"] = feat["rssi"] - feat["rssi_mean_100"]

    # ── 항행수역 — 좌표가 격자 밖인가
    m = d.lat.notna() & d.lon.notna()
    land = pd.Series(0.0, index=d.index)
    if m.any():
        land.loc[d.index[m]] = on_land(d.loc[m, "lat"].values,
                                       d.loc[m, "lon"].values).astype(float)
    feat["on_land_cell"] = land
    feat["on_land_rate"] = land.groupby(d.mmsi).transform("mean")

    # ── 프레임 점유 — 이 국이 이 프레임에서 몇 슬롯을 쓰나
    feat["slots_in_frame"] = d.groupby(["mmsi", "frame"])["vsi_slot"].transform("size")
    feat["frame_load"] = d.groupby("frame")["vsi_slot"].transform("size")

    # ── time-out 분포 — 규칙과 같은 스트림에서 굴린다
    #
    # 규칙(timeout_dist_bad)은 msg 1 · 홍수 프레임 제외 스트림에서 중심창 40 을
    # 쓴다. feature 가 전체 행에서 굴리면 창 통계가 어긋나 valid 에서 배운 경계가
    # test 선박으로 이전되지 않는다 (v2 재학습에서 실측 — valid F1 0.98 인데
    # test 검출 13.8%).
    flood_row = feat["slots_in_frame"] > 50
    # msg 1·2 — Msg 2(할당 모드)도 같은 SOTDMA comm state 를 싣는다(규칙과 같은 전제)
    to_stream = d.msg_type.isin((1, 2)) & d.slot_timeout.notna() & ~flood_row
    hi = pd.Series(np.where(to_stream, (d.slot_timeout >= 3).astype(float), np.nan),
                   index=d.index)
    feat["timeout_hi_40"] = hi.groupby(d.mmsi).transform(
        lambda s: s.dropna().rolling(40, min_periods=20, center=True).mean()
                   .reindex(s.index))
    feat["timeout_hi_all"] = hi.groupby(d.mmsi).transform("mean")

    # ── 슬롯 오프셋이 37.5 의 배수인가 (시계 오차의 지문)
    #
    # sub_message 가 슬롯 번호인 것은 time-out ∈ {2,4,6} 일 때뿐이다 — 규칙과 같은
    # 전제다. 예전에는 전 행에서 계산해 다른 의미의 sub_message(offset·UTC)가
    # 잡음으로 섞였고, 그래서 이 축이 무정보였다(PR-AUC 0.03 — 발표 ③의 진단).
    valid_sync = d.slot_timeout.isin((2, 4, 6)) & d.sub_message.notna() & d.vsi_slot.notna()
    diff = (d.vsi_slot - d.sub_message) % 2250
    signed = np.where(diff > 1125, diff - 2250, diff)
    k = np.round(signed / 37.5)
    mdev = np.abs(signed - k * 37.5)
    feat["sync_mult_dev"] = np.where(valid_sync, mdev, np.nan)
    feat["sync_mult_k"] = np.where(valid_sync, k, np.nan)
    is_mult = pd.Series(np.where(valid_sync, (mdev <= 4.0) & (k != 0), np.nan),
                        index=d.index, dtype=float)
    feat["sync_mult_rate"] = is_mult.groupby(d.mmsi).transform("mean")

    # ── 보고 간격이 SOG 공칭 주기의 절반 미만인 비율 (보고주기 과속의 지문)
    dt_s = g["vsi_time"].diff().dt.total_seconds()
    sog = d.speed.where(d.speed < 102.0)
    nominal = np.where(sog < 14, 10.0, np.where(sog < 23, 6.0, 2.0))
    fast = ((dt_s > 0) & (dt_s < nominal * 0.5)).astype(float)
    feat["ri_fast_rate_60"] = fast.groupby(d.mmsi).transform(
        lambda s: s.rolling(60, min_periods=30, center=True).mean())

    # ── 재선택 편차의 고편차 비율 (SI 밖 재선택의 지문 — 진동이라 창으로 본다)
    #
    # 규칙(slot_reselect_out_of_si)과 같은 <b>t0 행만의 스트림</b>에서 창을 굴린다.
    # 전체 행 스트림에서 굴리면 창 16 에 t0 행이 두어 개뿐이라 통계가 무너진다
    # (v2 재학습에서 실측 — valid F1 0.29).
    zero = (d.slot_timeout == 0) & d.sub_message.notna() & d.msg_type.isin((1, 2))
    spf = d.groupby(["mmsi", "frame"])["vsi_slot"].transform("nunique") \
        .groupby(d.mmsi).transform("median")
    ni = 2250.0 / spf.clip(lower=1)
    rdev = (d.sub_message - 2250).abs()
    hidev = pd.Series(np.where(zero, (rdev > np.maximum(ni * 0.22, 30)).astype(float),
                               np.nan), index=d.index)
    feat["resel_hidev_rate"] = hidev.groupby(d.mmsi).transform(
        lambda s: s.dropna().rolling(16, min_periods=5, center=True).mean()
                   .reindex(s.index))

    # ── 프레임 단위 RSSI 창 — 행 단위 창은 홍수 연사에서 몇 초로 좁아진다
    fr_first = d.groupby(["mmsi", "frame"])["vsi_rssi"].transform("first").astype(float)
    is_first = ~d.duplicated(subset=["mmsi", "frame"])
    fseq = pd.Series(np.where(is_first, fr_first, np.nan), index=d.index)
    feat["rssi_std_f20"] = fseq.groupby(d.mmsi).transform(
        lambda s: s.dropna().rolling(20, min_periods=10).std().reindex(s.index).ffill())

    # ── 신규 MMSI 출현률 — 가짜 선박 무리
    first = d.groupby("mmsi")["frame"].transform("min")
    is_new = (d.frame == first).astype(float)
    feat["new_mmsi_in_frame"] = is_new.groupby(d.frame).transform("sum")
    span = (d.groupby("mmsi")["frame"].transform("max")
            - d.groupby("mmsi")["frame"].transform("min")).dt.total_seconds() / 60.0
    feat["residency_min"] = span

    # 키 조인으로 붙인다 — 위치(순서) 정합은 금지.
    #
    # build_features 는 (mmsi, site_id, segment_id, 시각) 순으로 정렬하고 여기의
    # raw 는 (site_id, mmsi, 시각) 순이라 <b>행 순서가 다르다</b>. 예전엔 순서가
    # 같다고 믿고 위치로 붙여서, 위협용 feature 전부가 엉뚱한 행에 붙어 있었다
    # (일치율 91% = 희귀 라벨에서 무작위 순열 둘이 우연히 겹치는 수준 — RESULTS
    # §13-5).
    #
    # 키에 슬롯·채널까지 넣는 이유 — (site_id, mmsi, vsi_time) 세 개만으로는 ds_003
    # 에서 동점이 난다. 같은 배가 같은 순간·같은 슬롯에 A·B 양쪽 채널로 송신한 것으로
    # 기록된 행이 5쌍(10행, 0.003%) 있다. 송신기 하나로는 불가능하니 생성기 결함이지만,
    # 여기서는 조인이 one_to_one 을 못 지켜 멈춘다. 슬롯·채널을 더하면 이 표의
    # <b>송신의 물리적 정체</b>가 되어 동점이 0 이 된다(2026-09-07 실측).
    key = ["site_id", "mmsi", "vsi_time", "vsi_slot", "channel"]
    feat[key] = d[key]
    return X.merge(feat, on=key, how="left", validate="one_to_one")


def restratify(X: pd.DataFrame, codes: list[str], seed: int = 42) -> pd.DataFrame:
    """MMSI 단위 층화 재분할 — 생성기 split 을 그대로 쓰면 test 에 양성이 거의 없다.

    생성기는 위반을 배정할 때 split 을 고려하지 않는다. 그 결과 위반 선박이 train·
    valid 로 쏠려 test 선박이 40척, 양성이 코드당 0~4건까지 떨어졌다 — 그 수치로는
    아무것도 못 잰다. (kNN 트랙도 같은 문제를 로드맵 0번으로 잡아 두었다.)

    <b>코드별로 희귀한 순서대로 그 코드의 양성 선박을 3:1:1 로 직접 나눈다.</b>
    예전에는 선박의 라벨 조합 문자열을 층으로 썼는데, 라벨이 정밀해지자 조합이
    거의 선박마다 달라 1척짜리 층이 전부 train 으로 쏠렸다 — SPOOF_POSITION 12척
    중 10척이 train, valid 1척이 되는 식이다(§11-5 와 같은 병). 코드 단위로 나누면
    양성 선박이 몇 척이어도 train→valid→test 순서로 고르게 퍼진다.

    분할이 MMSI 단위인 것은 그대로다 — 같은 배가 train 과 test 에 동시에 있으면
    안 된다 (CLAUDE.md 불변 규칙). 양성이 1척뿐인 코드는 train 에만 남는다(폴백).
    """
    rng = np.random.default_rng(seed)
    per = X.groupby("mmsi")[codes].max()
    # train→valid→test→train→train = 3:1:1. 앞쪽이 먼저 채워지므로 2척이면
    # train·valid, 3척이면 세 split 이 하나씩 갖는다.
    pattern = ["train", "valid", "test", "train", "train"]

    assign: dict = {}
    for c in sorted(codes, key=lambda c: int(per[c].sum())):   # 희귀한 코드부터
        vs = [m for m in per.index[per[c] > 0] if m not in assign]
        vs = list(rng.permutation(np.array(vs)))
        for i, mm in enumerate(vs):
            assign[mm] = pattern[i % len(pattern)]
    rest = np.array([m for m in per.index if m not in assign])
    rng.shuffle(rest)
    for i, mm in enumerate(rest):
        assign[mm] = pattern[i % len(pattern)]

    X["split_gen"] = X["split"]
    X["split"] = X["mmsi"].map(assign).fillna("train")
    for c in codes:
        v = X[X[c] > 0].groupby("split")["mmsi"].nunique()
        if per[c].sum() and (v.get("valid", 0) == 0 or v.get("test", 0) == 0):
            print(f"  ⚠ {c}: 양성 선박 {int(per[c].sum())}척 — "
                  f"valid {v.get('valid', 0)}·test {v.get('test', 0)}척 (폴백)")
    return X


# 판정 구간 — run_threat 과 같은 이유다(RESULTS §12). 이 표는 events·threat_events
# 와 <b>같은 범위</b>여야 한다. 한쪽만 두 벌이면 라벨이 없는 행이 정상으로 섞여
# 학습이 통째로 흔들린다.
def _window(ap):
    ap.add_argument("--since", help="이 시각부터 (예: 2020-02-12)")
    ap.add_argument("--until", help="이 시각까지 (예: 2020-02-14)")
    ap.add_argument("--site", default="1",
                    help="학습에 쓸 수신소 id. 쉼표로 여럿, 'all' 이면 전체 "
                         "(기본 1 = 부산역호텔. 이유는 filter_sites 주석)")
    return ap


def main() -> int:
    print(f"DB {_dsn['dbname']}")
    df, sites = load_db()
    print(f"  조회 {len(df):,}행")

    df = enrich(df, sites)
    X = build_features(df)
    n0 = X.shape[1]
    # build_features 는 정렬 후 index 를 재설정한다. 같은 순서로 맞춰 붙인다.
    raw = df.sort_values(["site_id", "mmsi", "vsi_time"]).reset_index(drop=True)
    X = add_threat_features(X, raw)
    print(f"  feature {n0}열 + 위협용 {X.shape[1]-n0}열")

    ev = pd.read_parquet(OUT / "events.parquet")
    X = attach_rule_labels(X, ev)
    X = attach_threat_labels(X)
    X = attach_truth(X)

    codes = [c for c in RULE_CODES + THREAT_CODES if c not in LABEL_EXCLUDE]
    X = restratify(X, codes)
    print(f"\n  {'라벨':30s} {'양성':>10s}")
    for c in codes:
        print(f"  {c:30s} {int(X[c].sum()):>10,}")
    print(f"\n  split {X['split'].value_counts().to_dict()}")
    print(f"  정답지가 붙은 행   {X.truth_matched.mean()*100:.1f}%  "
          f"(조인 성공률 — 100% 여야 한다)")
    print(f"  그중 이상 라벨 보유 {X.truth_msg.ne('').mean()*100:.1f}%")

    OUT.mkdir(parents=True, exist_ok=True)
    X.to_parquet(OUT / "ml_table.parquet", index=False)
    import json
    (OUT / "ml_codes.json").write_text(json.dumps(
        {"codes": codes, "rule_codes": RULE_CODES, "threat_codes": THREAT_CODES},
        ensure_ascii=False, indent=2))
    print(f"\n저장 {OUT / 'ml_table.parquet'}  {X.shape}")
    return 0


_WIN = _window(argparse.ArgumentParser(description=__doc__.splitlines()[0])).parse_args() \
    if __name__ == "__main__" else argparse.Namespace(since=None, until=None, site="1")

if __name__ == "__main__":
    sys.exit(main())
