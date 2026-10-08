#!/usr/bin/env python3
"""생성기 manifest → 실해역 수집 파일과 같은 형식의 TXT.

    scripts/datagen/to_txt.py fix_v2

이걸 왜 거치나
  적재기(load_ais_raw.py)는 실해역 수집 파일을 읽도록 만들어졌고, 그 코드는 실측으로
  검증됐다. 새로 적재기를 짜는 대신 **생성 데이터를 그 형식으로 맞춘다** — 멀티파트
  조립·VSI 짝짓기·타입별 22개 테이블 파싱을 그대로 물려받는다.

내보내는 형식 (실해역 `AIS_실해역_데이터/kmou/*.txt` 와 동일)

    20200204 09:06:17.5990\t!AIVDM,1,1,3,A,177KI=00089>vAnD0L01=r`h0D@d,0*61
    20200204 09:06:17.5990\t$AIVSI,0,3,000617.59,660,-79,22*7B

  · 구분자는 탭 1개. 탭이 없는 줄은 적재기가 버린다
  · 맨 앞 시각은 KST naive — 적재기와 판정기 조회 SQL 이 그 전제로 쓰였다
  · VDM 과 그 짝인 VSI 는 같은 시각을 쓴다

정답지는 따로 뽑아 둔다
  DB 에는 안 넣지만(누설 방지) 채점에는 필요하다. manifest 는 벌당 81MB 라 적재 후
  지우게 되므로, 채점에 쓸 열만 골라 `output/datagen/truth/<RUN_ID>.parquet` 으로
  남긴다. 이걸 룰베이스·ML 판정과 조인해 재현율을 낸다.

무엇을 넣고 무엇을 빼나
  · `received:true` 만 넣는다. 유실분(received:false)이 DB 에 들어가면 "탐지 실패"와
    "관측 한계"를 가를 수 없게 된다 — manifest 에는 그대로 남아 있다
  · VDO 는 넣는다. 해안국 자기 송신 기록이라 사칭 판정의 직접 증거다.
    무선이 아니라 유선 사본이므로 짝이 되는 VSI 가 없다(수신 품질이 없다)
  · ASM(!ABADM)도 그대로 넣는다. 적재기가 !AIVDM 과 <b>같은 seq 공간</b>에서
    짝을 짓는다 — 시퀀스는 수신기가 올려 보내는 순서라 두 링크가 한 벌을 나눠 쓴다
  · 정답지(anomaly_types·split 등)는 넣지 않는다. 전파에 실리는 정보가 아니고,
    DB 에 있으면 룰베이스가 실수로 feature 로 읽을 수 있다

파일 나누기
  <out>/<수신소>/<RUN_ID>_<날짜>_<시>.txt

  적재기는 `src_file` 단위로 "이미 넣었는지"를 판단한다. RUN_ID 가 파일명에 들어가므로
  시드가 다른 여러 벌을 --rebuild 없이 그냥 쌓을 수 있다.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

# 생성기 ReceiverSite enum 과 1:1. 코드는 실해역 sites.yaml 과 같은 이름을 쓴다
# (site 1·2 는 실제로 같은 지점이다) — 나중에 두 DB 를 나란히 볼 때 헷갈리지 않게.
SITES = {
    1: ("busan_station", "부산역 인근 호텔", 35.111937, 129.040026),
    2: ("kmou", "국립한국해양대학교 아치캠퍼스", 35.080500, 129.088600),
    7: ("yeosu_dolsan", "여수 돌산", 34.730406, 127.738480),
    8: ("yeosu_hotel", "여수 호텔", 34.757351, 127.663402),
}

KST = timedelta(hours=9)
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
from aisint.paths import generator_out  # noqa: E402
DEFAULT_GEN = generator_out()      # .env.local AISINT_GENERATOR_OUT, 없으면 형제 저장소 out/
DEFAULT_OUT = REPO / "data" / "datagen"
TRUTH_DIR = REPO / "output" / "datagen" / "truth"

# 채점에 쓰는 열만 남긴다. 나머지(nmea·좌표·속도 등)는 DB 에 이미 있다.
TRUTH_COLS = ["run_id", "mmsi", "msg_type", "vsi_time", "frame", "vsi_slot",
              "channel", "sentence_type", "link", "station_role", "vessel_profile",
              "split", "anomaly_types", "vessel_labels",
              # ds_009 부터(생성기 80c0cf2): 합성 배(항적 재사용) 행에만 원본 항적 MMSI 가 있다 — 옛 벌·실측 배 행은
              # 결측. "같은 항적 = 같은 배" 로 train/eval 을 가르는 데 쓴다(2026-10-08 A2 §4). DB 에는 넣지 않는다.
              "track_mmsi",
              # ── ASM 전용 (link=="ASM" 인 행만 값이 있다) ──────────────
              # 예고(comm state)와 실제(vsi_slot)를 대조하는 것이 ASM 판정의 뼈대라,
              # 생성기가 인코딩 <b>전에</b> 들고 있던 이 값들이 채점의 기준이 된다.
              # asm_announced_slot ≠ vsi_slot 이면 곧 ASM_PREDICT_MISMATCH 다.
              "asm_num_slots", "asm_announced_slot", "asm_chain_id",
              "asm_block_index", "asm_comm_state", "peer_mmsi"]

# 위 중 정수형. NULL 이 섞이면 pandas 가 float64 로 바꿔 버리는데, comm state 는
# 38비트라 나중에 비트 연산을 하려면 정수여야 한다 → nullable Int64 로 못 박는다.
TRUTH_INT_COLS = ["asm_num_slots", "asm_announced_slot", "asm_chain_id",
                  "asm_block_index", "asm_comm_state", "peer_mmsi", "track_mmsi"]


def manifest_path(gen_dir: Path, run_id: str) -> Path:
    for suffix in (".manifest.jsonl.gz", ".manifest.jsonl"):
        p = gen_dir / f"{run_id}{suffix}"
        if p.exists():
            return p
    sys.exit(f"manifest 가 없다: {gen_dir}/{run_id}.manifest.jsonl[.gz]")


def write_sites_yaml(out_dir: Path, used: set[int]) -> None:
    """적재기가 읽는 장소 카탈로그. 선언 안 된 폴더가 있으면 적재가 거부된다."""
    lines = [
        "# 생성 데이터의 수신소 — generator 의 ReceiverSite enum 과 1:1.",
        "# scripts/datagen/to_txt.py 가 만든다. 손으로 고치지 말 것.",
        "",
        "sites:",
    ]
    for sid in sorted(used):
        code, name, lat, lon = SITES[sid]
        lines += [
            f"  - code: {code}",
            f"    name: {name}",
            f"    lat: {lat}",
            f"    lon: {lon}",
            f"    antenna_h_m: null",
            f"    note: 생성 데이터 (generator site_id={sid})",
            "",
        ]
    (out_dir / "sites.yaml").write_text("\n".join(lines), encoding="utf-8")


def convert(run_id: str, gen_dir: Path, out_dir: Path, truth_only: bool = False) -> int:
    src = manifest_path(gen_dir, run_id)
    print(f"읽는 중: {src}")

    handles: dict[tuple[str, str], object] = {}
    stat = Counter()
    used_sites: set[int] = set()
    prev_ts: datetime | None = None
    truth: list[dict] = []

    opener = gzip.open if src.suffix == ".gz" else open
    with opener(src, "rt", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            stat["행"] += 1
            if not row.get("received"):
                stat["유실(제외)"] += 1
                continue

            nmea = row.get("nmea")
            if not nmea:
                stat["nmea 없음(제외)"] += 1
                continue

            # vsi_time 은 UTC. 적재기·조회 SQL 은 KST naive 를 전제한다
            utc = datetime.strptime(row["vsi_time"], "%Y-%m-%dT%H:%M:%S.%fZ")
            kst = utc + KST
            if prev_ts is not None and kst < prev_ts:
                stat["시간 역행"] += 1
            prev_ts = kst
            ts = f"{kst:%Y%m%d %H:%M:%S}.{kst.microsecond // 100:04d}"

            sid = row["site_id"]
            if sid not in SITES:
                sys.exit(f"모르는 site_id={sid} — SITES 에 추가할 것")
            used_sites.add(sid)
            code = SITES[sid][0]
            key = (code, f"{kst:%Y-%m-%d_%H}")

            fh = handles.get(key) if not truth_only else None
            if fh is None and not truth_only:
                d = out_dir / code
                d.mkdir(parents=True, exist_ok=True)
                fh = handles[key] = (d / f"{run_id}_{key[1]}.txt").open(
                    "w", encoding="utf-8")

            if fh is not None:
                # Msg 5 처럼 한 송신이 여러 문장(멀티파트)이면 manifest 의 nmea 가 CRLF 로
                # 이어져 있다 — 적재기는 줄마다 시각 탭이 있어야 읽으므로 문장마다 붙인다
                for part in nmea.replace("\r\n", "\n").split("\n"):
                    if part:
                        fh.write(f"{ts}\t{part}\n")
            stat[row.get("sentence_type", "VDM")] += 1
            truth.append({k: row.get(k) for k in TRUTH_COLS})

            # VDO 는 유선 사본이라 짝이 되는 VSI 가 없다
            vsi = row.get("vsi_nmea")
            if vsi:
                if fh is not None:
                    fh.write(f"{ts}\t{vsi}\n")
                stat["VSI"] += 1

    for fh in handles.values():
        fh.close()
    if not truth_only:
        write_sites_yaml(out_dir, used_sites)

    # 정답지 — 채점 전용. DB 에는 넣지 않는다(§0-2 누설 차단)
    TRUTH_DIR.mkdir(parents=True, exist_ok=True)
    t = pd.DataFrame(truth)
    t["vsi_time"] = pd.to_datetime(t["vsi_time"].str.replace("Z", "", regex=False))
    t["frame"] = pd.to_datetime(t["frame"].str.replace("Z", "", regex=False))
    t["anomaly_types"] = t["anomaly_types"].map(lambda v: "|".join(v or []))
    t["vessel_labels"] = t["vessel_labels"].map(lambda v: "|".join(v or []))
    for col in TRUTH_INT_COLS:
        t[col] = pd.to_numeric(t[col], errors="coerce").astype("Int64")
    t.to_parquet(TRUTH_DIR / f"{run_id}.parquet", index=False)
    print(f"정답지 {len(t):,}행 → {TRUTH_DIR / (run_id + '.parquet')}")

    print(f"\n파일 {len(handles)}개 → {out_dir}")
    for k in ("행", "유실(제외)", "nmea 없음(제외)", "VDM", "ADM", "VDO", "VSI", "시간 역행"):
        if stat[k]:
            print(f"  {k:16s} {stat[k]:>10,}")
    # VSI 가 붙는 것은 무선으로 받은 것 — VDM 과 ADM 이다. VDO 는 유선 사본이라 없다.
    # ADM 을 빼고 세면 ASM 을 켠 벌마다 이 경고가 헛돈다(실제로 그랬다).
    if (over_air := stat["VDM"] + stat["ADM"]) != stat["VSI"]:
        print(f"  ⚠ VDM+ADM {over_air:,} ≠ VSI {stat['VSI']:,} — 짝이 없는 송신이 있다")
    if stat["시간 역행"]:
        print(f"  ⚠ 시각이 역행하는 줄이 있다 — 생성기 쪽을 볼 것")
    print(f"  수신소 {len(used_sites)}곳: "
          f"{', '.join(SITES[s][0] for s in sorted(used_sites))}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_id", nargs="+", help="생성기 RUN_ID (여러 개 가능)")
    ap.add_argument("--gen-dir", type=Path, default=DEFAULT_GEN,
                    help=f"생성기 out 디렉터리 (기본 {DEFAULT_GEN})")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT,
                    help=f"TXT 를 쓸 곳 (기본 {DEFAULT_OUT})")
    ap.add_argument("--truth-only", action="store_true",
                    help="TXT 는 만들지 않고 정답지 parquet 만 뽑는다 "
                         "(이미 적재한 벌의 채점 자료를 되살릴 때)")
    a = ap.parse_args()
    for run in a.run_id:
        convert(run, a.gen_dir, a.out_dir, a.truth_only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
