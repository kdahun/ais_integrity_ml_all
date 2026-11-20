#!/usr/bin/env python3
"""VDE 룰 연기 시험 — 생성기 GUI 기록(정상 시나리오만, 위반 0)에 룰을 돌려 양성이 0 인지 본다.

    ./venv/Scripts/python.exe tests/vde/rules_gui_check.py

GUI 기록은 전부 송신 = 전부 수신으로 본다(유실 없음). 해안국 송신 기록(txlog)은 진짜 국(adjacent=1)이
보낸 패킷 전부로 만든다 — 그러면 SHORE_SPOOF 도 0 이어야 한다. 정상 예외 셋(연속 전송·NACK 재시도)이
GUI 기록에 들어 있어 NO_ALLOC·SLOT_MISUSE 가 그것을 위반으로 잡지 않는지가 핵심이다.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from aisint.engines.threat.whitelist import load_whitelist  # noqa: E402
from aisint.engines.vde import rules  # noqa: E402
from aisint.paths import generator_out  # noqa: E402
from aisint.vde.table import packet_row  # noqa: E402


def main() -> int:
    rows = []
    for f in sorted(Path(generator_out()).glob("vde_gui_*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                g = json.loads(line)
                r = packet_row(g["sentences"][0], g["sentences"][1], datetime.fromisoformat(g["utc"]))
                r.update(site_id=1, scenario=g["scenario"], src_file=f.name)
                rows.append(r)
    df = pd.DataFrame(rows)
    df["vsi_time"] = pd.to_datetime(df["vsi_utc"])
    wl = load_whitelist()
    adj = set(wl.mmsi[wl.adjacent == 1].astype(int))
    sh = df[df.mmsi.isin(adj)]
    txlog = pd.DataFrame({"station_mmsi": sh.mmsi, "abs_slot": sh.abs_slot, "leg": sh.leg,
                          "packet_sha256": sh.packet_hex.map(rules.packet_sha256)})
    ctx = {"whitelist": wl, "site1": (35.111937, 129.040026), "txlog": txlog, "txlog_gaps": pd.DataFrame()}
    out = rules.detect_all(df, ctx)
    print(f"GUI 패킷 {len(df):,}행 · 시나리오 {df.scenario.value_counts().to_dict()}")
    bad = 0
    for c in rules.CODES:
        n = int(out[c].sum())
        h = int(out[f"{c}_hold"].notna().sum())
        # RR_FLOOD 는 예외 — GUI 는 사람이 버튼을 연타해 같은 배가 응답 전에 #90 을 또 보낸 동시 세션이
        # 있다(예: 23:44:28.000 요청은 끝내 응답이 없고 1.3 s 뒤 또 요청). 프로토콜상 실제로 7 s 안 재요청이라
        # 양성이 맞다 — 개수만 보여 주고 실패로 세지 않는다.
        info = c == "VDE_RR_FLOOD"
        bad += 0 if info else n
        mark = "·" if info else ("✓" if n == 0 else "✗")
        print(f"  {mark} {c:18s} 양성 {n:>5}  보류 {h:>5}" + ("  (GUI 연타 — 참고)" if info else ""))
        if n and not info:
            show = df.loc[out[c], ["src_file", "scenario", "vsi_utc", "leg", "vsi_slot", "msg_types", "mmsi",
                                   "dest_mmsi"]].assign(kind=out.loc[out[c], f"{c}_kind"])
            print(show.head(8).to_string())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
