#!/usr/bin/env python3
"""생성기 manifest → 메시지 종류별 시트로 나눈 엑셀 한 벌.

    ./venv/Scripts/python.exe scripts/datagen/manifest_to_xlsx.py ds_004
    ./venv/Scripts/python.exe scripts/datagen/manifest_to_xlsx.py ds_004 --mmsi 440142150 440300120
    ./venv/Scripts/python.exe scripts/datagen/manifest_to_xlsx.py ds_004 --received-only

무엇을 위한 것인가
  "AIS 가 SOTDMA/ITDMA 보고 주기대로, ASM 이 MITDMA 대로 나가는가"를 사람이 직접
  대조하기 위한 것이다(2026-09-18 사용자 요청). 판정 결과가 아니라 한 선박의 송신을
  시간순으로 늘어놓은 표라, 엑셀에서 MMSI 하나를 필터 걸면 그 배의 사슬이 위에서
  아래로 읽힌다. 그래서 정렬은 (mmsi, vsi_time) 이다.

원천은 DB 가 아니라 manifest 다
  DB 는 수신소가 실제로 들은 행만 있어(수신율 ~64%) timeout 이 7→6→(유실)→4 로 보이면
  위반인지 못 들은 것인지 표만 봐서는 가를 수 없다. manifest 는 유실된 송신까지 전부
  있고 received 열로 갈린다. 정답지 라벨도 같은 행에 있다.

시트 나누기
  AIS_01 … AIS_23   msg_type 별. VDM(무선)·VDO(해안국 유선 사본)은 같은 시트에 두고
                    sentence_type 열로 가른다 — 같은 송신의 두 사본이라 나란히 봐야 한다.
  ASM_01 … ASM_07   !ABADM 의 ASM 메시지별. AIS 와 번호가 겹치므로 접두어로 구분한다.
  ASM_ALL           ASM 전부를 한 시트에 — 주소지정 체인(Msg 3)과 그 ACK(Msg 5)은 시트가
                    갈리는데, 한 배의 사슬을 시간순으로 읽으려면 섞여 있어야 한다.
  한 시트가 엑셀 한도(1,048,576행)를 넘으면 _a · _b … 로 쪼갠다 (ds_004 의 AIS_01 이
  1,043,966행이라 헤더까지 치면 걸린다).

열은 manifest 의 전 필드다. 앞쪽에 사슬을 읽을 때 늘 보는 열을 고정 순서로 두고,
나머지는 manifest 등장 순서를 따른다. 없는 값은 빈칸이다.

asm_comm_state(38비트 정수) 는 그대로는 못 읽으므로 바로 옆에 8개 필드(cs_tbc · cs_bid ·
cs_si1~3 · cs_ns1~3)와 누적 예고 슬롯 세 개(cs_pred1~3)를 풀어 둔다 — MITDMA 정합성은
cs_pred1/2/3 이 다음 세 블록의 vsi_slot 과, cs_ns1/2/3 이 그 블록의 asm_num_slots 과
같은가로 본다 (2026-09-21).

AIS 쪽 comm state 도 푼다 (2026-09-28 사용자 요청 — "AIS 메시지 comm state 다 풀어줘").
  manifest 의 slot_timeout·sub_message 는 생성기가 적어 준 값이라 sync 와 sub_message 의
  뜻(timeout 에 따라 슬롯 오프셋/UTC 시:분/슬롯 번호/수신국 수)이 없고 ITDMA 필드도 없다.
  그래서 nmea 원문의 19비트 comm state 를 직접 디코드해 slot_timeout 바로 옆에 둔다:
    ais_cs_kind      SOTDMA | ITDMA
    ais_cs_sync      0 UTC 직접 · 1 UTC 간접 · 2 기지국 · 3 다른 국
    ais_cs_timeout   SOTDMA slot time-out (7→0)
    ais_cs_sub_kind  timeout 0 → slot_offset · 1 → utc_hhmm · 2/4/6 → slot_number · 3/5/7 → received_stations
    ais_cs_sub       그 값 (utc_hhmm 은 "HH:MM")
    ais_cs_increment / ais_cs_slots / ais_cs_keep   ITDMA (Msg 3, 18/9 의 ITDMA 모드)
  Msg 15/16/20/22/23 은 페이로드 필드 전부를 dec_<필드> 열로 푼다 (Msg 20 은 offset/number/
  timeout/increment ×4 와 선언 슬롯 수 dec_declared_slots — 정상은 채널당 11).
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections import OrderedDict, defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from aisint.paths import generator_out  # noqa: E402
GEN_OUT = generator_out()          # .env.local AISINT_GENERATOR_OUT, 없으면 형제 저장소 out/
OUT_DIR = ROOT / "output" / "datagen" / "xlsx"

EXCEL_MAX_ROWS = 1_048_576          # 헤더 포함 한도
CHUNK = EXCEL_MAX_ROWS - 1

# 사슬을 읽을 때 늘 보는 열 — 이 순서로 앞에 둔다. 나머지는 manifest 등장 순서.
FRONT = [
    "mmsi", "vsi_time", "frame", "vsi_slot", "channel", "sentence_type", "msg_type",
    "received", "slot_timeout", "sub_message",
    "ais_cs_kind", "ais_cs_sync", "ais_cs_timeout", "ais_cs_sub_kind", "ais_cs_sub",
    "ais_cs_increment", "ais_cs_slots", "ais_cs_keep", "ais_cs_from",
    "asm_chain_id", "asm_block_index", "asm_announced_slot", "asm_num_slots", "asm_comm_state",
    "peer_mmsi", "anomaly_types", "station_role", "link", "site_id",
]


def sheet_key(r: dict) -> str:
    prefix = "ASM" if r.get("link") == "ASM" else "AIS"
    return f"{prefix}_{int(r.get('msg_type') or 0):02d}"


def load(path: Path, mmsis: set[int] | None, received_only: bool):
    rows: dict[str, list] = defaultdict(list)
    order: "OrderedDict[str, None]" = OrderedDict()
    op = gzip.open if path.suffix == ".gz" else open
    n = kept = 0
    with op(path, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            n += 1
            if mmsis and r.get("mmsi") not in mmsis:
                continue
            if received_only and not r.get("received"):
                continue
            for k in r:
                order.setdefault(k, None)
            rows[sheet_key(r)].append(r)
            if r.get("link") == "ASM":
                rows["ASM_ALL"].append(r)     # 종류를 섞어 한 배의 ASM 사슬을 시간순으로
            kept += 1
    return rows, list(order), n, kept


# ── 열 설명 시트 ("열설명", 맨 앞) — 2026-09-29 사용자 요청 ─────────────────────────
# 열 이름 → (뜻, 값·단위, 출처). 여기 없는 열은 "(설명 없음)" 으로 나오므로 새 열을 만들면 여기도 추가한다.
SHEET_DOCS = [
    ("열설명",      "이 시트. 모든 열의 뜻·값·출처"),
    ("AIS_NN",      "AIS 메시지 종류(NN)별 시트. VDM(무선 수신본)과 VDO(기지국이 자기 송신을 유선으로 올린 사본)가 같은 시트에 있고 sentence_type 으로 가른다"),
    ("ASM_NN",      "VDES ASM(!ABADM) 메시지 종류별 시트. AIS 와 번호가 겹쳐 접두어로 구분"),
    ("ASM_ALL",     "ASM 전부를 한 시트에 — 한 배의 주소지정 체인(3)과 ACK(5)를 시간순으로 읽기 위함"),
    ("정렬",        "모든 시트는 (mmsi, vsi_time) 순. MMSI 하나를 필터하면 그 배의 송신이 위에서 아래로 시간순"),
    ("행 한도",     "한 시트가 1,048,576행을 넘으면 _a·_b… 로 쪼갠다"),
]
COLUMN_DOCS = {
    # 앞쪽 고정 열
    "mmsi":          ("송신국 MMSI", "9자리. 기지국은 00/44 계열, 선박은 4401… 등", "manifest"),
    "vsi_time":      ("송신 시각 (가상 시계, UTC)", "yyyy-MM-ddTHH:mm:ss.SSSZ. 슬롯 시각 = 프레임 시작 + 슬롯×26.67 ms", "manifest"),
    "frame":         ("프레임 (1분 = 2,250슬롯) 시작 시각", "vsi_time 의 분 단위 절삭", "manifest"),
    "vsi_slot":      ("송신 슬롯 번호", "0~2249. VSI 문장의 슬롯", "manifest"),
    "channel":       ("채널", "A(161.975 MHz) / B(162.025 MHz)", "manifest"),
    "sentence_type": ("문장 종류", "VDM 무선 수신본 · VDO 기지국 자기 송신 사본 · ADM ASM", "manifest"),
    "msg_type":      ("메시지 종류", "AIS 1~27 또는 ASM 1/3/5/7 (link 로 구분)", "manifest"),
    "received":      ("수신소가 실제로 들었는가", "TRUE 수신 / FALSE 유실. 유실 행은 학습에 안 쓰지만 송신 진실로 남긴다", "manifest"),
    "lost_reason":   ("유실 사유 (received=FALSE 행에만 값)", "빈칸 수신 / WEAK 커버리지 공백(세기 부족) / CAPTURED 같은 슬롯 충돌에서 상대가 10 dB 이상 세서 밀림 / DESTROYED 세기 차 10 dB 미만 충돌로 양쪽 다 파괴. ds_007 부터", "manifest (정답지)"),
    "slot_timeout":  ("comm state 의 slot time-out (생성기가 적은 값)", "0~7. SOTDMA 는 프레임마다 1 감소, 0 이면 다음 프레임에 자리 반납·재선택", "manifest"),
    "sub_message":   ("comm state 의 sub message (생성기가 적은 값)", "뜻은 timeout 에 따라 다름 — ais_cs_sub_kind 참조. Msg 3(ITDMA)은 slot increment", "manifest"),
    # AIS comm state (nmea 디코드)
    "ais_cs_kind":   ("comm state 종류", "SOTDMA (Msg 1/2/4/11, 18/9 selector 0) / ITDMA (Msg 3, 18/9 selector 1)", "nmea 디코드"),
    "ais_cs_sync":   ("sync state", "0 UTC 직접 · 1 UTC 간접 · 2 기지국 동기 · 3 다른 국 동기. nmea 가 없으면 빈칸", "nmea 디코드"),
    "ais_cs_timeout": ("SOTDMA slot time-out", "7→0 순환. 기지국 Msg 4 도 같음", "nmea 디코드 또는 manifest"),
    "ais_cs_sub_kind": ("sub message 의 뜻", "timeout 0 → slot_offset · 1 → utc_hhmm · 2/4/6 → slot_number · 3/5/7 → received_stations", "timeout 에서 유도"),
    "ais_cs_sub":    ("sub message 값", "slot_offset(다음 슬롯까지 거리) / HH:MM / 슬롯 번호 / 수신 중인 국 수", "nmea 디코드 또는 manifest"),
    "ais_cs_increment": ("ITDMA slot increment", "다음 송신까지 슬롯 간격(= NI). Msg 3 만", "nmea 디코드 또는 manifest"),
    "ais_cs_slots":  ("ITDMA number of slots", "0~7. 예약할 연속 슬롯 수", "nmea 디코드"),
    "ais_cs_keep":   ("ITDMA keep flag", "1 = 다음 프레임에도 이 자리를 유지", "nmea 디코드"),
    "ais_cs_from":   ("위 ais_cs_* 값의 출처", "nmea = 원문 19비트를 풀었다 / manifest = 유실 행이라 원문이 없어 slot_timeout·sub_message 로 채웠다(sync·slots·keep 은 알 수 없음)", "이 스크립트"),
    # ASM MITDMA
    "asm_chain_id":  ("ASM 체인 번호", "주소지정 체인(3)과 그 ACK(5)가 같은 번호", "manifest"),
    "asm_block_index": ("체인 안 블록 순번", "0부터. MITDMA BID 와 같음", "manifest"),
    "asm_announced_slot": ("이 블록이 예고된 슬롯", "앞 블록의 comm state 가 가리킨 자리. 첫 블록은 비어 있음", "manifest"),
    "asm_num_slots": ("이 블록이 쓰는 슬롯 수", "1~3", "manifest"),
    "asm_comm_state": ("MITDMA comm state 38비트 정수 (원본)", "M.2092-2 Table 20. 옆의 cs_* 열로 풀어 둠", "manifest"),
    "cs_tbc":        ("TBC — 남은 블록 수", "블록마다 1 감소, 마지막이 1. 0 이면 주기 방송 모드", "asm_comm_state 디코드"),
    "cs_bid":        ("BID — 이 블록 번호", "= asm_block_index", "asm_comm_state 디코드"),
    "cs_si1":        ("SI1 — 다음 블록까지 슬롯 간격", "20~255, 0 = 없음. 누적 참조(앞 SI 가 가리킨 슬롯이 다음 기준)", "asm_comm_state 디코드"),
    "cs_ns1":        ("NS1 — 다음 블록의 슬롯 수", "1~3", "asm_comm_state 디코드"),
    "cs_si2":        ("SI2 — 그 다음 블록까지 간격", "SI1 이 가리킨 슬롯 기준", "asm_comm_state 디코드"),
    "cs_ns2":        ("NS2 — 그 블록의 슬롯 수", "1~3", "asm_comm_state 디코드"),
    "cs_si3":        ("SI3 — 셋째 블록까지 간격", "SI2 가 가리킨 슬롯 기준", "asm_comm_state 디코드"),
    "cs_ns3":        ("NS3 — 그 블록의 슬롯 수", "1~3", "asm_comm_state 디코드"),
    "cs_pred1":      ("예고 슬롯 1 = vsi_slot + SI1", "다음 블록의 vsi_slot 과 같아야 정합", "계산"),
    "cs_pred2":      ("예고 슬롯 2 = pred1 + SI2", "둘째 뒤 블록의 vsi_slot 과 같아야 정합", "계산"),
    "cs_pred3":      ("예고 슬롯 3 = pred2 + SI3", "셋째 뒤 블록의 vsi_slot 과 같아야 정합", "계산"),
    "cs_mode":       ("MITDMA 모드", "chain = 체인 / recurring(+gap) = 주기 방송(TBC 0 & NS1 0, SI1·SI2 가 16비트 간격 하나)", "계산"),
    # 정답지·메타
    "peer_mmsi":     ("상대 국 MMSI", "주소지정 질의·응답·ACK·Msg 16 대상. 방송이면 빈칸", "manifest"),
    "anomaly_types": ("이 메시지에 주입된 위반 종류", "없으면 빈칸. 여러 개면 | 로 연결", "manifest (정답지)"),
    "station_role":  ("송신국 역할", "SHIP 선박 / BASE 기지국", "manifest"),
    "link":          ("링크", "AIS / ASM(VDES)", "manifest"),
    "site_id":       ("이 행을 들은(또는 들었어야 할) 수신소", "1 부산역호텔 · 2 한국해양대. (여수 7·8 은 ds_005b 부터 없음)", "manifest"),
    "seq":           ("manifest 안 일련번호", "생성 순서", "manifest"),
    "run_id":        ("데이터셋 이름", "예: ds_005b", "manifest"),
    "scenario_id":   ("시나리오 이름", "A_NORMAL_CLEAN 등", "manifest"),
    "is_anomaly":    ("이 메시지가 위반인가", "1 / 0. anomaly_types 가 비어 있지 않으면 1", "manifest (정답지)"),
    "vessel_labels": ("이 선박이 전체적으로 위반하는 기준", "간헐 위반 선박의 정상 구간 메시지는 anomaly_types 가 비어도 이 값은 채워진다 (선박 단위 정답)", "manifest (정답지)"),
    "vessel_profile": ("선박 유형", "NORMAL 정상 / SINGLE 한 기준 위반 / MULTI 여러 기준 / INTERMITTENT 간헐 / SHIP·BASE(제어·질의 행) / FAKE 사칭·무허가 주체(roster 에 없는 가짜 MMSI, ds_007 부터, split=n/a)", "manifest"),
    "split":         ("학습 분할", "train / valid / test (MMSI 단위) / n/a(기지국·제어 행)", "manifest"),
    # 항법
    "speed":         ("대지속도 SOG", "노트, 소수 1자리. 102.3 = 없음(기지국·제어 메시지)", "manifest"),
    "status":        ("항해 상태", "0 항해중 · 1 정박 · 2 조종불능 · 5 계류 · 8 범주 · 15 미정(기지국·제어 메시지)", "manifest"),
    "heading":       ("선수방위", "도. 511 = 없음", "manifest"),
    "course":        ("대지침로 COG", "도, 소수 1자리. 360 = 없음", "manifest"),
    "lon":           ("경도", "도, 소수 6자리. ASM·제어 행은 송신국 위치", "manifest"),
    "lat":           ("위도", "도, 소수 6자리", "manifest"),
    # 수신 품질·원문
    "vsi_rssi":      ("수신 신호 세기", "dBm. 거리 모델 + 잡음(σ≈10 dB)", "manifest"),
    "vsi_snr":       ("신호 대 잡음비", "dB", "manifest"),
    "nmea":          ("AIS/ASM 원문 문장", "!AIVDM / !AIVDO / !ABADM. 유실된 선박 Msg 1/3/5 는 생성기가 문장을 만들지 않아 빈칸", "manifest"),
    "vsi_nmea":      ("VSI 문장 (슬롯·시각·세기)", "$AIVSI,…", "manifest"),
    # 사칭 물리
    "spoof_true_lat": ("사칭 선박의 진짜 위도", "위치 사칭 행만. 신고 위치(lat)와 다르다", "manifest (정답지)"),
    "spoof_true_lon": ("사칭 선박의 진짜 경도", "위치 사칭 행만", "manifest (정답지)"),
    "spoof_dist_ratio": ("진짜 거리 / 신고 거리", "수신소 기준", "manifest (정답지)"),
    "spoof_rssi_residual_db": ("E[RSSI|진짜 거리] − E[RSSI|신고 거리]", "dB. 거리 모델을 쓰는 수신소(site 1)에서만 0 이 아님 — 세기로 사칭을 가를 수 있는 여지", "manifest (정답지)"),
    # dec_* — Msg 15
    "dec_mmsi1":     ("Msg 15 질의 대상 A / Msg 16 할당 대상 A", "MMSI", "nmea 디코드"),
    "dec_type1_1":   ("Msg 15: 대상 A 에게 요청하는 첫 메시지 종류", "선박 3(+5) / 기지국 4", "nmea 디코드"),
    "dec_offset1_1": ("Msg 15: 첫 응답의 슬롯 오프셋", "0 = 자율 응답", "nmea 디코드"),
    "dec_type1_2":   ("Msg 15: 대상 A 에게 요청하는 둘째 메시지 종류", "5 (선박 대상일 때)", "nmea 디코드"),
    "dec_offset1_2": ("Msg 15: 둘째 응답의 슬롯 오프셋", "0 = 자율", "nmea 디코드"),
    "dec_mmsi2":     ("Msg 15 질의 대상 B", "이 생성기는 쓰지 않음(빈칸/0)", "nmea 디코드"),
    "dec_type2_1":   ("Msg 15: 대상 B 요청 종류", "미사용", "nmea 디코드"),
    "dec_offset2_1": ("Msg 15: 대상 B 오프셋", "미사용", "nmea 디코드"),
    # dec_* — Msg 16 / Msg 20
    "dec_offset1":   ("Msg 16: Offset A / Msg 20: 블록1 offset", "Msg 16 = 이 문장 슬롯에서 첫 할당 슬롯까지. Msg 20 = 이 문장 슬롯에서 예약 첫 슬롯까지", "nmea 디코드"),
    "dec_increment1": ("Msg 16: Increment A 코드 / Msg 20: 블록1 increment", "Msg 16 코드 1=1125·2=375·3=225·4=125·5=75·6=45 슬롯, 0=보고율 할당. Msg 20 = 반복 간격(슬롯), 0 = 반복 없음", "nmea 디코드"),
    "dec_number1":   ("Msg 20 블록1: 연속 슬롯 수", "1~15", "nmea 디코드"),
    "dec_timeout1":  ("Msg 20 블록1: 예약 유효 시간", "분(0~7). 국별로 7→0 순환", "nmea 디코드"),
    "dec_offset2":   ("Msg 20 블록2 offset", "BSR(Msg 4) 자리", "nmea 디코드"),
    "dec_number2":   ("Msg 20 블록2 연속 슬롯 수", "1", "nmea 디코드"),
    "dec_timeout2":  ("Msg 20 블록2 timeout", "블록1 과 같음", "nmea 디코드"),
    "dec_increment2": ("Msg 20 블록2 increment", "750 (BSR 3회/프레임)", "nmea 디코드"),
    "dec_offset3":   ("Msg 20 블록3 offset", "GP 자리", "nmea 디코드"),
    "dec_number3":   ("Msg 20 블록3 연속 슬롯 수", "3 (GP 연속 3칸)", "nmea 디코드"),
    "dec_timeout3":  ("Msg 20 블록3 timeout", "블록1 과 같음", "nmea 디코드"),
    "dec_increment3": ("Msg 20 블록3 increment", "1125", "nmea 디코드"),
    "dec_offset4":   ("Msg 20 블록4 offset", "미사용(0)", "nmea 디코드"),
    "dec_number4":   ("Msg 20 블록4 연속 슬롯 수", "미사용(0)", "nmea 디코드"),
    "dec_timeout4":  ("Msg 20 블록4 timeout", "미사용", "nmea 디코드"),
    "dec_increment4": ("Msg 20 블록4 increment", "미사용", "nmea 디코드"),
    "dec_declared_slots": ("Msg 20 이 선언한 예약 슬롯 수 (블록 4개를 프레임 끝까지 펼친 합)", "정상 = 채널당 11 (DLM 2 + BSR 3 + GP 6). ds_004 는 1,272~3,329 였음", "계산"),
    # dec_* — Msg 22
    "dec_channel_a": ("Msg 22: 채널 A 번호", "2087", "nmea 디코드"),
    "dec_channel_b": ("Msg 22: 채널 B 번호", "2088", "nmea 디코드"),
    "dec_txrx":      ("Msg 22/23: Tx/Rx 모드", "0 = 양 채널 송수신", "nmea 디코드"),
    "dec_power":     ("Msg 22: 송신 출력", "0 고출력 / 1 저출력", "nmea 디코드"),
    "dec_ne_lon":    ("Msg 22/23: 적용 구역 북동 모서리 경도", "0.1분 단위 정수", "nmea 디코드"),
    "dec_ne_lat":    ("Msg 22/23: 북동 모서리 위도", "0.1분 단위", "nmea 디코드"),
    "dec_sw_lon":    ("Msg 22/23: 남서 모서리 경도", "0.1분 단위", "nmea 디코드"),
    "dec_sw_lat":    ("Msg 22/23: 남서 모서리 위도", "0.1분 단위", "nmea 디코드"),
    "dec_addressed": ("Msg 22: 주소지정 여부", "0 = 방송(구역 지정)", "nmea 디코드"),
    "dec_band_a":    ("Msg 22: 채널 A 대역폭", "0 = 25 kHz", "nmea 디코드"),
    "dec_band_b":    ("Msg 22: 채널 B 대역폭", "0 = 25 kHz", "nmea 디코드"),
    "dec_zonesize":  ("Msg 22: 전이 구역 크기", "1~8 (해리)", "nmea 디코드"),
    # dec_* — Msg 23
    "dec_station_type": ("Msg 23: 대상 국 종류", "0 = 전체 이동국", "nmea 디코드"),
    "dec_ship_type": ("Msg 23: 대상 선박 종류", "0 = 전체", "nmea 디코드"),
    "dec_interval":  ("Msg 23: 지정 보고 주기", "0 = 자율 모드 그대로", "nmea 디코드"),
    "dec_quiet":     ("Msg 23: 정숙 시간", "분. 0 = 없음", "nmea 디코드"),
}


def write_doc_sheet(wb, cols_by_sheet: dict) -> None:
    """맨 앞 '열설명' 시트 — 열 이름·뜻·값·출처·어느 시트에 있나."""
    ws = wb.create_sheet("열설명")
    ws.append(["구분", "설명"])
    for k, v in SHEET_DOCS:
        ws.append([k, v])
    ws.append([])
    ws.append(["열 이름", "뜻", "값·단위", "출처", "있는 시트"])
    seen = OrderedDict()
    for sheet, cols in cols_by_sheet.items():
        for c in cols:
            seen.setdefault(c, []).append(sheet)
    n_sheets = len(cols_by_sheet)
    for c, sheets in seen.items():
        meaning, values, source = COLUMN_DOCS.get(c, ("(설명 없음 — COLUMN_DOCS 에 추가할 것)", "", ""))
        where = "전부" if len(sheets) == n_sheets else ", ".join(sheets)
        ws.append([c, meaning, values, source, where])
    missing = [c for c in seen if c not in COLUMN_DOCS]
    if missing:
        print(f"  ! 열설명 없는 열 {len(missing)}개: {missing}")


# ── AIS comm state (ITU-R M.1371 §3.3.7) — nmea 원문에서 직접 푼다 ─────────────────
AIS_CS_COLS = ["ais_cs_kind", "ais_cs_sync", "ais_cs_timeout", "ais_cs_sub_kind", "ais_cs_sub",
               "ais_cs_increment", "ais_cs_slots", "ais_cs_keep", "ais_cs_from"]
SOTDMA_TYPES = {1, 2, 4, 11}          # 19비트 SOTDMA 고정
ITDMA_TYPES = {3}                     # 19비트 ITDMA 고정
FLAG_TYPES = {9, 18}                  # comm state selector 비트로 갈림 (0 SOTDMA · 1 ITDMA)
DEC_TYPES = {15, 16, 20, 22, 23}      # 페이로드 필드 전부를 dec_* 로
SUB_KIND = {0: "slot_offset", 1: "utc_hhmm", 2: "slot_number", 3: "received_stations",
            4: "slot_number", 5: "received_stations", 6: "slot_number", 7: "received_stations"}


def _decode_nmea(nmea: str):
    """pyais 로 한 송신(다중 문장 포함)을 dict 로. 실패하면 None."""
    from pyais import decode
    try:
        parts = [x for x in nmea.split("\r\n") if x]
        return decode(*parts).asdict()
    except Exception:
        return None


def ais_comm_state(msg_type: int, d: dict | None):
    if not d or "radio" not in d or d["radio"] is None:
        return [None] * len(AIS_CS_COLS)
    r = int(d["radio"])
    if msg_type in SOTDMA_TYPES:
        itdma = False
    elif msg_type in ITDMA_TYPES:
        itdma = True
    elif msg_type in FLAG_TYPES:
        itdma = bool((r >> 19) & 0x1)          # Msg 9/18 은 20비트 — 맨 앞 1비트가 selector
        r &= 0x7FFFF
    else:
        return [None] * len(AIS_CS_COLS)
    sync = (r >> 17) & 0x3
    if itdma:
        inc, slots, keep = (r >> 4) & 0x1FFF, (r >> 1) & 0x7, r & 0x1
        return ["ITDMA", sync, None, None, None, inc, slots, keep, "nmea"]
    tmo, sub = (r >> 14) & 0x7, r & 0x3FFF
    kind = SUB_KIND[tmo]
    val = f"{(sub >> 9) & 0x1F:02d}:{(sub >> 2) & 0x3F:02d}" if tmo == 1 else sub
    return ["SOTDMA", sync, tmo, kind, val, None, None, None, "nmea"]


def ais_comm_state_from_manifest(msg_type: int, slot_timeout, sub_message):
    """nmea 가 없는 행(생성기는 유실된 선박 Msg 1/3/5 의 NMEA 를 만들지 않는다)은 manifest 의
    slot_timeout·sub_message 로 채운다. sync 는 알 수 없고, Msg 3 은 sub_message 가 increment 다."""
    if slot_timeout is None or slot_timeout != slot_timeout:
        return [None] * len(AIS_CS_COLS)
    tmo = int(slot_timeout)
    sub = None if sub_message is None or sub_message != sub_message else int(sub_message)
    if msg_type in ITDMA_TYPES:
        return ["ITDMA", None, None, None, None, sub, None, None, "manifest"]
    if msg_type in SOTDMA_TYPES:
        kind = SUB_KIND.get(tmo)
        val = (f"{(sub >> 9) & 0x1F:02d}:{(sub >> 2) & 0x3F:02d}" if (tmo == 1 and sub is not None) else sub)
        return ["SOTDMA", None, tmo, kind, val, None, None, None, "manifest"]
    return [None] * len(AIS_CS_COLS)


def _m20_declared(d: dict) -> int:
    """Msg 20 이 선언한 슬롯 수 — 블록마다 offset 부터 number 칸씩 increment 간격으로 프레임 끝까지."""
    n = 0
    for i in (1, 2, 3, 4):
        num, inc = d.get(f"number{i}") or 0, d.get(f"increment{i}") or 0
        if not num:
            continue
        base = d.get(f"offset{i}") or 0
        while base < 2250:
            n += num
            if not inc:
                break
            base += inc
    return n


def payload_fields(msg_type: int, d: dict | None) -> dict:
    """Msg 15/16/20/22/23 의 페이로드 필드를 dec_* 로."""
    if not d or msg_type not in DEC_TYPES:
        return {}
    out = {f"dec_{k}": v for k, v in d.items() if k not in ("msg_type", "repeat", "mmsi", "spare", "spare_1", "spare_2")}
    if msg_type == 20:
        out["dec_declared_slots"] = _m20_declared(d)
    return {k: (str(v) if isinstance(v, (bytes, bytearray)) else v) for k, v in out.items()}


# MITDMA comm state 38비트 (ITU-R M.2092-2 Annex 3 Table 20) — 생성기 MitdmaCommState 와 같은 배치.
#
#   비트  34   30   22    20   12    10    2     0
#         ├TBC─┼BID─┼SI1──┼NS1─┼SI2──┼NS2─┼SI3──┼NS3┤
#          4    4    8     2    8     2    8     2
#
#   TBC  남은 블록 수 (블록마다 1 감소, 마지막이 1)     BID  이 블록 번호 (= asm_block_index)
#   SIn  다음 n번째 전송까지 슬롯 간격 (20~255, 0=없음)  NSn  그 전송의 슬롯 수 (1~3)
#
# SI 는 <b>누적 참조</b>다 — 앞 SI 가 가리킨 슬롯이 다음 SI 의 기준이다 (AIS ITDMA 와 다르다).
# 그래서 예고 슬롯을 cs_pred1/2/3 로 미리 계산해 둔다: 다음 세 블록의 vsi_slot 과 같아야 한다.
# TBC=0 & NS1=0 은 주기 방송 모드 — SI1 이 SI2 의 상위 바이트(16비트 간격). 그 경우도 풀어 둔다.
CS_COLS = ["cs_tbc", "cs_bid", "cs_si1", "cs_ns1", "cs_si2", "cs_ns2", "cs_si3", "cs_ns3",
           "cs_pred1", "cs_pred2", "cs_pred3", "cs_mode"]


def decode_comm_state(v, cur_slot):
    if v is None or (isinstance(v, float) and v != v) or int(v) < 0:
        return [None] * len(CS_COLS)
    v = int(v)
    tbc, bid = (v >> 34) & 0xF, (v >> 30) & 0xF
    si1, ns1 = (v >> 22) & 0xFF, (v >> 20) & 0x3
    si2, ns2 = (v >> 12) & 0xFF, (v >> 10) & 0x3
    si3, ns3 = (v >> 2) & 0xFF, v & 0x3
    if tbc == 0 and ns1 == 0:                       # 주기 방송 모드 — 16비트 간격 하나
        gap = (si1 << 8) | si2
        pred1 = (int(cur_slot) + gap) % 2250 if cur_slot == cur_slot else None
        return [tbc, bid, si1, ns1, si2, ns2, si3, ns3, pred1, None, None, f"recurring(+{gap})"]
    preds, base = [], int(cur_slot) if cur_slot == cur_slot else None
    for si in (si1, si2, si3):
        if si == 0 or base is None:
            preds.append(None); continue
        base = (base + si) % 2250
        preds.append(base)
    return [tbc, bid, si1, ns1, si2, ns2, si3, ns3, *preds, "chain"]


def column_order(all_keys: list[str]) -> list[str]:
    front = [c for c in FRONT if c in all_keys]
    rest = [c for c in all_keys if c not in front]
    cols = front + rest
    if "asm_comm_state" in cols:                   # 풀어 쓴 열은 원본 바로 옆에
        i = cols.index("asm_comm_state") + 1
        cols = cols[:i] + CS_COLS + cols[i:]
    return cols


def to_frame(recs: list[dict], cols: list[str]) -> pd.DataFrame:
    df = pd.DataFrame.from_records(recs)
    if "msg_type" in df.columns and (df.get("link") == "AIS").any():
        types = df["msg_type"].fillna(0).astype(int)
        is_ais = df["link"] == "AIS"
        has_nmea = df["nmea"].notna() if "nmea" in df.columns else pd.Series(False, index=df.index)
        need = is_ais & types.isin(SOTDMA_TYPES | ITDMA_TYPES | FLAG_TYPES | DEC_TYPES) & has_nmea
        dec = {i: _decode_nmea(df.at[i, "nmea"]) for i in df.index[need]}
        cs = []
        for i in df.index:
            t = int(types[i])
            row = ais_comm_state(t, dec.get(i)) if need[i] else [None] * len(AIS_CS_COLS)
            if row[0] is None and is_ais[i] and t in (SOTDMA_TYPES | ITDMA_TYPES):
                row = ais_comm_state_from_manifest(t, df.at[i, "slot_timeout"] if "slot_timeout" in df else None,
                                                   df.at[i, "sub_message"] if "sub_message" in df else None)
            cs.append(row)
        df[AIS_CS_COLS] = pd.DataFrame(cs, index=df.index, columns=AIS_CS_COLS)
        if dec:
            extra = {i: payload_fields(int(types[i]), dec[i]) for i in dec}
            if any(extra.values()):
                ex = pd.DataFrame.from_dict(extra, orient="index")
                for c in ex.columns:
                    df[c] = ex[c]
    if "asm_comm_state" in df.columns:
        dec = [decode_comm_state(v, s) for v, s in zip(df["asm_comm_state"], df["vsi_slot"])]
        df[CS_COLS] = pd.DataFrame(dec, index=df.index, columns=CS_COLS)
    for c in cols:
        if c not in df.columns:
            df[c] = None
    tail = [c for c in df.columns if c not in cols]          # dec_* 처럼 시트마다 다른 열
    df = df[cols + sorted(tail)]
    # 리스트 값(anomaly_types · vessel_labels)은 엑셀에 못 들어간다 — '|' 로 잇는다
    for c in df.columns:
        if df[c].map(lambda v: isinstance(v, list)).any():
            df[c] = df[c].map(lambda v: "|".join(map(str, v)) if isinstance(v, list) else v)
    # 시각은 문자열 그대로 두되 정렬은 파싱해서 한다 — 엑셀이 밀리초를 잘라 먹지 않게
    key = pd.to_datetime(df["vsi_time"], errors="coerce") if "vsi_time" in df else None
    if key is not None:
        df = df.assign(_t=key).sort_values(["mmsi", "_t"], kind="mergesort").drop(columns="_t")
    return df.reset_index(drop=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_id", help="생성기 RUN_ID (예: ds_004)")
    ap.add_argument("--gen-dir", type=Path, default=GEN_OUT)
    ap.add_argument("--out", type=Path, default=None,
                    help=f"산출 파일 (기본 {OUT_DIR}/<run_id>.xlsx)")
    ap.add_argument("--mmsi", type=int, nargs="*", default=None,
                    help="이 MMSI 들만 (가벼운 파일로 먼저 볼 때)")
    ap.add_argument("--received-only", action="store_true",
                    help="수신된 행만 (기본은 유실 포함 — 사슬이 끊기지 않게)")
    a = ap.parse_args()

    path = a.gen_dir / f"{a.run_id}.manifest.jsonl.gz"
    if not path.exists():
        path = a.gen_dir / f"{a.run_id}.manifest.jsonl"
    if not path.exists():
        sys.exit(f"manifest 가 없다: {a.gen_dir}/{a.run_id}.manifest.jsonl[.gz]")

    tag = "" if not a.mmsi else "_" + "_".join(map(str, a.mmsi[:3])) + ("_etc" if len(a.mmsi) > 3 else "")
    tag += "_received" if a.received_only else ""
    out = a.out or (OUT_DIR / f"{a.run_id}{tag}.xlsx")
    out.parent.mkdir(parents=True, exist_ok=True)

    print(f"읽기  {path}")
    rows, keys, n, kept = load(path, set(a.mmsi) if a.mmsi else None, a.received_only)
    cols = column_order(keys)
    print(f"      {n:,}행 중 {kept:,}행 · 필드 {len(cols)}개 · 시트 {len(rows)}개")

    # 스트리밍으로 쓴다 (openpyxl write_only). pandas.to_excel 은 시트 전체를 메모리에
    # 만들었다가 마지막에 한 번에 저장하므로, 190만 행이면 17 GB 를 넘고 그동안 파일은
    # 0 바이트다 — 사용자가 그 빈 파일을 열어 "형식이 잘못됐다"는 오류를 봤다(2026-09-21).
    # 완성될 때까지는 .part 이름으로 쓰고 끝나면 바꾼다 — 최종 이름의 파일은 언제나 열린다.
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter

    part_path = out.with_name(out.name + ".part")
    wb = Workbook(write_only=True)
    cols_by_sheet: dict[str, list[str]] = {}
    try:
        for name in sorted(rows):
            df = to_frame(rows[name], cols)
            rows[name] = None                                 # 원본 dict 는 바로 놓는다
            n_parts = max(1, -(-len(df) // CHUNK))
            for j in range(n_parts):
                part = df.iloc[j * CHUNK:(j + 1) * CHUNK]
                sheet = name if n_parts == 1 else f"{name}_{chr(ord('a') + j)}"
                ws = wb.create_sheet(sheet)
                ws.freeze_panes = "A2"                                    # 헤더 고정
                ws.auto_filter.ref = f"A1:{get_column_letter(len(part.columns))}{len(part) + 1}"
                ws.append(list(part.columns))
                cols_by_sheet[sheet] = list(part.columns)
                for rec in part.itertuples(index=False, name=None):
                    ws.append([None if (isinstance(v, float) and v != v) else v for v in rec])
                print(f"  {sheet:10s} {len(part):>9,}행", flush=True)
            del df
        write_doc_sheet(wb, cols_by_sheet)
        wb.move_sheet("열설명", offset=-len(wb.sheetnames) + 1)    # 맨 앞으로
        wb.save(part_path)
    except BaseException:
        part_path.unlink(missing_ok=True)                     # 미완성 파일은 남기지 않는다
        raise
    part_path.replace(out)

    print(f"\n저장 {out}  ({out.stat().st_size / 2**20:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
