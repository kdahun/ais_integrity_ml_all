#!/usr/bin/env python3
"""배 무리(A/B/F) — 여러 벌에 걸친 "같은 배"를 학습쪽·평가쪽으로 결정적으로 나눈다 (2026-10-08 A2 §1-2·§4).

    ./venv/Scripts/python.exe scripts/datagen/ship_groups.py \
        --train ds_007,ds_008,ds_009,ds_010 --eval ds_011 --unit family --eval-share 0.5

무엇이 "같은 배"인가 (단위, `--unit`)
  family  항적 가족 — 정답지의 `track_mmsi`(합성 배 행에만 있는 원본 항적 MMSI, 생성기 80c0cf2)가 같으면 같은 배.
          실측 배는 자기 MMSI 가 곧 가족. 근거(코디네이터 메모 §4): 합성 배는 같은 항적을 회전·평행이동한 것이라
          train 과 평가에 갈라 두면 "외운 것을 맞히는" 셈이 된다.
  mmsi    MMSI 가 같을 때만 같은 배(합성 복제본은 다른 배로 본다) — 비교·재현용.

규칙
  · 단위가 학습 벌에만 나오면 A(학습), 평가 벌에만 나오면 F(가짜 주체·그 벌 고유 — 그대로), 양쪽에 다 나오면
    `--eval-share` 비율로 B(평가)·A(학습)에 나눈다. B 는 학습 벌에서 빠지고 A 는 평가 벌에서 빠진다 —
    같은 단위가 학습·평가 양쪽에 들어가는 일은 없다(CLAUDE.md "분할은 MMSI 단위").
  · 나누기는 해시(md5) 순서로 결정적이고, 희귀한 라벨(정답지 anomaly_types ∪ vessel_labels)부터 그 라벨을 가진
    단위를 번갈아 배정한다(2026-10-01 A/B 규칙·`restratify` 와 같은 방식) — 사칭 대상·피해 배가 한쪽에 몰리지 않게.
  · `--eval-share 0` 이면 양쪽에 나오는 단위는 전부 A(= 지시서 §1-2 글자 그대로: 평가 벌에서 제외).
  · `--stations both`(기본, 2026-10-28 A4 ②): 정식 국(화이트리스트 adjacent=1 기지국 MMSI)은 가족 분할에서 빼고 무리 S 로 두어
    학습·평가 양쪽에 다 넣는다 — 국은 항적 가족이 아니고, 등록 국의 정당한 Msg 4/20/22/23(음성)이 학습에 없으면 XGB 가
    UNAUTH_CONTROL_MSG 를 못 배운다(A2 CHANGES §5 UNAUTH 78.2). `--stations split` 이면 전처럼 배와 같이 나눈다.

산출 `output/datagen/ship_groups.json` — build_ml_table.py `--groups` 가 읽는다. 벌별·무리별 배 수와 라벨별 A/B 수를 함께 적는다.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
OUT = ROOT / "output" / "datagen"
TRUTH_DIR = OUT / "truth"


def _h(x) -> str:
    return hashlib.md5(str(x).encode()).hexdigest()


def load_run(run: str) -> pd.DataFrame:
    """정답지 → (mmsi, family, labels) — VDM 행만(표의 행 정의와 같다). family = track_mmsi(있으면) 아니면 mmsi."""
    from label_alias import canon_list
    f = TRUTH_DIR / f"{run}.parquet"
    if not f.exists():
        raise SystemExit(f"정답지가 없다: {f} — to_txt.py {run} (--truth-only) 로 만든다")
    cols = ["mmsi", "sentence_type", "anomaly_types", "vessel_labels"]
    has_track = "track_mmsi" in pd.read_parquet(f, columns=None).columns[:0].tolist() or True
    t = pd.read_parquet(f)
    t = t[t.sentence_type == "VDM"]
    fam = t["track_mmsi"] if "track_mmsi" in t.columns else pd.Series(pd.NA, index=t.index, dtype="Int64")
    fam = fam.astype("Int64").fillna(t.mmsi.astype("int64")).astype("int64")
    lab = (t.anomaly_types.fillna("") + "|" + t.vessel_labels.fillna(""))
    g = pd.DataFrame({"mmsi": t.mmsi.astype("int64"), "family": fam, "lab": lab})
    per = g.groupby("mmsi").agg(family=("family", "first"), n_fam=("family", "nunique"),
                                lab=("lab", lambda s: set(canon_list("|".join(s).split("|"))) - {""}))
    bad = per[per.n_fam > 1]
    if len(bad):
        raise SystemExit(f"{run}: 한 MMSI 에 track_mmsi 가 둘 이상 {bad.index.tolist()[:5]}")
    return per


def assign(shared: list, labels: dict, share: float) -> dict:
    """희귀한 라벨부터, 해시 순서로, 라벨 안에서 B 비율이 share 가 되게 번갈아."""
    freq: dict[str, int] = {}
    for u in shared:
        for x in labels[u]:
            freq[x] = freq.get(x, 0) + 1
    out: dict = {}
    for lab in sorted(freq, key=lambda x: (freq[x], x)):
        cnt = {"A": 0, "B": 0}
        for u in shared:
            if lab in labels[u] and u in out:
                cnt[out[u]] += 1
        for u in sorted((u for u in shared if lab in labels[u] and u not in out), key=_h):
            g = "B" if cnt["B"] < share * (cnt["A"] + cnt["B"] + 1) - 1e-9 else "A"
            out[u] = g
            cnt[g] += 1
    cnt = {"A": 0, "B": 0}
    for u in sorted((u for u in shared if u not in out), key=_h):
        g = "B" if cnt["B"] < share * (cnt["A"] + cnt["B"] + 1) - 1e-9 else "A"
        out[u] = g
        cnt[g] += 1
    return out


def station_units() -> set:
    """정식 국 = 화이트리스트 adjacent=1 MMSI (config/base_station_whitelist.csv). 파일이 없으면 빈 집합."""
    sys.path.insert(0, str(ROOT / "src"))
    from aisint.engines.threat.whitelist import load_whitelist
    wl = load_whitelist()
    return set() if wl is None else {int(m) for m in wl.loc[wl.adjacent == 1, "mmsi"]}


def build(train_runs: list[str], eval_runs: list[str], unit: str, share: float, stations: str = "both") -> dict:
    runs = train_runs + eval_runs
    per = {r: load_run(r) for r in runs}
    key = (lambda r, m: int(per[r].loc[m, "family"])) if unit == "family" else (lambda r, m: int(m))
    in_train: set = set(); in_eval: set = set(); labels: dict = {}
    for r in runs:
        for m in per[r].index:
            u = key(r, m)
            (in_train if r in train_runs else in_eval).add(u)
            labels.setdefault(u, set()).update(per[r].loc[m, "lab"])
    # 정식 국(S) — 가족 분할 밖, 학습·평가 양쪽 (2026-10-28 A4 ②)
    st = (station_units() & (in_train | in_eval)) if stations == "both" else set()
    shared = sorted((in_train & in_eval) - st)
    grp = {u: "A" for u in in_train - in_eval - st}
    grp.update({u: "F" for u in in_eval - in_train - st})
    grp.update(assign(shared, labels, share))
    grp.update({u: "S" for u in st})
    # 벌별 표: 무리별 배(MMSI) 수 · 그 벌에서 남는 배 수
    table = {}
    family_of = {}
    for r in runs:
        gs = {"A": 0, "B": 0, "F": 0, "S": 0}
        for m in per[r].index:
            gs[grp[key(r, m)]] += 1
        keep = {"A", "F", "S"} if r in train_runs else {"B", "F", "S"}
        table[r] = {"ships": int(len(per[r])), "synthetic": int((per[r].family != per[r].index).sum()),
                    **gs, "kept": sum(v for k, v in gs.items() if k in keep), "keep_groups": sorted(keep)}
        family_of[r] = {str(m): int(f) for m, f in per[r].family.items() if int(f) != int(m)}
    labels_by_group = {}
    for x in sorted({x for u in shared for x in labels[u]}):
        labels_by_group[x] = {g: sum(1 for u in shared if x in labels[u] and grp[u] == g) for g in "AB"}
    return {"unit": unit, "eval_share": share, "train_runs": train_runs, "eval_runs": eval_runs,
            "created": datetime.datetime.now().isoformat(timespec="seconds"),
            "stations": {"mode": stations, "mmsi": sorted(st),
                         "rule": "정식 국(화이트리스트 adjacent=1)은 가족 분할 밖 무리 S — 학습·평가 양쪽 (2026-10-28 A4 ②)"},
            "n_units": {"train_only(A)": len(in_train - in_eval - st), "eval_only(F)": len(in_eval - in_train - st),
                        "shared": len(shared), "shared_A": sum(1 for u in shared if grp[u] == "A"),
                        "shared_B": sum(1 for u in shared if grp[u] == "B"), "stations(S)": len(st)},
            "by_run": table, "labels_by_group": labels_by_group,
            "family_of": family_of, "groups": {str(u): g for u, g in sorted(grp.items())}}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--train", default="ds_007,ds_008,ds_009,ds_010")
    ap.add_argument("--eval", default="ds_011")
    ap.add_argument("--unit", choices=("family", "mmsi"), default="family")
    ap.add_argument("--eval-share", type=float, default=0.5, help="양쪽에 나오는 단위 중 평가(B)로 보낼 비율")
    ap.add_argument("--stations", choices=("both", "split"), default="both",
                    help="정식 국(화이트리스트 adjacent=1): both = 가족 분할 밖 무리 S 로 학습·평가 양쪽(기본, 2026-10-28 A4 ②) · split = 전처럼 배와 같이 나눔")
    ap.add_argument("--out", type=Path, default=OUT / "ship_groups.json")
    a = ap.parse_args()
    doc = build(a.train.split(","), a.eval.split(","), a.unit, a.eval_share, a.stations)
    a.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"단위 {a.unit} · 평가 비율 {a.eval_share} · 정식 국 {a.stations} {doc['stations']['mmsi']} · 단위 수 {doc['n_units']}")
    print(f"\n  {'벌':8s} {'배':>6s} {'합성':>6s} {'A':>6s} {'B':>6s} {'F':>6s} {'S':>4s} {'남김':>6s}  남기는 무리")
    for r, t in doc["by_run"].items():
        print(f"  {r:8s} {t['ships']:>6,} {t['synthetic']:>6,} {t['A']:>6,} {t['B']:>6,} {t['F']:>6,} {t['S']:>4,} {t['kept']:>6,}  {'+'.join(t['keep_groups'])}")
    print(f"\n  라벨별 공유 단위 A/B: " + ", ".join(f"{k} {v['A']}/{v['B']}" for k, v in doc["labels_by_group"].items()))
    print(f"\n저장 {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
