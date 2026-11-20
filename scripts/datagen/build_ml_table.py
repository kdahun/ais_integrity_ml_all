#!/usr/bin/env python3
"""ML 학습 테이블 — 생성 데이터의 feature + 15코드 라벨(정답·룰) + 속성 열 + 분할 (2026-10-09 코드 재정의).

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
from aisint import dbenv  # noqa: E402


# 판정 구간 — run_threat 과 같은 이유다(RESULTS §12). 이 표는 events·threat_events
# 와 <b>같은 범위</b>여야 한다. 한쪽만 두 벌이면 라벨이 없는 행이 정상으로 섞여
# 학습이 통째로 흔들린다.
def _window(ap):
    ap.add_argument("--since", help="이 시각부터 (예: 2020-02-12)")
    ap.add_argument("--until", help="이 시각까지 (예: 2020-02-14)")
    ap.add_argument("--site", default="1",
                    help="학습에 쓸 수신소 id. 쉼표로 여럿, 'all' 이면 전체 "
                         "(기본 1 = 부산역호텔. 이유는 filter_sites 주석)")
    # 위협 엔진 19코드 표 (2026-10-01). --name 을 주면 이 모드다.
    ap.add_argument("--name", help="19코드 표 이름 → output/datagen/ml_table_<name>.parquet "
                                   "(예: ds007). 안 주면 예전 표(ml_table.parquet)")
    ap.add_argument("--truth", help="정답지 벌 이름 (예: ds_007) — output/datagen/truth/<벌>.parquet")
    ap.add_argument("--role", choices=("train", "eval"), default="train",
                    help="train = MMSI 단위 train/valid 분할 · eval = 전부 평가용")
    ap.add_argument("--group-runs", default="ds_007,ds_008",
                    help="배 무리(A/B/F)를 나눌 때 볼 정답지 벌들 (기본 ds_007,ds_008) — --groups 가 없을 때만")
    # 2026-10-08 A2 — 여러 벌·항적 가족(track_mmsi) 단위 무리. ship_groups.py 산출을 읽는다.
    ap.add_argument("--groups", type=Path,
                    help="ship_groups.py 산출 JSON(항적 가족 단위 A/B/F). 주면 --group-runs 대신 이것으로 무리를 정하고 "
                         "표에 run·ship_family 열을 넣으며 train/valid 분할도 가족 단위로 한다")
    ap.add_argument("--keep-groups",
                    help="표에 남길 무리 (기본: train=A,F,S · eval=B,F,S — S 는 정식 국, 2026-10-28 A4 ②)")
    # 2026-10-28 A4 ③(잠정) — 생성기 TX_WEAK 라벨은 배 속성이라 그 배의 모든 메시지(Msg 5·12·10·6 …)에 붙지만 REPORT_RATE_SLOW 룰·feature 는
    # 위치 보고 행만 본다. 비위치 행은 어떤 판정기도 볼 수 없는 행이라 정답을 위치 보고 행으로 좁힌다(그 행의 SLOW 정답 0·slow_kind 비움).
    ap.add_argument("--slow-pos-only", dest="slow_pos_only", action="store_true", default=True,
                    help="REPORT_RATE_SLOW(TX_WEAK 갈래) 정답을 위치 보고 행(Msg 1/2/3/18/19/27)으로 좁힌다 (기본 켬, 2026-10-28 A4 ③ 잠정)")
    ap.add_argument("--no-slow-pos-only", dest="slow_pos_only", action="store_false", help="위 보정을 끈다(전 회차와 같은 정답)")
    ap.add_argument("--valid-share", type=float, default=0.25,
                    help="train 표에서 valid 로 보낼 MMSI 비율 (기본 0.25)")
    # 2026-10-08 ML 통합 §1 — 동결 룰베이스 EVENT9 를 학습 목표로. run_rules.py --out-dir 산출을 읽는다.
    ap.add_argument("--rules-dir", type=Path,
                    help="동결 룰베이스 산출 폴더(run_rules.py --out-dir …, events.parquet·registry.json). "
                         "기본 output/datagen/rules_<name>. 'none' 이면 룰베이스 열 없이(19코드 표)")
    # 실해역 19코드 표 (2026-10-08 지시서 §1 (a)). 정답지 없음 · DB = AIS_REAL_DB_NAME
    ap.add_argument("--real", action="store_true",
                    help="실해역 DB(AIS_REAL_DB_NAME)로 19코드 표를 만든다 — 정답지 없음, "
                         "화이트리스트는 config/base_station_whitelist_real.csv. "
                         "--since/--until 을 안 주면 DB 전체 구간")
    return ap


_WIN = (_window(argparse.ArgumentParser(description=__doc__.splitlines()[0])).parse_args()
        if __name__ == "__main__" else
        argparse.Namespace(since=None, until=None, site="1", name=None, real=False, slow_pos_only=True))

# 실해역 모드의 화이트리스트 — 룰(detect_all)·feature 가 같은 파일을 보게 환경변수로 준다.
# 이미 창에서 AISINT_BASE_WHITELIST 를 줬으면 그 값이 이긴다(envfile 규칙과 같다).
REAL_WHITELIST = ROOT / "config" / "base_station_whitelist_real.csv"


def _pick_db(real: bool) -> dict:
    """생성 데이터 DB(기본) 또는 실해역 DB(--real). 서로 반대쪽 이름을 거부한다.

    생성 모드: `dbconf.dsn()` 이 실해역 이름(ais_analysis_db)을 거부한다(기존).
    실해역 모드: AIS_REAL_DB_NAME 이 생성 DB 이름(AIS_DB_NAME 값 또는 ais_datagen*)이면 거부 —
    생성 데이터로 "실해역 표"를 만들어 보고서에 들어가는 사고를 막는다.
    """
    if not real:
        return dbconf.dsn()
    p = dbenv.db_params(dbenv.REAL)
    datagen_name = os.environ.get("AIS_DB_NAME", "").strip() or dbenv.DEFAULT_DATAGEN_DB
    if p["dbname"] == datagen_name or p["dbname"].startswith("ais_datagen"):
        raise SystemExit(f"--real 인데 AIS_REAL_DB_NAME 이 생성 데이터 DB({p['dbname']})입니다. "
                         f"실해역 DB 이름(예: {dbenv.REAL_SEA_DB})을 .env.local 의 AIS_REAL_DB_NAME 에 적으세요.")
    os.environ.setdefault("AISINT_BASE_WHITELIST", str(REAL_WHITELIST))
    return p


_dsn = _pick_db(_WIN.real)
# 룰엔진 조회(get_engine → dbenv.CURRENT)가 같은 DB 를 보게 AIS_DB_NAME 을 이 DB 로 맞춘다.
os.environ.update(AIS_DB_HOST=_dsn["host"], AIS_DB_PORT=str(_dsn["port"]),
                  AIS_DB_USER=_dsn["user"], AIS_DB_PASSWORD=_dsn["password"],
                  AIS_DB_NAME=_dsn["dbname"])

import psycopg2  # noqa: E402

from aisint.core.enrich import enrich  # noqa: E402
from aisint.core.features import build_features  # noqa: E402
from aisint.core.ingest import SITES_SQL, load_sql  # noqa: E402
from aisint.engines.threat import rules as threat_rules  # noqa: E402
from ml_features import legacy_threat_frame  # noqa: E402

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
# 위치 보고 메시지(SLOW 정답을 좁힐 때의 "위치 보고 행") — Class A 1/2/3 · Class B 18/19 · 장주기 27
SLOW_POS_MSG = (1, 2, 3, 18, 19, 27)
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
    feat = legacy_threat_frame(raw)
    key = ["site_id", "mmsi", "vsi_time", "vsi_slot", "channel"]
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


# ════════════════════════════════════════════════════════════════════
# 위협 엔진 19코드 표 (2026-10-01 지시서 §2 (b)) — `--name` 을 주면 이쪽이 돈다
#
# 행 = 수신소 1 의 VDM 메시지 1건(메시지 종류 전부). 위의 예전 표(Msg 1·2·3, core
# feature + 룰베이스 라벨)는 `--name` 없이 부르면 예전 그대로 만들어진다.
# ════════════════════════════════════════════════════════════════════
def load_window(since: str, until: str) -> tuple[pd.DataFrame, dict]:
    """threat 엔진 조회를 판정 구간으로 잘라 읽는다 — `run_threat.py --since --until` 과 같은 행.

    run_threat 는 DB 전체(500만 행, 2분)를 읽고 pandas 에서 자른다. 여기서는 같은 SQL 을
    바깥에서 감싸 DB 가 자르게 한다 — 결과 행은 같고 전송만 준다. 엔진 조회 본체
    (`threat/data.py`)는 고치지 않는다.
    """
    from sqlalchemy import text
    from aisint.engines.threat import data
    from aisint.engines.rulebase.db import get_engine
    global _STATUS_SQL, _M20_TIMEOUT_SQL
    _STATUS_SQL = _STATUS_SQL or _status_sql()
    _M20_TIMEOUT_SQL = _M20_TIMEOUT_SQL or _m20_timeout_sql()

    # 구간을 안 주면(실해역 전체) WHERE 없이 — DB 가 가진 행 전부
    if since and until:
        win = "WHERE q.vsi_time >= :s AND q.vsi_time < :u"
        p = {"s": pd.Timestamp(since).to_pydatetime(), "u": pd.Timestamp(until).to_pydatetime()}
    elif since or until:
        raise SystemExit("--since 와 --until 은 둘 다 주거나 둘 다 비워야 한다")
    else:
        win, p = "", {}
    with get_engine().connect() as conn:
        sql = data._build_sql(conn)
        df = pd.read_sql(text(f"SELECT * FROM ({sql}) q {win} ORDER BY q.mmsi, q.vsi_time"),
                         conn, params=p)

        def has(t):
            return conn.execute(text(f"SELECT to_regclass('{t}')")).scalar() is not None
        m5 = (pd.read_sql(text(f"SELECT * FROM ({data._MSG5_SQL}) q {win}"), conn, params=p)
              if has("ais_msg_5") else None)
        m20 = (pd.read_sql(text(f"SELECT * FROM ({data._MSG20_SQL}) q {win}"), conn, params=p)
               if has("ais_msg_20") else None)
    df["vsi_time"] = pd.to_datetime(df["vsi_time"])
    df["frame"] = pd.to_datetime(df["frame"])
    for d in (m5, m20):
        if d is not None:
            d["vsi_time"] = pd.to_datetime(d["vsi_time"])
    if m20 is not None:
        m20["frame"] = pd.to_datetime(m20["frame"])
    ctx = {"sites": data.load_sites(), "msg5": m5, "msg20": m20}
    # 2026-10-09 코드 재정의 — 채널 관리(Msg 22: 단일 채널 지정 면제)·Msg 4 내용·Msg 16 대상. 실해역 DB 엔 16·22 가 없다 → None
    with get_engine().connect() as conn:
        ctx["msg22"] = (pd.read_sql(text(f"SELECT * FROM ({_msg22_sql()}) q {win}"), conn, params=p) if has("ais_msg_22") else None)
        ctx["msg4"] = (pd.read_sql(text(f"SELECT * FROM ({_msg4_sql()}) q {win}"), conn, params=p) if has("ais_msg_4") else None)
        ctx["msg16"] = (pd.read_sql(text(f"SELECT * FROM ({_msg16_sql()}) q {win}"), conn, params=p) if has("ais_msg_16") else None)
    for k_ in ("msg22", "msg4", "msg16"):
        if ctx[k_] is not None:
            ctx[k_]["vsi_time"] = pd.to_datetime(ctx[k_]["vsi_time"])
    # 2026-10-08 ML 통합 — 엔진 조회에 없는 두 가지를 스크립트 쪽 부가 조회로 붙인다(엔진 data.py 무변경).
    #   · 항해 상태(status): Table 1 의 정박·계류 180 s 분기. 위치 보고 행에 (mmsi, msg_type, vsi_time,
    #     vsi_slot, site_id, channel) 키로 붙인다 — 룰 ri_dist_bad 는 이 열이 있을 때만 쓴다.
    #   · Msg 20 의 timeout1~4: FATDMA 예약이 몇 분 유효한지(is_reserved_fatdma feature).
    with get_engine().connect() as conn:
        st = pd.read_sql(text(f"SELECT * FROM ({_STATUS_SQL}) q {win}"), conn, params=p)
        if m20 is not None:
            tmo = pd.read_sql(text(f"SELECT * FROM ({_M20_TIMEOUT_SQL}) q {win}"), conn, params=p)
    st["vsi_time"] = pd.to_datetime(st["vsi_time"])
    key = ["mmsi", "msg_type", "vsi_time", "vsi_slot", "site_id", "channel"]
    # 키 dtype 만 맞춘 사본으로 조인하고 status 만 index 로 되돌린다 — df 의 열 dtype(vsi_slot float·
    # channel object)은 엔진 룰이 그대로 기대하므로 바꾸지 않는다
    a = df[key].copy()
    a["vsi_slot"] = a["vsi_slot"].astype("Int64")
    a["channel"] = a["channel"].astype(str)
    st["vsi_slot"] = st["vsi_slot"].astype("Int64")
    st["channel"] = st["channel"].astype(str)
    st = st.drop_duplicates(subset=key)
    j = a.reset_index().merge(st[key + ["status", "accuracy"]], on=key, how="left").set_index("index")
    df["status"] = j["status"].reindex(df.index).astype(float)
    df["accuracy"] = j["accuracy"].reindex(df.index).astype(float)      # 2026-10-09 — 점프 허용 거리의 ε_pos
    n_pos = int(df.msg_type.isin((1, 2, 3)).sum())
    n_st = int(df.status.notna().sum())
    print(f"  항해 상태 붙임 {n_st:,}/{n_pos:,} 위치 보고 행 ({n_st / max(n_pos, 1) * 100:.1f}%)")
    if m20 is not None and len(tmo):
        tmo["vsi_time"] = pd.to_datetime(tmo["vsi_time"])
        k20 = ["mmsi", "vsi_time", "vsi_slot", "channel"]
        for d_ in (m20, tmo):
            d_["vsi_slot"] = d_["vsi_slot"].astype("Int64")
            d_["channel"] = d_["channel"].astype(str)
        m20 = m20.merge(tmo.drop_duplicates(subset=k20)[k20 + [f"timeout{i}" for i in (1, 2, 3, 4)]],
                        on=k20, how="left")
        ctx["msg20"] = m20
    return df, ctx


# 위치 보고 3종의 항해 상태 — 위협 엔진 조회(`threat/data._build_sql`)와 같은 vsi_time 식·같은 조인
def _status_sql() -> str:
    from aisint.engines.threat import data
    from aisint.engines.rulebase.db import get_engine
    branch = ("SELECT source_id, mmsi, {n} AS msg_type, recv_time, vsi_hour, vsi_minute, vsi_second, "
              "vsi_slot, status, accuracy FROM ais_msg_{n}")
    with get_engine().connect() as conn:          # 실해역 DB 에는 ais_msg_2 가 없다
        have = data._existing(conn, [f"ais_msg_{n}" for n in (1, 2, 3)])
    return f"""
SELECT t.mmsi, t.msg_type, {data._VSI_TIME} AS vsi_time, t.vsi_slot, m.site_id,
       split_part(m.ais_raw, ',', 5) AS channel, t.status, t.accuracy
FROM ({' UNION ALL '.join(branch.format(n=n) for n in (1, 2, 3) if f'ais_msg_{n}' in have)}) t
JOIN ais_messages m ON m.id = t.source_id
"""


def _m20_timeout_sql() -> str:
    from aisint.engines.threat import data
    return f"""
SELECT t.mmsi, {data._VSI_TIME} AS vsi_time, t.vsi_slot, split_part(m.ais_raw, ',', 5) AS channel,
       t.timeout1, t.timeout2, t.timeout3, t.timeout4
FROM (SELECT source_id, mmsi, recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot,
             timeout1, timeout2, timeout3, timeout4 FROM ais_msg_20) t
JOIN ais_messages m ON m.id = t.source_id
"""


def _msg22_sql() -> str:
    from aisint.engines.threat import data
    return f"""
SELECT t.mmsi, {data._VSI_TIME} AS vsi_time, t.vsi_slot, split_part(m.ais_raw, ',', 5) AS channel, m.site_id,
       t.channel_a, t.channel_b, t.txrx, t.power, t.ne_lon, t.ne_lat, t.sw_lon, t.sw_lat, t.dest1, t.dest2, t.addressed
FROM (SELECT source_id, mmsi, recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot, channel_a, channel_b, txrx, power,
             ne_lon, ne_lat, sw_lon, sw_lat, dest1, dest2, addressed FROM ais_msg_22) t
JOIN ais_messages m ON m.id = t.source_id
"""


def _msg4_sql() -> str:
    """Msg 4 내용(UTC 필드·정확도·EPFD·RAIM·통신상태) — VDM·VDO 둘 다(내용 일치 대조)."""
    from aisint.engines.threat import data
    from aisint.engines.rulebase.db import get_engine
    with get_engine().connect() as conn:
        stype = ("m.sentence_type" if data._has_column(conn, "ais_messages", "sentence_type")
                 else "CASE WHEN m.ais_raw LIKE '!AIVDO%' THEN 'VDO' ELSE 'VDM' END")
    return f"""
SELECT t.mmsi, {data._VSI_TIME} AS vsi_time, t.vsi_slot, split_part(m.ais_raw, ',', 5) AS channel, m.site_id,
       {stype} AS sentence_type, m.recv_time,
       t.year, t.month, t.day, t.hour, t.minute, t.second, t.accuracy, t.lon, t.lat, t.epfd, t.raim, t.radio, t.sync_state
FROM (SELECT source_id, mmsi, recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot, year, month, day, hour, minute, second,
             accuracy, lon, lat, epfd, raim, radio, sync_state FROM ais_msg_4) t
JOIN ais_messages m ON m.id = t.source_id
"""


def _msg16_sql() -> str:
    from aisint.engines.threat import data
    from aisint.engines.rulebase.db import get_engine
    with get_engine().connect() as conn:
        stype = ("m.sentence_type" if data._has_column(conn, "ais_messages", "sentence_type")
                 else "CASE WHEN m.ais_raw LIKE '!AIVDO%' THEN 'VDO' ELSE 'VDM' END")
    return f"""
SELECT t.mmsi, {data._VSI_TIME} AS vsi_time, t.vsi_slot, split_part(m.ais_raw, ',', 5) AS channel, m.site_id,
       {stype} AS sentence_type, t.mmsi1, t.offset1, t.increment1, t.mmsi2, t.offset2, t.increment2
FROM (SELECT source_id, mmsi, recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot, mmsi1, offset1, increment1,
             mmsi2, offset2, increment2 FROM ais_msg_16) t
JOIN ais_messages m ON m.id = t.source_id
"""


_STATUS_SQL = None
_M20_TIMEOUT_SQL = None


def rule_frame(flags: pd.DataFrame) -> pd.DataFrame:
    """위협 엔진 판정 → `y_rule__<15코드>`(int8) + `rule_<속성>` + `code_primary` (2026-10-09)."""
    out = pd.DataFrame(index=flags.index)
    for c in THREAT_CODES:
        out[f"y_rule__{c}"] = flags[c].fillna(False).astype(bool).astype("int8")
    for a_ in threat_rules.ATTR_COLS:
        out[f"rule_{a_}"] = flags[a_].astype("string")
    out["code_primary"] = flags["code_primary"].astype("string")
    return out


def env_loss_truth(V: pd.DataFrame, run: str) -> pd.DataFrame:
    """환경성 유실 정답 창 — 생성기 manifest 의 유실 행(received=false & lost_reason=WEAK)으로 (지시서 A1 §1 (a)-2).

    정의: 수신소의 위치 보고 행 r 에 대해, 같은 배(같은 수신소)의 <b>직전 수신 위치 보고</b>와 r 사이에 WEAK 로 유실된 위치 보고가
    1건 이상 있으면 r 의 간격은 유실로 늘어난 것이다. `truth_env_loss_n` = 그 간격에 유실된 위치 보고 수. 호출자는 이 값이 > 0 이고
    다른 slow_kind 라벨이 없는 행의 `truth_slow_kind` 를 ENV_LOSS 로 채운다(y_truth__REPORT_RATE_SLOW 는 0 — 위반 아님).
    manifest 가 없으면(외부 PC) 열만 비운다. manifest 시각은 UTC → KST(+9) 로 맞춘다.
    """
    import gzip
    import json
    from aisint.paths import generator_out
    out = pd.DataFrame(index=V.index)
    out["truth_env_loss_n"] = np.nan
    f = generator_out() / f"{run}.manifest.jsonl.gz"
    if not f.exists():
        print(f"  ⚠ manifest 가 없어 ENV_LOSS 정답 창을 못 만든다: {f}")
        return out
    lost = []
    with gzip.open(f, "rt", encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r.get("received") or r.get("lost_reason") != "WEAK" or r.get("link") != "AIS":
                continue
            if r.get("msg_type") not in (1, 2, 3):
                continue
            lost.append((int(r["mmsi"]), int(r["site_id"]), r["vsi_time"]))
    L = pd.DataFrame(lost, columns=["mmsi", "site_id", "t"])
    if len(L):
        L["t"] = pd.to_datetime(L.t, utc=True).dt.tz_convert(None) + pd.Timedelta(hours=9)
    P = V[V.msg_type.isin((1, 2, 3))]
    site = P.site_id.astype(int) if "site_id" in P.columns else pd.Series(1, index=P.index)
    Ps = P.assign(_site=site.to_numpy()).sort_values(["_site", "mmsi", "vsi_time"], kind="stable")
    prev_t = Ps.groupby(["_site", "mmsi"])["vsi_time"].shift()
    n = np.zeros(len(Ps))
    if len(L):
        L = L.sort_values("t")
        grp = {k: g.t.to_numpy("datetime64[ns]") for k, g in L.groupby(["mmsi", "site_id"])}
        keys = list(zip(Ps.mmsi.astype(int), Ps._site))
        t1 = Ps.vsi_time.to_numpy("datetime64[ns]"); t0 = prev_t.to_numpy("datetime64[ns]")
        for i, k in enumerate(keys):
            arr = grp.get(k)
            if arr is None or np.isnat(t0[i]):
                continue
            n[i] = np.searchsorted(arr, t1[i], side="left") - np.searchsorted(arr, t0[i], side="right")
    out.loc[Ps.index, "truth_env_loss_n"] = n
    print(f"  ENV_LOSS 정답 창: manifest WEAK 유실 위치 보고 {len(L):,}건 → 유실이 낀 간격 {int((n > 0).sum()):,}행")
    return out


def truth_labels(V: pd.DataFrame, run: str) -> pd.DataFrame:
    """생성기 정답 → `y_truth__<15코드>` + `truth_<속성>` + `truth_exclude` (별칭 표 label_alias 한 곳, 2026-10-09).

    정답지 라벨 문자열(anomaly_types)을 키 (mmsi, frame, vsi_slot, channel) 로 붙이고 `label_alias.truth_frame` 으로
    15코드·속성으로 옮긴다. truth_exclude = 옛 벌의 GHOST_FLEET 배 행(학습·채점 제외 집합).
    """
    from label_alias import canon_str, truth_frame

    f = TRUTH_DIR / f"{run}.parquet"
    if not f.exists():
        raise SystemExit(f"정답지가 없다: {f} — to_txt.py {run} 로 만든다")
    t = pd.read_parquet(f)
    t = t[t.sentence_type == "VDM"].copy()
    t["frame"] = pd.to_datetime(t["frame"]) + pd.Timedelta(hours=9)    # UTC → KST
    t = _norm_key(t)
    key = ["mmsi", "frame", "vsi_slot", "channel"]
    t = t[key + ["anomaly_types"]].drop_duplicates(subset=key)
    a = _norm_key(V[key].reset_index())
    m = a.merge(t, on=key, how="left", validate="many_to_one").set_index("index")
    out = pd.DataFrame(index=V.index)
    out["truth_matched"] = m["anomaly_types"].notna()
    lab = m["anomaly_types"].fillna("").map(canon_str)
    out["truth_msg"] = lab
    tf = truth_frame(lab)
    # 제외 집합은 배 단위 — 그 배의 모든 행
    ex_mmsi = set(V.loc[tf.index[tf.truth_exclude], "mmsi"])
    tf["truth_exclude"] = V.mmsi.isin(ex_mmsi).to_numpy()
    _strip_first_not_decremented(V, tf)
    _strip_interrogation_responses(V, tf)
    _add_absent_for_pos_default(V, tf)
    return pd.concat([out, tf], axis=1)


def _add_absent_for_pos_default(V: pd.DataFrame, tf: pd.DataFrame) -> None:
    """정답 보정 3(코디네이터 2026-10-09 저녁): NAV_INPUT_INVALID:POS_DEFAULT 라벨이 공칭 3배(정박 9 분) 넘게 이어진 구간은 사용자 결정
    (결정 문서 §5-2·§5-4 '좌표 기본값 지속 = 위치 미확인 = 스푸핑 확정')대로 정답에도 SPOOF_POSITION_RSSI(pos_kind=ABSENT) 를 함께 단다.
    생성기 정답지는 NAV 만 달아 두었으므로 ml_all 이 더한다(가족이 다른 코드는 공존). 구간·공칭은 룰 interp_positions 와 같은 식 —
    같은 (수신소, 배)에서 POS_DEFAULT 라벨 위치 보고가 이어진 구간의 길이(끝 − 처음) > pos_absent_factor × 공칭(table1_nominal 의 구간 중앙값)."""
    if not threat_rules.THRESHOLDS.get("pos_absent_default_run", True):
        # 2026-11-20 사용자 결정: 좌표 기본값 지속은 위협 5(NAV_INPUT_INVALID)만 — 스푸핑 정답을 더하지 않는다(룰과 같은 스위치)
        print("  정답 보정 없음: pos_absent_default_run=False — POS_DEFAULT 지속 구간에 SPOOF_POSITION_RSSI 정답을 달지 않음 (2026-11-20)")
        return
    m = (tf["truth_nav_input_kind"] == "POS_DEFAULT").fillna(False).to_numpy() & V.msg_type.isin((1, 2, 3)).to_numpy()
    if not m.any():
        return
    thr = threat_rules.THRESHOLDS
    cols = ["mmsi", "msg_type", "vsi_time", "speed", "heading", "course"] + [c for c in ("status", "site_id") if c in V.columns]
    P = V.loc[m, cols].copy()
    site = P.site_id.astype(int) if "site_id" in P.columns else pd.Series(1, index=P.index)
    P = P.assign(_site=site.to_numpy()).sort_values(["_site", "mmsi", "vsi_time"], kind="stable")
    key = P._site.astype(str) + "/" + P.mmsi.astype(str)
    gap = P.groupby(key)["vsi_time"].diff().dt.total_seconds()
    # 구간 = 같은 배에서 POS_DEFAULT 행이 30 분(segment 경계) 안으로 이어진 것
    brk = (key != key.shift()) | gap.isna() | (gap > thr["segment_gap_s"])
    rid = brk.cumsum()
    nom = pd.Series(threat_rules.table1_nominal(P, thr) if "status" in P.columns else 10.0, index=P.index)
    tsec = P.vsi_time.to_numpy("datetime64[ns]").astype("int64") / 1e9
    span = pd.Series(tsec, index=P.index).groupby(rid).transform(lambda x: x.max() - x.min())
    nom_run = nom.groupby(rid).transform("median")
    hit = span > thr["pos_absent_factor"] * nom_run
    idx = P.index[hit.to_numpy()]
    if len(idx):
        tf.loc[idx, "y_truth__SPOOF_POSITION_RSSI"] = 1
        kd = tf.loc[idx, "truth_pos_kind"]
        tf.loc[idx[kd.isna().to_numpy()], "truth_pos_kind"] = "ABSENT"
        n_runs = rid[hit].nunique()
        print(f"  정답 보정: POS_DEFAULT 지속 구간(> 공칭 {thr['pos_absent_factor']:g}배) {len(idx):,}/{int(m.sum()):,}행 · {n_runs}구간 · "
              f"{V.loc[idx, 'mmsi'].nunique()}척 에 SPOOF_POSITION_RSSI(ABSENT) 정답 추가 (코디네이터 2026-10-09 저녁)")
    else:
        print(f"  정답 보정: POS_DEFAULT 라벨 {int(m.sum()):,}행 중 공칭 3배 넘는 지속 구간 없음")


def _strip_first_not_decremented(V: pd.DataFrame, tf: pd.DataFrame) -> None:
    """옛 벌 정답지는 time-out 이 안 줄어든 <b>쌍의 앞 행</b>(참값)도 TIMEOUT_NOT_DECREMENTED 로 라벨한다 — 새 정의(코디네이터
    2026-10-09 ⑨, B 가 ds_012~ 를 그렇게 바꿈)는 틀린 값을 실은 둘째 행부터다. 틀린 값 행 = 같은 (수신소, 배, 채널, 슬롯)의 직전
    관측이 1 프레임 전이고 time-out 이 −1 이 아닌 행. 그 밖의 라벨 행(앞 행·체인 첫 행)의 라벨을 뗀다(제자리)."""
    m = (tf["truth_slot_timeout_kind"] == "NOT_DECREMENTED").fillna(False).to_numpy()
    if not m.any() or "slot_timeout" not in V.columns:
        return
    S = V[V.msg_type.isin((1, 2)) & V.slot_timeout.notna() & V.vsi_slot.notna()]
    site = S.site_id.astype(int) if "site_id" in S.columns else pd.Series(1, index=S.index)
    Ss = S.assign(_site=site.to_numpy(), _slot=S.vsi_slot.astype(int).to_numpy(), _ch=S.channel.astype(str).to_numpy())
    Ss = Ss.sort_values(["_site", "mmsi", "_ch", "_slot", "frame"], kind="stable")
    g = Ss.groupby(["_site", "mmsi", "_ch", "_slot"], sort=False)
    gap = (Ss.frame - g["frame"].shift()).dt.total_seconds() / 60.0
    to_prev = g["slot_timeout"].shift()
    wrong = (gap == 1) & (to_prev >= 1) & (Ss.slot_timeout != to_prev - 1) & (Ss.slot_timeout <= to_prev)
    keep_idx = set(Ss.index[wrong.fillna(False)])
    labeled = tf.index[m]
    drop = [i for i in labeled if i not in keep_idx]
    if drop:
        tf.loc[drop, "y_truth__SLOT_TIMEOUT_BAD"] = 0
        tf.loc[drop, "truth_slot_timeout_kind"] = pd.NA
        print(f"  정답 보정: TIMEOUT_NOT_DECREMENTED 앞 행(참값) 라벨 {len(drop):,}/{len(labeled):,}행 뗌 (새 정의 — 둘째 행부터)")


def _strip_interrogation_responses(V: pd.DataFrame, tf: pd.DataFrame) -> None:
    """옛 벌 정답지는 질의 홍수의 <b>응답 행</b>(피해자 국의 Msg 7/11/13)도 INTERROGATION_FLOOD 로 라벨한다 — 새 정의
    (결정 문서 §2)는 질의 행만. 응답 행의 라벨을 뗀다(제자리). ds_012~ 는 B 가 생성기에서 뺀다."""
    from aisint.engines.threat.rules import RESPONSE_MSG
    m = (tf["y_truth__INTERROGATION_FLOOD"] > 0).to_numpy() & V.msg_type.isin(RESPONSE_MSG).to_numpy()
    if m.any():
        tf.loc[tf.index[m], "y_truth__INTERROGATION_FLOOD"] = 0
        print(f"  정답 보정: INTERROGATION_FLOOD 응답 행 라벨 {int(m.sum()):,}행 뗌 (새 정의 — 질의 행만)")


# ── 동결 룰베이스 판정 열 (2026-10-08 ML 통합 §1-2) ─────────────────────────────────
# run_rules.py --out-dir 산출(events.parquet·registry.json)을 읽어 `y_rule__<EVENT9>` 와 hold_<군> 을 붙인다.
# 조인은 동결 core/labels.attach_labels·attach_hold_flags <b>그대로</b> — 학습 라벨을 만든 코드와 같은 코드라야
# 판정과 라벨이 어긋나지 않는다(engines/rulebase/adapter.py 의 정례). 엔진 본체 수정 0.
RULE_VESSEL_REF = {           # 선박 단위 1행 코드 — 학습 목표가 아니라 참고(대응표 ㄴ·ㄷ)로만 행 전개
    "SLOT_CHAIN_BAD": (1, 2, 3), "INTRUSION_HABITUAL": (1, 2, 3),
    "CH_NO_ALTERNATION": (1, 2, 3), "CH_SINGLE_CHANNEL": (1, 2, 3),
}


def attach_rulebase(T: pd.DataFrame, rules_dir: Path) -> tuple[pd.DataFrame, dict]:
    import json
    import ml_features as MF
    from aisint.core.codes import EVENT9, code_groups
    from aisint.core.labels import attach_hold_flags, attach_labels

    ev_f, reg_f = rules_dir / "events.parquet", rules_dir / "registry.json"
    if not (ev_f.exists() and reg_f.exists()):
        raise SystemExit(f"룰베이스 산출이 없다: {rules_dir} — 먼저\n  run_rules.py --since … --until … --out-dir {rules_dir}")
    ev = pd.read_parquet(ev_f)
    reg = json.loads(reg_f.read_text(encoding="utf-8"))
    groups = code_groups(reg)
    bad = {c: (groups.get(c), MF.HOLD_GROUP.get(c)) for c in EVENT9 if groups.get(c) != MF.HOLD_GROUP.get(c)}
    if bad:
        raise SystemExit(f"규칙군 표가 registry 와 다르다(ml_features.HOLD_GROUP): {bad}")
    ev["time"] = pd.to_datetime(ev["time"])
    X = T[["site_id", "mmsi", "vsi_time", "frame", "channel", "vsi_slot"]].copy()
    X["site_id"] = X.site_id.astype("int64")
    X["mmsi"] = X.mmsi.astype("int64")
    X["vsi_time"] = pd.to_datetime(X.vsi_time)
    X["frame"] = pd.to_datetime(X.frame)
    X["channel"] = X.channel.astype(str)
    ev["mmsi"] = ev.mmsi.astype("int64")
    ev["site_id"] = ev.site_id.astype("int64")
    ev["channel"] = ev.channel.astype(str)
    # 이벤트의 슬롯은 float — 표의 Int64 와 맞춘다
    X["vsi_slot"] = X.vsi_slot.astype("float")
    ev["slot"] = ev.slot.astype("float")
    X = attach_labels(X, ev)
    X = attach_hold_flags(X, ev, reg)
    out = pd.DataFrame(index=T.index)
    for c in EVENT9:
        out[f"y_rule__{c}"] = X[c].to_numpy().astype("int8")
    hold_cols = sorted(c for c in X.columns if c.startswith("hold_"))
    for c in hold_cols:
        out[c] = X[c].to_numpy().astype(bool)
    # 선박 단위 코드 — 그 배의 위치 보고 행 전부(참고 열)
    for c, types in RULE_VESSEL_REF.items():
        bad_m = set(ev.loc[ev.code == c, "mmsi"].astype("int64"))
        out[f"y_rule__{c}"] = (T.mmsi.astype("int64").isin(bad_m) & T.msg_type.isin(types)).to_numpy().astype("int8")
    # 룰이 본 행인가 — 룰베이스 df(Msg 1·2·3, 수신소 전부)에 있는 행만 룰 판정이 "정상"일 수 있다
    df_f = rules_dir / "df.parquet"
    seen_rate = None
    if df_f.exists():
        d = pd.read_parquet(df_f, columns=["site_id", "mmsi", "vsi_time", "channel", "vsi_slot"])
        d["vsi_time"] = pd.to_datetime(d.vsi_time)
        k = pd.MultiIndex.from_arrays([d.site_id.astype("int64"), d.mmsi.astype("int64"), d.vsi_time,
                                       d.channel.astype(str), d.vsi_slot.astype("float")])
        q = pd.MultiIndex.from_arrays([X.site_id, X.mmsi, X.vsi_time, X.channel, X.vsi_slot])
        pos = T.msg_type.isin((1, 2, 3)).to_numpy()
        seen = q.isin(k)
        out["rule_seen"] = seen
        seen_rate = float(seen[pos].mean()) if pos.any() else None
    info = {"rules_dir": str(rules_dir.relative_to(ROOT)) if rules_dir.is_relative_to(ROOT) else str(rules_dir),
            "events": int(len(ev)), "since": reg.get("since"), "until": reg.get("until"),
            "rule_seen_rate_pos": seen_rate,
            "hold_rows": {c: int(out[c].sum()) for c in hold_cols},
            "hold_groups": dict(MF.HOLD_GROUP)}
    return out, info


def mmsi_groups(runs: list[str]) -> dict:
    """두 벌에 <b>함께</b> 나오는 MMSI 를 A·B 두 무리로 나눈다 (코디네이터 규칙, 2026-10-01).

    왜 — ds_007 과 ds_008 은 실제 배 492척이 전부 같다. 생성기가 같은 실해역 항적 파일을
    매번 재생하므로 궤적까지 같다. "ds_007 로 학습 → ds_008 로 평가" 를 그대로 하면 같은
    배·같은 궤적이 train 과 test 에 다 들어간다 — CLAUDE.md "분할은 MMSI 단위" 위반(누수).
    그래서 **학습 = ds_007 의 A 무리 + 한 벌에만 있는 MMSI(F), 평가 = ds_008 의 B 무리 + F.**
    F 는 가짜 MMSI(유령·사칭 송신기 등) — 두 벌 겹침이 0 이라 그대로 쓴다.

    나누기 — 해시(md5) 순서로 결정적이다(시드·실행 순서 무관). 사칭 대상 배(복제·순간이동·
    ASM 사칭의 X 등)가 한쪽에 몰리지 않게 <b>희귀한 라벨부터</b> 그 라벨을 가진 MMSI 를 해시
    순서로 A·B 에 번갈아 준다(restratify 와 같은 방식). 라벨은 두 벌 정답지의 `anomaly_types`
    ∪ `vessel_labels`(피해·당사자 표시 포함 — 사칭 대상 X 를 가르는 층)이다.
    """
    import hashlib
    from label_alias import canon_list

    per: dict[int, set] = {}
    seen: dict[str, set] = {}
    for run in runs:
        f = TRUTH_DIR / f"{run}.parquet"
        if not f.exists():
            raise SystemExit(f"무리 나누기에 정답지가 필요하다: {f} — to_txt.py {run}")
        t = pd.read_parquet(f, columns=["mmsi", "sentence_type", "anomaly_types", "vessel_labels"])
        t = t[t.sentence_type == "VDM"]
        seen[run] = set(int(m) for m in t.mmsi.unique())
        lab = (t.anomaly_types.fillna("") + "|" + t.vessel_labels.fillna(""))
        g = lab.groupby(t.mmsi).agg(lambda s: set(canon_list("|".join(s).split("|"))))
        for m, ls in g.items():
            per.setdefault(int(m), set()).update(ls)
    shared = set.intersection(*seen.values()) if len(seen) > 1 else set()
    h = lambda m: hashlib.md5(str(m).encode()).hexdigest()
    freq: dict[str, int] = {}
    for m in shared:
        for x in per[m]:
            freq[x] = freq.get(x, 0) + 1
    assign: dict[int, str] = {}
    for lab_ in sorted(freq, key=lambda x: (freq[x], x)):          # 희귀한 라벨부터
        cnt = {"A": 0, "B": 0}
        for m in shared:
            if lab_ in per[m] and m in assign:
                cnt[assign[m]] += 1
        for m in sorted((m for m in shared if lab_ in per[m] and m not in assign), key=h):
            g_ = "A" if cnt["A"] <= cnt["B"] else "B"
            assign[m] = g_
            cnt[g_] += 1
    for m in sorted((m for m in shared if m not in assign), key=h):
        assign[m] = "A" if int(h(m), 16) % 2 == 0 else "B"
    out = {"runs": runs, "n_shared": len(shared),
           "n_only": {r: len(seen[r] - shared) for r in seen},
           "groups": {str(m): g for m, g in sorted(assign.items())}}
    out["labels_by_group"] = {
        x: {"A": sum(1 for m in shared if x in per[m] and assign[m] == "A"),
            "B": sum(1 for m in shared if x in per[m] and assign[m] == "B")}
        for x in sorted(freq) if x}
    return out


def split_mmsi(T: pd.DataFrame, label_cols: list[str], valid_share: float = 0.25,
               seed: int = 42, unit: str = "mmsi") -> pd.Series:
    """ds_007 안의 MMSI 단위 train/valid — 조기 종료·문턱 선택용.

    `restratify` 와 같은 방식: 희귀한 라벨부터 그 라벨의 양성 MMSI 를 섞어 train·valid 로
    번갈아 나눈다(앞쪽이 먼저 채워지므로 2척이면 한 척씩). 정답(G)과 룰(R) 두 벌의 라벨을 다
    층으로 쓰므로 두 버전이 <b>같은 분할</b>을 쓴다. 같은 배가 둘에 동시에 들어가지 않는다.
    unit(2026-10-08 A2): 나누는 단위 열 — "mmsi"(기본) 또는 "ship_family"(항적 가족: track_mmsi 가 같은
    원본·합성 배는 같은 쪽).
    """
    rng = np.random.default_rng(seed)
    k = max(2, round(1 / valid_share))
    pattern = ["train", "valid"] + ["train"] * (k - 2)
    per = T.groupby(unit)[label_cols].max()
    assign: dict = {}
    for c in sorted(label_cols, key=lambda c: int(per[c].sum())):
        vs = [m for m in per.index[per[c] > 0] if m not in assign]
        for i, mm in enumerate(rng.permutation(np.array(vs, dtype="int64"))):
            assign[int(mm)] = pattern[i % len(pattern)]
    rest = np.array([m for m in per.index if m not in assign], dtype="int64")
    rng.shuffle(rest)
    for i, mm in enumerate(rest):
        assign[int(mm)] = pattern[i % len(pattern)]
    return T[unit].map(assign)


def main_threat19(a) -> int:
    """`--name` 모드 — 위협 엔진 19코드 표 하나를 만든다."""
    import json
    import ml_features as MF
    from aisint.engines.threat.whitelist import load_whitelist

    if not (a.since and a.until):
        raise SystemExit("--name 모드는 --since 와 --until 이 필요하다 (판정 구간 = 표 구간)")
    site = int(a.site)
    print(f"DB {_dsn['dbname']} · 구간 {a.since} ~ {a.until} · 수신소 {site} · 정답지 {a.truth}")
    df, ctx = load_window(a.since, a.until)
    print(f"  조회 {len(df):,}행 · 수신소별 {df.groupby(['site_id', 'sentence_type']).size().to_dict()}")
    if df.empty:
        raise SystemExit("구간에 행이 없다 — 적재·구간을 확인할 것")

    # 룰 판정 — 같은 구간 전체(전 수신소·VDO 포함)에. run_threat.py 와 같은 입력이다.
    flags = threat_rules.detect_all(df, ctx=dict(ctx))
    F = MF.compute(df, ctx, load_whitelist(), site=site)
    V = df.loc[F.index]
    meta = ["mmsi", "msg_type", "vsi_time", "frame", "vsi_slot", "channel", "site_id"]
    T = pd.concat([V[meta], F], axis=1)
    T = pd.concat([T, rule_frame(flags.loc[F.index]), truth_labels(V, a.truth), env_loss_truth(V, a.truth)], axis=1)
    env = (T["truth_env_loss_n"] > 0) & T["truth_slow_kind"].isna()
    T.loc[env, "truth_slow_kind"] = "ENV_LOSS"
    # 2026-10-28 A4 ③(잠정): TX_WEAK 정답을 위치 보고 행으로 좁힌다 — 비위치 행(Msg 5·12·10·6 …)의 SLOW 정답 0·slow_kind 비움
    n_slow_strip = 0
    if getattr(a, "slow_pos_only", True):
        m_tx = (T["truth_slow_kind"] == "TX_WEAK").fillna(False).to_numpy() & ~T["msg_type"].isin(SLOW_POS_MSG).to_numpy()
        n_slow_strip = int(m_tx.sum())
        if n_slow_strip:
            T.loc[m_tx, "y_truth__REPORT_RATE_SLOW"] = 0
            T.loc[m_tx, "truth_slow_kind"] = pd.NA
            print(f"  정답 보정(--slow-pos-only): TX_WEAK 비위치 행 {n_slow_strip:,}행의 REPORT_RATE_SLOW 정답을 뗌 "
                  f"(메시지 종류 {T.loc[m_tx, 'msg_type'].value_counts().to_dict()} · 배 {T.loc[m_tx, 'mmsi'].nunique()}) — 2026-10-28 A4 ③ 잠정")
    # 2026-10-09: 옛 벌의 GHOST_FLEET 배는 제외 집합(학습·채점에서 그 배 행을 뺀다)
    n_ex = int(T.truth_exclude.sum())
    if n_ex:
        print(f"  제외 집합(GHOST_FLEET 배) {n_ex:,}행 · {T.loc[T.truth_exclude, 'mmsi'].nunique()}척 — 표에서 뺀다")
        T = T[~T.truth_exclude].copy()
    # 동결 룰베이스 EVENT9 — y_rule__·hold_<군> (2026-10-08 ML 통합)
    rules_dir = a.rules_dir if a.rules_dir else OUT / f"rules_{a.name}"
    rule_info = None
    if str(rules_dir).lower() != "none":
        RB, rule_info = attach_rulebase(T, rules_dir)
        T = pd.concat([T, RB], axis=1)
        print(f"  룰베이스 {rule_info['rules_dir']} 이벤트 {rule_info['events']:,} · 룰이 본 위치 보고 행 "
              f"{(rule_info['rule_seen_rate_pos'] or 0) * 100:.2f}% · hold {rule_info['hold_rows']}")
    CODES_ALL = [c for c in MF.CODES if f"y_rule__{c}" in T.columns]

    yt = [f"y_truth__{c}" for c in CODES_ALL]
    yr = [f"y_rule__{c}" for c in CODES_ALL]

    # 배 무리 — 두 벌에 함께 나오는 MMSI 는 A(학습)·B(평가)로, 한 벌에만 있으면 F.
    # 룰 판정은 무리를 나누기 <b>전</b> 전체 행에서 했다(룰은 배 단위 이력을 본다).
    # 2026-10-08 A2: --groups(ship_groups.py, 항적 가족 단위·여러 벌)가 있으면 그것으로. run·ship_family 열을 넣는다.
    T["run"] = a.truth
    if a.groups:
        gdoc = json.loads(a.groups.read_text(encoding="utf-8"))
        if a.truth not in gdoc["train_runs"] + gdoc["eval_runs"]:
            raise SystemExit(f"{a.groups.name} 에 {a.truth} 이 없다 (train {gdoc['train_runs']} · eval {gdoc['eval_runs']})")
        fam_of = {int(k): int(v) for k, v in gdoc["family_of"].get(a.truth, {}).items()}
        T["ship_family"] = T["mmsi"].map(lambda m: fam_of.get(int(m), int(m))).astype("int64")
        unit_col = T["ship_family"] if gdoc["unit"] == "family" else T["mmsi"]
        T["grp"] = unit_col.map(lambda u: gdoc["groups"].get(str(int(u)), "F"))
        grp = {"runs": gdoc["train_runs"] + gdoc["eval_runs"], "n_shared": gdoc["n_units"]["shared"],
               "n_only": {"A(train only)": gdoc["n_units"]["train_only(A)"], "F(eval only)": gdoc["n_units"]["eval_only(F)"]},
               "labels_by_group": gdoc["labels_by_group"], "unit": gdoc["unit"], "eval_share": gdoc["eval_share"],
               "file": a.groups.name}
        role_default = "train" if a.truth in gdoc["train_runs"] else "eval"
        if a.role != role_default:
            print(f"  ⚠ --role {a.role} 인데 {a.groups.name} 에서 {a.truth} 은 {role_default} 벌이다")
    else:
        grp = mmsi_groups(a.group_runs.split(","))
        T["ship_family"] = T["mmsi"].astype("int64")
        T["grp"] = T["mmsi"].map(lambda m: grp["groups"].get(str(int(m)), "F"))
    keep = set(a.keep_groups.split(",")) if a.keep_groups else (
        {"A", "F", "S"} if a.role == "train" else {"B", "F", "S"})
    print(f"\n  배 무리 ({'+'.join(grp['runs'])}, 단위 {grp.get('unit', 'mmsi')}) 공유 {grp['n_shared']} · "
          f"한쪽에만 {grp['n_only']} · 이 표에 남기는 무리 {sorted(keep)}")
    print(f"  {'코드 (정답 양성 행)':28s} {'A':>9s} {'B':>9s} {'F':>9s} {'S':>7s}   (무리 나누기 전 이 구간 전체 · S = 정식 국)")
    by_grp, by_grp_m = {}, {}
    for c in CODES_ALL:
        n = T.groupby("grp")[f"y_truth__{c}"].sum()
        nm = T[T[f"y_truth__{c}"] > 0].groupby("grp")["mmsi"].nunique()
        by_grp[c] = {g_: int(n.get(g_, 0)) for g_ in "ABFS"}
        by_grp_m[c] = {g_: int(nm.get(g_, 0)) for g_ in "ABFS"}
        print(f"  {c:28s} {by_grp[c]['A']:>9,} {by_grp[c]['B']:>9,} {by_grp[c]['F']:>9,} {by_grp[c]['S']:>7,}   "
              f"배 {by_grp_m[c]['A']}/{by_grp_m[c]['B']}/{by_grp_m[c]['F']}/{by_grp_m[c]['S']}")
    T = T[T.grp.isin(keep)].copy()

    if a.role == "train":
        T["split"] = split_mmsi(T, yt + yr, a.valid_share, unit="ship_family")
        assert T.groupby("mmsi")["split"].nunique().max() == 1, \
            "같은 MMSI 가 train·valid 에 동시에 있다"
        assert T.groupby("ship_family")["split"].nunique().max() == 1, \
            "같은 항적 가족이 train·valid 에 동시에 있다"
    else:
        T["split"] = "eval"
    T = T.reset_index(drop=True)

    print(f"\n  키 (mmsi, frame, vsi_slot, channel) · 행 {len(T):,} · feature {F.shape[1]}개")
    print(f"  정답지 조인 {T.truth_matched.mean() * 100:.2f}% (100% 여야 한다)")
    print(f"  분할 {T['split'].value_counts().to_dict()} · "
          f"MMSI {T.groupby('split')['mmsi'].nunique().to_dict()} · "
          f"항적 가족 {T.groupby('split')['ship_family'].nunique().to_dict()}")
    print(f"\n  {'코드':28s} {'정답 양성':>10s} {'룰 양성':>10s} {'정답 MMSI':>9s}  속성(정답 kind 수)")
    for c in CODES_ALL:
        nt, nr = int(T[f"y_truth__{c}"].sum()), int(T[f"y_rule__{c}"].sum())
        nv = T.loc[T[f"y_truth__{c}"] > 0, "mmsi"].nunique()
        kinds = {a_: T[f"truth_{a_}"].value_counts().to_dict() for a_ in threat_rules.ATTR_OF_CODE.get(c, ())}
        print(f"  {c:28s} {nt:>10,} {nr:>10,} {nv:>9,}  {kinds if kinds else ''}")
    print(f"  code_primary 분포(룰): {T.code_primary.value_counts().to_dict()}")

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"ml_table_{a.name}.parquet"
    T.to_parquet(path, index=False)
    cfg = MF.write_config()
    (OUT / f"ml_table_{a.name}.meta.json").write_text(json.dumps({
        "name": a.name, "since": a.since, "until": a.until, "site": site, "truth": a.truth,
        "role": a.role, "rows": len(T), "features": list(F.columns), "codes": CODES_ALL,
        "threat_codes": THREAT_CODES, "rule_codes": [c for c in CODES_ALL if c not in THREAT_CODES],
        "attr_cols": list(threat_rules.ATTR_COLS), "excluded_ghost_rows": n_ex,
        "slow_pos_only": bool(getattr(a, "slow_pos_only", True)), "slow_pos_only_stripped_rows": n_slow_strip,
        "truth_kinds": {c: {a_: {str(k): int(v) for k, v in T[f"truth_{a_}"].value_counts().items()}
                            for a_ in threat_rules.ATTR_OF_CODE.get(c, ())} for c in CODES_ALL},
        "rule_kinds": {c: {a_: {str(k): int(v) for k, v in T[f"rule_{a_}"].value_counts().items()}
                           for a_ in threat_rules.ATTR_OF_CODE.get(c, ())} for c in CODES_ALL},
        "rulebase": rule_info,
        "positives_truth": {c: int(T[f"y_truth__{c}"].sum()) for c in CODES_ALL},
        "positives_rule": {c: int(T[f"y_rule__{c}"].sum()) for c in CODES_ALL},
        "positives_truth_mmsi": {c: int(T.loc[T[f"y_truth__{c}"] > 0, "mmsi"].nunique()) for c in CODES_ALL},
        "truth_join_rate": float(T.truth_matched.mean()),
        "groups_kept": sorted(keep), "group_runs": grp["runs"], "n_shared_mmsi": grp["n_shared"],
        "group_unit": grp.get("unit", "mmsi"), "group_eval_share": grp.get("eval_share"), "groups_file": grp.get("file"),
        "positives_truth_by_group_before_filter": by_grp,
        "positives_truth_mmsi_by_group_before_filter": by_grp_m,
        "shared_labels_by_group": grp["labels_by_group"],
        "ships": {"mmsi": int(T.mmsi.nunique()), "ship_family": int(T.ship_family.nunique()),
                  "by_split": {k: int(v) for k, v in T.groupby("split")["mmsi"].nunique().items()}},
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장 {path}  {T.shape} · feature 설정 {cfg}")
    return 0


# ════════════════════════════════════════════════════════════════════
# 실해역 19코드 표 (2026-10-08 지시서 §1 (a)) — `--real --name real`
#
# 생성 데이터 표(main_threat19)와 <b>같은 행 정의·같은 feature 36개·같은 룰 판정</b>이되
#   · 정답지가 없다 — `y_truth__*` 열을 만들지 않는다. truth_matched=False, truth_msg="".
#   · 배 무리(A/B/F)·분할이 없다 — grp·split 은 전부 "real".
#   · 구간을 안 주면 DB 전체(min~max recv_time). 룰 판정은 구간 전체(전 수신소·전 메시지),
#     feature 행은 수신소 `--site`(기본 1) 의 VDM 만 — 생성 데이터 표와 같은 규칙.
#   · 화이트리스트는 실측 국 목록(config/base_station_whitelist_real.csv, `_pick_db`).
#   · feature 설정 파일(ml_features_percode.json)은 <b>덮어쓰지 않는다</b> — 기존 models_G/R 이
#     그 파일로 학습됐다. 코드 정의(ml_features.config())와 다르면 멈추고 알린다.
# ════════════════════════════════════════════════════════════════════
def _db_span(conn) -> tuple[pd.Timestamp, pd.Timestamp]:
    """DB 전체 구간 — recv_time 의 최소·최대."""
    from sqlalchemy import text
    lo, hi = conn.execute(text("SELECT min(recv_time), max(recv_time) FROM ais_messages")).one()
    if lo is None:
        raise SystemExit("ais_messages 가 비어 있다")
    return pd.Timestamp(lo), pd.Timestamp(hi)


def _db_site_counts(conn, site: int) -> dict:
    """표 행 수와 견주기 위한 DB 쪽 행 수 — 수신소별 전체, 그 수신소의 메시지 종류별."""
    from sqlalchemy import text
    by_site = {int(s): int(n) for s, n in
               conn.execute(text("SELECT site_id, count(*) FROM ais_messages GROUP BY 1 ORDER BY 1"))}
    by_type = {int(t): int(n) for t, n in
               conn.execute(text("SELECT msg_type, count(*) FROM ais_messages WHERE site_id = :s "
                                 "GROUP BY 1 ORDER BY 1"), {"s": site})}
    return {"rows_by_site": by_site, "site_rows_by_msg_type": by_type}


def main_real19(a) -> int:
    """`--real --name <x>` — 실해역 DB 로 19코드 표(정답지 없음)."""
    import datetime
    import json
    import time
    import ml_features as MF
    from aisint.engines.threat import data as threat_data
    from aisint.engines.threat.whitelist import load_whitelist
    from aisint.engines.rulebase.db import get_engine

    t0 = time.time()
    site = int(a.site)
    wl_path = os.environ.get("AISINT_BASE_WHITELIST", "")
    with get_engine().connect() as conn:
        lo, hi = _db_span(conn)
        db_counts = _db_site_counts(conn, site)
        tables = sorted(threat_data._existing(conn, [f"ais_msg_{n}" for n, _ in threat_data._TABLES]))
    since, until = a.since, a.until
    whole = not (since and until)
    if whole:
        # 구간 없이 전부 읽는다. meta 에는 DB 가 가진 실제 범위를 적는다.
        since_s, until_s = str(lo), str(hi)
    else:
        since_s, until_s = since, until
    print(f"DB {_dsn['dbname']} (실해역) · 구간 {since_s} ~ {until_s}{' (DB 전체)' if whole else ''} · "
          f"수신소 {site} · 정답지 없음 · 화이트리스트 {Path(wl_path).name or '(기본)'}")
    print(f"  엔진이 읽는 메시지 표 {tables}")
    df, ctx = load_window(since, until)
    print(f"  조회 {len(df):,}행 · 수신소별 {df.groupby(['site_id', 'sentence_type']).size().to_dict()}")
    if df.empty:
        raise SystemExit("구간에 행이 없다 — 적재·구간을 확인할 것")
    t_load = time.time() - t0

    # 룰 판정 — 구간 전체(전 수신소)에. feature 는 수신소 site 의 VDM 행에만.
    # 실해역은 SPOOF_POSITION_RSSI 의 (A) 절대 잔차 경로를 끈다(B 국소 경로만) — 배별 세기 편차가 A 를 집는다 (A2 (d-2) 12-1, 잠정)
    thr_real = {"pos_rssi_abs_path": False}
    flags = threat_rules.detect_all(df, thr=thr_real, ctx=dict(ctx))
    t_rules = time.time() - t0 - t_load
    F = MF.compute(df, ctx, load_whitelist(), site=site)
    V = df.loc[F.index]
    meta = ["mmsi", "msg_type", "vsi_time", "frame", "vsi_slot", "channel", "site_id"]
    T = pd.concat([V[meta], F], axis=1)
    T = pd.concat([T, rule_frame(flags.loc[F.index])], axis=1)
    if a.rules_dir and str(a.rules_dir).lower() != "none":
        RB, rule_info = attach_rulebase(T, a.rules_dir)
        T = pd.concat([T, RB], axis=1)
        print(f"  룰베이스 {rule_info['rules_dir']} 이벤트 {rule_info['events']:,} · hold {rule_info['hold_rows']}")
    T["truth_matched"] = False          # 정답지 없음 — 하류가 같은 열 이름을 기대한다
    T["truth_msg"] = ""
    T["grp"] = "real"
    T["split"] = "real"
    T = T.reset_index(drop=True)
    t_feat = time.time() - t0 - t_load - t_rules

    # feature 설정 — 기존 파일과 코드 정의가 같아야 한다(models_G/R 과 어긋나면 안 된다)
    cfg_now = json.dumps(MF.config(), ensure_ascii=False, indent=2, sort_keys=True)
    cfg_file = MF.CONFIG_JSON
    if cfg_file.exists():
        have = json.loads(cfg_file.read_text(encoding="utf-8"))
        have = {k: v for k, v in have.items() if k in MF.config()}       # selection 블록은 비교 밖
        same = json.dumps(have, ensure_ascii=False, indent=2, sort_keys=True) == cfg_now
        if not same:
            raise SystemExit(f"feature 설정이 코드 정의와 다르다: {cfg_file} — 덮어쓰지 않고 멈춘다. "
                             f"(기존 models_G/R 과 어긋날 수 있다. 먼저 어느 쪽이 맞는지 확인할 것)")
        cfg_note = "기존 파일과 코드 정의 동일 — 덮어쓰지 않음"
    else:
        MF.write_config()
        cfg_note = "파일이 없어 새로 씀"

    # DB 행 수 ↔ 표 행 수 설명 — 수신소 site 의 DB 행 중 엔진이 읽는 메시지 종류만 표에 온다
    engine_types = sorted(n for n, _ in threat_data._TABLES)
    site_types = db_counts["site_rows_by_msg_type"]
    n_site_db = sum(site_types.values())
    n_site_engine = sum(n for t, n in site_types.items() if t in engine_types)
    n_site_other = {str(t): n for t, n in site_types.items() if t not in engine_types}
    pos_mask = T.msg_type.isin((1, 2, 3, 4, 11))

    n_mmsi = int(T.mmsi.nunique())
    print(f"\n  키 (mmsi, frame, vsi_slot, channel) · 행 {len(T):,} · 선박 {n_mmsi:,}척 · feature {F.shape[1]}개")
    print(f"  DB 수신소 {site} 행 {n_site_db:,} = 엔진이 읽는 종류 {n_site_engine:,} + 안 읽는 종류 "
          f"{sum(n_site_other.values()):,} {n_site_other}")
    print(f"  표 행 {len(T):,} ↔ 엔진 종류 행 {n_site_engine:,} (차이 {n_site_engine - len(T):,} — "
          f"VDO·vsi_time 재조립 실패·구간 밖)")
    print(f"  위치 보고(Msg 1·2·3·4·11) 행 {int(pos_mask.sum()):,} ({pos_mask.mean() * 100:.1f}%)")
    print(f"\n  {'코드':28s} {'룰 양성':>10s} {'룰 MMSI':>9s}  kind")
    pos_rule, mmsi_rule, rule_kinds = {}, {}, {}
    for c in THREAT_CODES:
        pos_rule[c] = int(T[f"y_rule__{c}"].sum())
        mmsi_rule[c] = int(T.loc[T[f"y_rule__{c}"] > 0, "mmsi"].nunique())
        rule_kinds[c] = {a_: {str(k): int(v) for k, v in T.loc[T[f"y_rule__{c}"] > 0, f"rule_{a_}"].value_counts().items()}
                         for a_ in threat_rules.ATTR_OF_CODE.get(c, ())}
        print(f"  {c:28s} {pos_rule[c]:>10,} {mmsi_rule[c]:>9,}  {rule_kinds[c] if rule_kinds[c] else ''}")
    n_vdo_na = int((T.rule_sbs_basis == "VDO_NA").sum())
    print(f"  SPOOF_BASE_STATION 대조 불가(VDO 없음) 행 {n_vdo_na:,} · 정식 국 {T.loc[T.rule_sbs_basis == 'VDO_NA', 'mmsi'].nunique()}")
    print(f"  code_primary 분포: {T.code_primary.value_counts().to_dict()}")

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"ml_table_{a.name}.parquet"
    T.to_parquet(path, index=False)
    (OUT / f"ml_table_{a.name}.meta.json").write_text(json.dumps({
        "name": a.name, "real": True, "db": _dsn["dbname"],
        "since": since_s, "until": until_s, "window": "db_all" if whole else "args",
        "site": site, "truth": None, "role": "real", "rows": len(T), "n_mmsi": n_mmsi,
        "features": list(F.columns), "codes": THREAT_CODES,
        "positives_rule": pos_rule, "mmsi_rule": mmsi_rule, "rule_kinds": rule_kinds,
        "sbs_vdo_na_rows": n_vdo_na, "attr_cols": list(threat_rules.ATTR_COLS),
        "threshold_overrides": thr_real, "pos_rssi_abs_path": False,
        "pos_rssi_note": "실해역은 SPOOF_POSITION_RSSI (A) 24 h 절대 잔차 경로 미적용 — B(자기 중앙값 뺀 1 h 국소)만. 잠정(코디네이터 2026-10-09)",
        "truth_join_rate": 0.0, "truth_note": "실해역 — 정답지 없음. y_truth__* 열 없음",
        "whitelist": str(Path(wl_path).relative_to(ROOT)) if wl_path and Path(wl_path).is_relative_to(ROOT) else wl_path,
        "engine_msg_types": engine_types, "engine_tables_present": tables,
        "db_rows_by_site": db_counts["rows_by_site"],
        "db_site_rows_by_msg_type": {str(k): v for k, v in site_types.items()},
        "db_site_rows": n_site_db, "db_site_rows_engine_types": n_site_engine,
        "db_site_rows_other_types": n_site_other,
        "rows_position_msgs": int(pos_mask.sum()),
        "loaded_rows_by_site_type": {f"{int(s)}/{t}": int(n) for (s, t), n in
                                     df.groupby(["site_id", "sentence_type"]).size().items()},
        "feature_config": cfg_note,
        "seconds": {"load": round(t_load, 1), "rules": round(t_rules, 1), "features": round(t_feat, 1),
                    "total": round(time.time() - t0, 1)},
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장 {path}  {T.shape} · feature 설정: {cfg_note} · {time.time() - t0:.0f}초")
    return 0


def main() -> int:
    if _WIN.real:
        if not _WIN.name:
            raise SystemExit("--real 모드는 --name 이 필요하다 (예: --name real)")
        if _WIN.truth:
            raise SystemExit("--real 모드에는 정답지가 없다 — --truth 를 빼라")
        return main_real19(_WIN)
    if _WIN.name:
        if not _WIN.truth:
            raise SystemExit("--name 모드는 --truth 가 필요하다 (예: --truth ds_007)")
        return main_threat19(_WIN)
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


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
