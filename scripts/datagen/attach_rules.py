#!/usr/bin/env python3
"""동결 룰베이스 참고 열(y_rule__<EVENT9>·hold_*·rule_seen)을 이미 만든 표에 붙인다 — build_ml_table.attach_rulebase 그대로 호출.
   사용: python -I attach_rules.py ds013 output/datagen/rules_ds013"""
import sys, json
from pathlib import Path
import pandas as pd
sys.path.insert(0, "src"); sys.path.insert(0, "scripts/datagen")
import build_ml_table as B
name, rules_dir = sys.argv[1], Path(sys.argv[2])
p = Path(f"output/datagen/ml_table_{name}.parquet")
T = pd.read_parquet(p)
if any(c.startswith("hold_") for c in T.columns):
    raise SystemExit(f"{p.name} 에 이미 hold_ 열이 있다")
RB, info = B.attach_rulebase(T, rules_dir)
T = pd.concat([T, RB], axis=1)
T.to_parquet(p, index=False)
mp = p.with_suffix(".meta.json")
meta = json.loads(mp.read_text(encoding="utf-8"))
meta["rulebase"] = info
mp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"{p.name}: 룰베이스 {info['rules_dir']} 이벤트 {info['events']:,} · 룰이 본 위치 보고 행 {(info['rule_seen_rate_pos'] or 0)*100:.2f}% · hold {info['hold_rows']} · 열 {T.shape[1]}")
