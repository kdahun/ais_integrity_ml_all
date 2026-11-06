#!/usr/bin/env python3
"""코드별 이진 분류기 학습 — 라벨은 룰베이스·threat 판정.

    ./venv/bin/python scripts/datagen/train_ml.py

왜 코드별로 따로 만드나
  기준마다 신호가 다르다. 보고주기 위반은 시간 간격이, 슬롯 침범은 프레임 안의 이웃이,
  고정 송신기는 신호 세기가 결정한다. 하나의 다중분류기로 묶으면 드문 코드가 흔한
  코드에 묻힌다 — 기존 XGBoost 트랙이 코드별 9종을 두는 이유와 같다.

무엇을 배우나
  <b>룰베이스가 붙인 라벨</b>이다. 정답지가 아니다. 그래야 실해역에 그대로 옮길 수
  있다(실측에는 정답이 없다). 대신 채점은 정답지로 한다 — 그 둘을 나눠 두면
  "ML 이 룰보다 더 잡은 것"이 발견인지 오탐인지 가릴 수 있다(설계 §6-1).

분할은 MMSI 단위다(생성기가 정한 split 을 그대로 쓴다). 같은 배가 train 과 test 에
동시에 있으면 안 된다 — CLAUDE.md 불변 규칙.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "output" / "datagen"
MODEL_DIR = OUT / "models"

from aisint.core.features import FEATURE_EXCLUDE  # noqa: E402

# 학습에서 반드시 빼는 것 — 라벨 자체, 정답지, 메타
DROP_ALWAYS = {"mmsi", "vsi_time", "frame", "site_id", "channel", "vsi_slot",
               "truth_msg", "truth_vessel", "truth_matched", "split", "split_gen", "vessel_profile",
               "msg_type", "segment_id", "run", "ship_family", "grp"}
MIN_POSITIVE = 200          # 이보다 적은 양성은 학습하지 않는다


def feature_cols(X: pd.DataFrame, codes: list[str]) -> list[str]:
    bad = DROP_ALWAYS | set(codes) | set(FEATURE_EXCLUDE)
    cols = [c for c in X.columns
            if c not in bad and pd.api.types.is_numeric_dtype(X[c])]
    return cols


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--table", type=Path, default=OUT / "ml_table.parquet")
    ap.add_argument("--rounds", type=int, default=200)
    # ASM 표는 파일 이름 앞에 asm_ 을 붙여 AIS 산출물과 갈라 둔다 (표가 서로 다른
    # 모집단이라 코드·feature 목록도 따로 가야 한다)
    ap.add_argument("--prefix", default="", help="산출물 이름 접두 (예: asm_)")
    ap.add_argument("--min-pos", type=int, default=None,
                    help="이보다 양성이 적은 코드는 건너뛴다 (예전 표 기본 200, ASM 표는 50 권장, "
                         "--target 모드 기본 30)")
    # 위협 엔진 19코드 · 두 버전 (2026-10-01)
    ap.add_argument("--target", choices=("truth", "rule"),
                    help="truth = 버전 G(생성기 정답) · rule = 버전 R(위협 엔진 판정). "
                         "주면 19코드 표(ml_table_<name>.parquet)를 코드별 feature 로 학습한다")
    ap.add_argument("--out", type=Path, help="--target 모드 모델 폴더 (기본 output/datagen/models_G|R)")
    ap.add_argument("--no-selection", action="store_true",
                    help="설정의 selection(SHAP 거르기·절단)을 무시하고 손 목록(XGB_PER_CODE)으로 학습 — 전/후 비교 실험용")
    # 2026-10-08 A2 §1-4 — 조정 가능 항목(전 코드 공통 CLI + 코드별 JSON). 바꾼 값과 근거는 report.json·CHANGES 에.
    ap.add_argument("--max-depth", type=int, default=6)
    ap.add_argument("--eta", type=float, default=0.1)
    ap.add_argument("--min-child-weight", type=float, default=1.0)
    ap.add_argument("--subsample", type=float, default=0.8)
    ap.add_argument("--colsample", type=float, default=0.8)
    ap.add_argument("--spw", default="auto", help="scale_pos_weight — auto(음성/양성)·숫자·'cap:N'(auto 를 N 으로 상한)")
    ap.add_argument("--params-json", type=Path,
                    help="코드별 덮어쓰기 JSON {코드: {max_depth, eta, min_child_weight, subsample, colsample, spw, rounds}} — valid 로 정한 값")
    ap.add_argument("--refit-all", action="store_true",
                    help="train/valid 로 라운드(조기 종료)·임계를 정한 뒤 train+valid 전 행(전 가족)으로 같은 라운드 수만큼 다시 학습해 저장 "
                         "(코디네이터 2026-10-09: 최종 모델은 824 가족 전부로). 임계·보고의 valid F1 은 1차 것")
    a = ap.parse_args()
    if a.target:
        if a.table == OUT / "ml_table.parquet":
            a.table = OUT / "ml_table_ds007.parquet"
        if a.min_pos is None:
            a.min_pos = 30
        return main_versioned(a)
    if a.min_pos is None:
        a.min_pos = MIN_POSITIVE

    import xgboost as xgb

    X = pd.read_parquet(a.table)
    meta = json.loads((OUT / f"{a.prefix}ml_codes.json").read_text())
    codes = meta["codes"]
    # 라벨 컬럼은 학습 코드 목록에 없어도 전부 feature 에서 뺀다 — LABEL_EXCLUDE 로
    # 빠진 코드(RI_TOO_FAST 등)의 컬럼이 feature 로 새면 규칙 판정값 금지 위반이다.
    label_cols = set(codes) | set(meta.get("rule_codes", [])) | set(meta.get("threat_codes", []))
    feats = feature_cols(X, sorted(label_cols))
    print(f"표 {X.shape} · feature {len(feats)}개 · 코드 {len(codes)}개")

    tr = X.split == "train"
    va = X.split == "valid"
    te = X.split == "test"
    print(f"train {tr.sum():,} / valid {va.sum():,} / test {te.sum():,}\n")

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    report = []
    for c in codes:
        pos = int(X.loc[tr, c].sum())
        if pos < a.min_pos:
            print(f"  {c:30s} 양성 {pos:>7,} — 건너뜀 (< {a.min_pos})")
            report.append({"code": c, "trained": False, "train_pos": pos})
            continue

        dtr = xgb.DMatrix(X.loc[tr, feats], label=X.loc[tr, c])
        dva = xgb.DMatrix(X.loc[va, feats], label=X.loc[va, c])
        # 양성이 드문 코드가 많아 scale_pos_weight 로 균형을 맞춘다
        spw = max(1.0, (tr.sum() - pos) / max(pos, 1))
        params = {"objective": "binary:logistic", "eval_metric": "aucpr",
                  "max_depth": 6, "eta": 0.1, "subsample": 0.8,
                  "colsample_bytree": 0.8, "scale_pos_weight": spw,
                  "nthread": 8, "seed": 42}
        bst = xgb.train(params, dtr, a.rounds, evals=[(dva, "valid")],
                        early_stopping_rounds=20, verbose_eval=False)
        bst.save_model(str(MODEL_DIR / f"{c}.json"))

        # 임계는 valid 에서 F1 이 가장 큰 값으로 고정한다 (test 는 만지지 않는다)
        pv = bst.predict(xgb.DMatrix(X.loc[va, feats]))
        yv = X.loc[va, c].to_numpy()
        best = (0.0, 0.5)
        for th in np.arange(0.05, 0.96, 0.05):
            pred = pv >= th
            tp = (pred & (yv == 1)).sum()
            if tp == 0:
                continue
            p = tp / pred.sum(); r = tp / (yv == 1).sum()
            f1 = 2 * p * r / (p + r)
            if f1 > best[0]:
                best = (f1, float(th))
        report.append({"code": c, "trained": True, "train_pos": pos,
                       "valid_f1": best[0], "threshold": best[1],
                       "best_iteration": int(bst.best_iteration)})
        print(f"  {c:30s} 양성 {pos:>7,}  valid F1 {best[0]:.3f}  임계 {best[1]:.2f}")

    (OUT / f"{a.prefix}ml_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    (OUT / f"{a.prefix}ml_features.json").write_text(json.dumps(feats, ensure_ascii=False, indent=2))
    print(f"\n모델 {MODEL_DIR} · 보고 {OUT / (a.prefix + 'ml_report.json')}")
    return 0


# ════════════════════════════════════════════════════════════════════
# 위협 엔진 19코드 · 두 버전 (2026-10-01 지시서 §2 (c)) — `--target` 을 주면 이쪽이 돈다
#
#   --target truth  버전 G — 생성기 정답(y_truth__<CODE>)을 배운다
#   --target rule   버전 R — 위협 엔진 판정(y_rule__<CODE>)을 배운다 (위 예전 방식과 같은 뜻)
#
# 두 버전은 같은 표·같은 분할·같은 feature 를 쓴다 — 정답 종류만 다르다. 코드별 feature 는
# `ml_features_percode.json`(문서 docs/datagen/2026-10-01-model-features.md 와 같은 원천)에서 읽고,
# 학습 직전에 금지 검사(`ml_features.check_features`)를 한 번 더 한다.
# ════════════════════════════════════════════════════════════════════
VERSION_OF = {"truth": "G", "rule": "R"}


def safe_name(code: str) -> str:
    """코드 → 파일 이름. `SPOOF_BASE_STATION:FOREIGN` 의 콜론은 Windows 파일 이름에 못 쓴다."""
    return code.replace(":", "__")


def best_threshold(p: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """valid 에서 F1 이 가장 큰 임계 (0.05~0.95, 0.05 간격). 양성이 없으면 (0, 0.5)."""
    best = (0.0, 0.5)
    for th in np.arange(0.05, 0.96, 0.05):
        pred = p >= th
        tp = int((pred & (y == 1)).sum())
        if tp == 0:
            continue
        f1 = 2 * tp / (pred.sum() + (y == 1).sum())
        if f1 > best[0]:
            best = (float(f1), float(round(th, 2)))
    return best


def resolve_params(a, code: str, n_train: int, pos: int) -> dict:
    """코드별 하이퍼파라미터 — CLI 기본값 위에 --params-json 의 코드 항목을 덮는다. spw 는 auto/숫자/cap:N."""
    hp = {"max_depth": a.max_depth, "eta": a.eta, "min_child_weight": a.min_child_weight,
          "subsample": a.subsample, "colsample": a.colsample, "spw": a.spw, "rounds": a.rounds}
    if getattr(a, "_params_override", None) is None:
        a._params_override = (json.loads(a.params_json.read_text(encoding="utf-8")) if getattr(a, "params_json", None) else {})
    hp.update({k: v for k, v in (a._params_override.get(code) or {}).items() if k in hp})
    auto = max(1.0, (n_train - pos) / max(pos, 1))
    s = str(hp["spw"])
    if s == "auto":
        hp["spw"] = auto
    elif s.startswith("cap:"):
        hp["spw"] = min(auto, float(s[4:]))
    else:
        hp["spw"] = float(s)
    hp["spw_auto"] = auto
    return hp


def main_versioned(a) -> int:
    import datetime
    import subprocess
    import xgboost as xgb

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ml_features as MF

    ver = VERSION_OF[a.target]
    out = a.out or (OUT / f"models_{ver}")
    X = pd.read_parquet(a.table)
    cfg = MF.load_config()
    if getattr(a, "no_selection", False):
        cfg = {k: v for k, v in cfg.items() if k != "selection"}
        print("  (selection 무시 — 손 목록으로 학습)")
    tr, va = X.split == "train", X.split == "valid"
    print(f"버전 {ver} (정답 = {'생성기 정답' if ver == 'G' else '위협 엔진 판정'}) · 표 {a.table.name} "
          f"{X.shape} · train {tr.sum():,} / valid {va.sum():,} 행 · "
          f"MMSI {X.loc[tr, 'mmsi'].nunique()} / {X.loc[va, 'mmsi'].nunique()}")
    if not va.any():
        raise SystemExit("valid 행이 없다 — build_ml_table.py --role train 으로 만든 표인지 확인")

    out.mkdir(parents=True, exist_ok=True)
    report = []
    codes = [c for c in cfg["codes"] if f"y_{a.target}__{c}" in X.columns]
    missing = [c for c in cfg["codes"] if c not in codes]
    if missing:
        print(f"  ⚠ 표에 정답 열이 없는 코드 {missing} — 건너뜀 (표를 28코드로 다시 만들 것)")
    for c in codes:
        # feature = 설정의 selection(SHAP 거르기) 이 있으면 그것, 없으면 손 목록. 이상치 경계도 설정에서.
        feats = MF.xgb_features(cfg, c)
        bounds = MF.winsor_bounds(cfg, c)
        # hold 행(그 규칙군을 룰이 판정 보류한 행)은 그 코드의 학습·평가에서 뺀다 — CLAUDE.md 불변 규칙.
        # 행 전체를 버리지 않고 이 코드에서만 뺀다(다른 코드는 그대로 본다).
        # 코디네이터 잠정 결정(2026-10-08, CHANGES §6 — 사용자 확정 필요): 버전 R(룰 판정 학습)만 hold 제외.
        # 버전 G 는 생성기 정답이 hold 와 무관하므로(고장은 재적 내내) 포함한다 — hold 는 "룰이 못 본 행"이지 정답이 없는 행이 아니다.
        hold_col = f"hold_{MF.HOLD_GROUP[c]}" if c in MF.HOLD_GROUP else None
        held = (X[hold_col].astype(bool).to_numpy() if hold_col and hold_col in X.columns and a.target == "rule"
                else np.zeros(len(X), dtype=bool))
        trc, vac = tr.to_numpy() & ~held, va.to_numpy() & ~held
        y = X[f"y_{a.target}__{c}"].astype(int)
        pos, vpos = int(y[trc].sum()), int(y[vac].sum())
        pos_m = X.loc[trc & (y == 1).to_numpy(), "mmsi"].nunique()
        rec = {"code": c, "features": feats, "train_pos": pos, "valid_pos": vpos,
               "train_pos_mmsi": int(pos_m), "winsorize": {f: list(b) for f, b in bounds.items()},
               "hold_group": MF.HOLD_GROUP.get(c), "hold_policy": "exclude" if a.target == "rule" else "include",
               "hold_excluded": {"train": int((tr.to_numpy() & held).sum()), "valid": int((va.to_numpy() & held).sum())}}
        if c in MF.RULE_ONLY:
            rec.update(trained=False, rule_only=True, reason=MF.RULE_ONLY[c])
            print(f"  {c:28s} 양성 {pos:>7,} — 룰 전담 (ML 끔)")
            report.append(rec)
            continue
        if pos < a.min_pos:
            rec.update(trained=False, reason=f"train 양성 {pos}행 < {a.min_pos}")
            print(f"  {c:28s} 양성 {pos:>7,} — 학습 불가 ({rec['reason']})")
            report.append(rec)
            continue

        Xtr = MF.apply_winsor(X.loc[trc, feats], bounds)
        dtr = xgb.DMatrix(Xtr, label=y[trc])
        hp = resolve_params(a, c, int(trc.sum()), pos)
        params = {"objective": "binary:logistic", "eval_metric": "aucpr",
                  "max_depth": hp["max_depth"], "eta": hp["eta"], "min_child_weight": hp["min_child_weight"],
                  "subsample": hp["subsample"], "colsample_bytree": hp["colsample"], "scale_pos_weight": hp["spw"],
                  "nthread": 8, "seed": 42}
        rec["params"] = hp
        if vpos > 0:
            dva = xgb.DMatrix(MF.apply_winsor(X.loc[vac, feats], bounds), label=y[vac])
            bst = xgb.train(params, dtr, hp["rounds"], evals=[(dva, "valid")],
                            early_stopping_rounds=20, verbose_eval=False)
            f1, th = best_threshold(bst.predict(dva), y[vac].to_numpy())
            note = ""
        else:
            # valid 에 양성 배가 없다 — 조기 종료·임계 선택을 못 한다. 고정 라운드·임계 0.5.
            bst = xgb.train(params, dtr, min(hp["rounds"], 100), verbose_eval=False)
            f1, th = None, 0.5
            note = "valid 양성 없음 — 100라운드·임계 0.5 고정"
        best_it = int(getattr(bst, "best_iteration", 0) or 0) if vpos > 0 else None
        # 전 가족 재학습 라운드 = 1차 모델이 실제로 가진 트리 수(조기 종료 지점 + 20). 임계(best_threshold)와 교차검증(cv_eval)이
        # 모두 iteration_range 없이 '트리 전부'로 예측해 정한 값이므로, best_iteration+1 로 줄이면 확률 분포가 달라져 임계가 맞지 않는다
        # (2026-10-09 결함: best_iteration 0 인 쉬운 코드가 1트리 모델이 되어 전 행 양성 — CHANGES §3-5).
        n_round = int(bst.num_boosted_rounds())
        if getattr(a, "refit_all", False):
            allc = (tr.to_numpy() | va.to_numpy()) & ~held
            dall = xgb.DMatrix(MF.apply_winsor(X.loc[allc, feats], bounds), label=y[allc])
            hp_all = dict(hp)
            auto_all = max(1.0, (int(allc.sum()) - int(y[allc].sum())) / max(int(y[allc].sum()), 1))
            s_ = str(hp["spw"]) if isinstance(hp["spw"], str) else None
            params_all = dict(params, scale_pos_weight=(auto_all if a.spw == "auto" else (min(auto_all, float(a.spw[4:])) if str(a.spw).startswith("cap:") else params["scale_pos_weight"])))
            bst = xgb.train(params_all, dall, n_round, verbose_eval=False)
            rec["refit_all"] = {"rows": int(allc.sum()), "pos": int(y[allc].sum()), "rounds": n_round,
                                "mmsi": int(X.loc[allc & (y == 1).to_numpy(), "mmsi"].nunique()), "scale_pos_weight": params_all["scale_pos_weight"]}
        bst.save_model(str(out / f"{safe_name(c)}.json"))
        rec.update(trained=True, valid_f1=f1, threshold=th, note=note,
                   best_iteration=best_it, n_trees=n_round,
                   model_file=f"{safe_name(c)}.json")
        report.append(rec)
        f1s = f"{f1:.3f}" if f1 is not None else "  —  "
        print(f"  {c:28s} 양성 {pos:>7,} ({pos_m}척)  valid F1 {f1s}  임계 {th:.2f}  feature {len(feats)}"
              + (f"  절단 {len(bounds)}" if bounds else "") + (f"  hold 제외 {rec['hold_excluded']}" if held.any() else "")
              + (f"  → 전 가족 재학습 {rec['refit_all']['rows']:,}행/{rec['refit_all']['rounds']}라운드" if rec.get("refit_all") else "")
              + (f"  ⚠ {note}" if note else ""))

    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ""
    tmeta = a.table.with_suffix(".meta.json")
    meta = {"version": ver, "target": a.target, "table": a.table.name,
            "table_meta": json.loads(tmeta.read_text(encoding="utf-8")) if tmeta.exists() else None,
            "created": datetime.datetime.now().isoformat(timespec="seconds"),
            "commit": commit, "min_pos": a.min_pos, "rounds": a.rounds,
            "params_default": {"max_depth": a.max_depth, "eta": a.eta, "min_child_weight": a.min_child_weight,
                               "subsample": a.subsample, "colsample": a.colsample, "spw": a.spw},
            "params_json": str(a.params_json) if a.params_json else None, "no_selection": bool(getattr(a, "no_selection", False)),
            "refit_all": bool(getattr(a, "refit_all", False)),
            "feature_selection": (cfg.get("selection") or {}).get("meta"), "codes": report}
    (out / "report.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
    n_ok = sum(r["trained"] for r in report)
    print(f"\n버전 {ver}: {n_ok}/{len(report)}코드 학습 · 모델 {out} · 보고 {out / 'report.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
