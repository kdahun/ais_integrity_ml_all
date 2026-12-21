#!/usr/bin/env python3
"""룰·XGBoost·kNN 을 두 버전(G 생성기 정답 / R 룰 판정)으로 평가표에서 채점한다 (지시서 §2 (e)).

    ./venv/Scripts/python.exe scripts/datagen/compare_models.py
    # 기본: 평가표 output/datagen/ml_table_ds008.parquet → output/datagen/model_compare.json

채점 기준은 두 버전 모두 <b>생성기 정답</b>(`y_truth__<CODE>`)이다. 메시지 단위·수신 행 기준
(평가표의 행 = 수신소 1 의 VDM 1건). 룰 행은 두 버전에 같은 값으로 들어간다 — 룰은 학습하지
않으므로 버전과 무관하다(같은 평가 행에서 같은 정답으로 채점해 셋이 같은 시험지를 본다).

정확도(accuracy)는 참고용이다 — 위반 행이 드물어 "전부 정상" 이라고만 해도 99% 가 넘는다.
비교는 F1 로 한다(사용자 결정 2026-09-30 "라벨별 F1 ≥ 85%").

추가로 낸다
  fidelity  버전 R 모델이 룰 판정을 얼마나 잘 따라 하나 — 예측 vs `y_rule__`(룰 판정)의 F1·일치율
  known_bad 생성기 알려진 라벨 결함(순간이동 끝 Msg 5 의 묵은 SPOOF_TELEPORT) 행을 뺀 SPOOF_TELEPORT 점수
            (참고 — 본 점수는 정답지 그대로)
  all_ships (2026-10-08 A2, `--eval-groups`) 평가표에 학습쪽 항적 가족(grp=A)까지 들어 있을 때, 정식 채점은 평가 무리
            (B+F)만으로 하고 <b>같은 예측</b>을 전체 배로 다시 집계한 값을 나란히 둔다 — 둘의 차이가 "외운 몫"이다.
            둘째 집계는 조정에 쓰지 않는다(코디네이터 조건 ③ — 같은 예측의 다른 집계라 ds_011 1회 규칙의 예외가 아니다).
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import ml_features as MF  # noqa: E402
import train_knn  # noqa: E402
import post_validate as PV  # noqa: E402

OUT = ROOT / "output" / "datagen"
VERSIONS = {"G": "truth", "R": "rule"}
# 학습 양성 배가 구조적 상한이라 ML 결과를 정식으로 치지 않는 코드(코디네이터 2026-10-09 저녁) — 값은 남기고 평균·90 이상 집계에서 뺀다
STRUCTURAL_UNTRAINED = {"SPOOF_BASE_STATION": "학습 불가(구조적) — 학습 벌의 정식 국 사칭 대상이 1곳(배 1척, 화이트리스트 3국)이라 ML 은 외운 것. 룰(100)만 정식"}
from aisint.paths import generator_out  # noqa: E402
GEN_OUT = generator_out()          # .env.local AISINT_GENERATOR_OUT, 없으면 형제 저장소 out/


def metrics(pred: np.ndarray, act: np.ndarray) -> dict:
    pred, act = pred.astype(bool), act.astype(bool)
    tp = int((pred & act).sum()); fp = int((pred & ~act).sum())
    fn = int((~pred & act).sum()); tn = int((~pred & ~act).sum())
    n = tp + fp + fn + tn
    return {"n_true": int(act.sum()), "n_pred": int(pred.sum()),
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "accuracy": (tp + tn) / n if n else None,
            "precision": tp / (tp + fp) if (tp + fp) else None,
            "recall": tp / (tp + fn) if (tp + fn) else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else None}


def predict_xgb(models: Path, E: pd.DataFrame, probs: dict | None = None, pv_stats: dict | None = None) -> tuple[dict, dict]:
    """코드별 XGBoost 예측(0/1). 반환: ({code: pred 또는 None}, {code: 학습 정보}).

    probs (선택, 2026-10-08 predict_ml 용) — dict 를 주면 코드별 확률 배열을 채워 준다.
    반환값·판정식은 그대로다(채점 결과 불변)."""
    import xgboost as xgb
    rep = json.loads((models / "report.json").read_text(encoding="utf-8"))
    preds, info = {}, {}
    for r in rep["codes"]:
        c = r["code"]
        info[c] = r
        if not r.get("trained"):
            preds[c] = None
            continue
        feats = MF.check_features(r["features"], f"xgb {c}")
        bst = xgb.Booster()
        bst.load_model(str(models / r["model_file"]))
        # 학습 때 쓴 이상치 절단 경계를 예측에도 똑같이(report.json 에 기록된 값)
        bounds = {f: (float(lo), float(hi)) for f, (lo, hi) in (r.get("winsorize") or {}).items()}
        p = bst.predict(xgb.DMatrix(MF.apply_winsor(E[feats], bounds)))
        preds[c] = p >= r["threshold"]
        if probs is not None:
            probs[c] = p
    PV.apply(preds, E, pv_stats, "xgb:")   # 표준 규격 기반 판정 사후 검증 (2026-11-21, post_validate.py)
    return preds, info


def predict_knn(home: Path, E: pd.DataFrame, detail: dict | None = None, pv_stats: dict | None = None) -> tuple[dict, dict, float]:
    """kNN 판정(0/1)·학습 정보·Unknown 비율. detail (선택) 에 엔진 judge 표(p_·is_unknown)를 담아 준다."""
    eng = train_knn.load_engine(home)
    out = train_knn.judge(eng, E)
    if detail is not None:
        detail["judge"] = out
        detail["engine"] = eng
    preds, info = {}, {}
    for c in eng.label_cols:
        t = eng.thresholds.get(c, {})
        info[c] = t
        preds[c] = out[c].to_numpy() == 1 if t.get("trained", True) else None
    PV.apply(preds, E, pv_stats, "knn:")   # 표준 규격 기반 판정 사후 검증 (2026-11-21, post_validate.py)
    return preds, info, float(out["is_unknown"].mean())


def degenerate_check(preds: dict, info: dict, n_rows: int, label: str, allow: bool = False) -> list[str]:
    """XGB 결함 검사(2026-10-09 A2 (c)-7, 어제 1회차 결함) — 학습된 코드의 예측이 전 행 양성 또는 전 행 음성이면 멈춘다.
    (전 행 양성 = 재학습 트리 수 결함과 같은 증상. '모든 행이 같은 판정'은 모델이 깨진 것.)"""
    bad = []
    for c, p in preds.items():
        if p is None or not info.get(c, {}).get("trained"):
            continue
        n = int(np.asarray(p).sum())
        if n in (0, n_rows):
            bad.append(f"{c}: 예측 {n}/{n_rows} ({'전 행 양성' if n else '전 행 음성'})")
    if bad:
        msg = f"✗ {label} 결함 검사 — 코드마다 n_pred ∈ {{0, 전체}} 인 코드 {len(bad)}개:\n  " + "\n  ".join(bad)
        if allow:
            print(msg + "\n  (--allow-degenerate 로 계속)")
        else:
            raise SystemExit(msg + "\n  모델을 확인할 것(채점 원장에는 기록하지 않았다). 의도된 결과면 --allow-degenerate.")
    return bad


def kind_rows(E: pd.DataFrame, codes: list[str], preds_by: dict, sel: np.ndarray) -> list[dict]:
    """속성(kind)별 F1 — 참고 표 (2026-10-09 A2 §0 둘째). 정답 kind = truth_<속성>, 판정 kind = 룰의 rule_<속성>.
    XGB·kNN 은 코드만 예측하므로 kind 는 룰의 속성을 빌린다(양성 행 ∧ rule_<속성>==kind). REPORT_RATE_SLOW 의 ENV_LOSS·UNKNOWN 은
    위반이 아니라 kind 열끼리만(score_threat.score_frame 과 같은 규칙). preds_by: {(version, model): {code: pred}} — 룰은 ("-", "rule")."""
    from aisint.engines.threat.rules import ATTR_OF_CODE
    rows = []

    def norm(col):
        return E[col].astype("string").fillna("").astype(str).str.replace(r"\.0$", "", regex=True).to_numpy()

    for c in codes:
        attrs = ATTR_OF_CODE.get(c, ())
        if not attrs:
            continue
        act = (E[f"y_truth__{c}"].to_numpy() > 0)
        for attr in attrs:
            if f"truth_{attr}" not in E.columns or f"rule_{attr}" not in E.columns:
                continue
            ta, ra = norm(f"truth_{attr}"), norm(f"rule_{attr}")
            kinds = sorted((set(ta[sel]) | set(ra[sel])) - {""})
            for (ver, model), preds in preds_by.items():
                p = preds.get(c)
                if p is None:
                    continue
                p = np.asarray(p, bool)
                for kd in kinds:
                    nonviol = (c == "REPORT_RATE_SLOW" and kd not in ("CONFIRMED", "TX_WEAK"))
                    pk, ak = ((ra == kd), (ta == kd)) if nonviol else (((ra == kd) & p), ((ta == kd) & act))
                    m = metrics(pk[sel], ak[sel])
                    rows.append({"version": ver, "model": model, "code": c, "attr": attr, "kind": kd,
                                 "nonviolation": nonviol, "pos_ships": int(E.loc[sel & ak, "mmsi"].nunique()), **m})
    return rows


def known_bad_mask(E: pd.DataFrame, run: str) -> np.ndarray | None:
    """생성기 known_bad_labels.json 의 행(수신분)을 평가표에서 찾는다 — (mmsi, vsi_time ±1 s, msg_type)."""
    f = GEN_OUT / f"{run}.known_bad_labels.json"
    if not f.exists():
        return None
    rows = [r for r in json.loads(f.read_text(encoding="utf-8")).get("rows", []) if r.get("received")]
    m = np.zeros(len(E), bool)
    for r in rows:
        t = pd.Timestamp(r["vsi_time"]).tz_convert(None) + pd.Timedelta(hours=9)   # UTC → KST
        hit = ((E.mmsi == r["mmsi"]) & (E.msg_type == r["msg_type"])
               & ((E.vsi_time - t).abs() <= pd.Timedelta(seconds=1)))
        m |= hit.to_numpy()
    return m


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--eval-table", type=Path, default=OUT / "ml_table_ds008.parquet")
    ap.add_argument("--train-table", type=Path, default=OUT / "ml_table_ds007.parquet",
                    help="메타(학습 구간)만 읽는다")
    ap.add_argument("--models", default=str(OUT / "models_{v}"), help="XGBoost 모델 폴더 ({v}=G|R)")
    ap.add_argument("--homes", default="datagen_{v}", help="kNN 홈 이름 ({v}=G|R)")
    ap.add_argument("--known-bad-run", default=None,
                    help="생성기 알려진 라벨 결함 목록의 벌 이름 (기본: 평가표 meta 의 truth, 없으면 건너뜀)")
    ap.add_argument("--eval-groups", default=None,
                    help="정식 채점에 쓸 배 무리(grp 열, 예 B,F,S). 기본: 표에 A(학습쪽 가족)가 섞여 있으면 B,F,S(S = 정식 국, 양쪽). "
                         "주면 전체 배 집계(all_ships)를 나란히 낸다")
    ap.add_argument("--out", type=Path, default=OUT / "model_compare.json")
    ap.add_argument("--note", default=None, help="채점 원장(eval_scoring_log.jsonl)에 남길 사유 — 재채점일 때 반드시 적는다")
    ap.add_argument("--allow-degenerate", action="store_true", help="XGB/kNN 결함 검사(전 행 양성/음성)에 걸려도 계속")
    a = ap.parse_args()

    E_full = pd.read_parquet(a.eval_table)
    em0 = (lambda m: json.loads(m.read_text(encoding="utf-8")) if m.exists() else {})(a.eval_table.with_suffix(".meta.json"))
    if a.known_bad_run is None:
        a.known_bad_run = em0.get("truth") or "ds_008"
    # 정식 평가 무리 — 표에 grp 열이 있고 평가 무리 밖(A = 학습쪽 가족)이 섞여 있으면 B+F(+S 정식 국, 2026-10-28 A4 ②) 만 정식(2026-10-08 A2 조건 ③)
    eval_groups = None
    if "grp" in E_full.columns:
        present = set(E_full.grp.unique())
        if a.eval_groups:
            eval_groups = set(a.eval_groups.split(","))
        elif present - {"B", "F", "S"}:
            eval_groups = {"B", "F", "S"} & present
    PRIMARY = E_full.grp.isin(eval_groups).to_numpy() if eval_groups else np.ones(len(E_full), dtype=bool)
    B_ONLY = (E_full.grp == "B").to_numpy() if ("grp" in E_full.columns and (E_full.grp == "F").any()) else None
    E = E_full                     # 예측은 전체 행에 한 번 — 채점만 PRIMARY(정식)·전체(참고)로 두 번 집계
    cfg = MF.load_config()
    codes = [c for c in cfg["codes"] if f"y_truth__{c}" in E.columns and f"y_rule__{c}" in E.columns]
    print(f"평가표 {a.eval_table.name} {E.shape} · 채점 기준 = 생성기 정답(y_truth__) · 코드 {len(codes)}")
    if len(codes) < len(cfg["codes"]):
        print(f"  ⚠ 표에 없는 코드 {[c for c in cfg['codes'] if c not in codes]} — 채점에서 뺀다")

    # hold 행(룰이 그 규칙군을 판정 보류) 은 그 코드의 채점에서 뺀다 — CLAUDE.md 불변 규칙. 룰·XGB·kNN 모두 같은 행.
    def keep_mask(c: str) -> np.ndarray:
        hc = f"hold_{MF.HOLD_GROUP[c]}" if c in MF.HOLD_GROUP else None
        if hc and hc in E.columns:
            return ~E[hc].astype(bool).to_numpy()
        return np.ones(len(E), dtype=bool)
    KEEP = {c: keep_mask(c) for c in codes}

    rows, fidelity, versions_meta = [], [], {}
    # 알려진 라벨 결함(순간이동 복귀 뒤 Msg 5 의 묵은 SPOOF_TELEPORT 라벨)은 15코드에서 SPOOF_POSITION_JUMP 로 옮겨졌다(별칭) — 그 코드로 참고 점수
    KB_CODE = "SPOOF_POSITION_JUMP" if "y_truth__SPOOF_POSITION_JUMP" in E.columns else "SPOOF_TELEPORT"
    tele = {}                       # (model, version) → KB_CODE 예측 — 알려진 결함 참고 점수에 재사용
    # 룰 채점은 hold 제외가 기본(primary), hold 포함 값은 `hold_included` 에 나란히(코디네이터 잠정 2026-10-08 — CHANGES §6)
    def both(pred: np.ndarray, act: np.ndarray, c: str, primary: str, sel: np.ndarray = PRIMARY) -> dict:
        km = KEEP[c] & sel
        excl = metrics(pred[km], act[km])
        incl = metrics(pred[sel], act[sel])
        main, other = (excl, incl) if primary == "exclude" else (incl, excl)
        key = "hold_included" if primary == "exclude" else "hold_excluded"
        out = {**main, "hold_policy": primary, "n_hold": int((~KEEP[c] & sel).sum()), key: other if (~KEEP[c] & sel).any() else None}
        if eval_groups is not None:
            # 같은 예측을 전체 배(학습쪽 가족 포함)로 집계 — 참고(외운 몫), 조정에 쓰지 않는다
            a_all = np.ones(len(pred), dtype=bool)
            km_all = KEEP[c]
            m_all = metrics(pred[km_all], act[km_all]) if primary == "exclude" else metrics(pred, act)
            out["all_ships"] = {k: m_all[k] for k in ("n_true", "n_pred", "tp", "fp", "fn", "precision", "recall", "f1")}
        if B_ONLY is not None:
            # 가짜 주체 배(F = 그 벌 고유 주체: 사칭 송신기·가짜 국·정적 정보 사칭 배) 제외 — 평가 가족 B 만(코디네이터 2026-10-09 저녁 ③, 참고 열)
            kb = km & B_ONLY
            m_b = metrics(pred[kb], act[kb])
            out["b_only"] = {k: m_b[k] for k in ("n_true", "n_pred", "tp", "fp", "fn", "precision", "recall", "f1")}
        return out
    rule_rows = {c: both(E[f"y_rule__{c}"].to_numpy(), E[f"y_truth__{c}"].to_numpy(), c, "exclude") for c in codes}
    preds_by: dict = {("-", "rule"): {c: E[f"y_rule__{c}"].to_numpy() > 0 for c in codes}}
    for v, target in VERSIONS.items():
        models = Path(a.models.format(v=v))
        home = train_knn.home_dir(a.homes.format(v=v))
        vm = {"target": target, "models": str(models.relative_to(ROOT)) if models.is_relative_to(ROOT)
              else str(models), "home": home.name}
        xp, xi = (predict_xgb(models, E) if (models / "report.json").exists() else ({}, {}))
        if not xi:
            vm["xgb_missing"] = True
        else:
            # 결함 검사(채점 직후·원장 기록 전): 코드마다 n_pred ∈ {0, 전체} 이면 멈춘다 — 어제 1회차 XGB 결함(전 행 양성)의 재발 방지
            vm["degenerate_xgb"] = degenerate_check(xp, xi, len(E), f"버전 {v} XGB", a.allow_degenerate)
        if (home / "artifacts" / "reference.joblib").exists():
            kp, ki, unk = predict_knn(home, E)
            vm["knn_unknown_rate"] = unk
            vm["degenerate_knn"] = degenerate_check(kp, {c: {"trained": t.get("trained", True)} for c, t in ki.items()},
                                                    len(E), f"버전 {v} kNN", a.allow_degenerate)
            vm["knn_code_gate"] = bool((train_knn.load_engine(home).gate or {}).get("per_code"))
        else:
            kp, ki = {}, {}
            vm["knn_missing"] = True
        versions_meta[v] = vm
        preds_by[(v, "xgb")] = xp
        preds_by[(v, "knn")] = kp
        for model, preds in (("xgb", xp), ("knn", kp)):
            if preds.get(KB_CODE) is not None:
                tele[(model, v)] = preds[KB_CODE]
        for c in codes:
            km = KEEP[c] & PRIMARY
            act_all = E[f"y_truth__{c}"].to_numpy()
            act = act_all[km]
            rows.append({"version": v, "model": "rule", "code": c, "trained": True,
                         **rule_rows[c]})
            for model, preds, info in (("xgb", xp, xi), ("knn", kp, ki)):
                p = preds.get(c)
                base = {"version": v, "model": model, "code": c}
                if c not in info:
                    rows.append({**base, "trained": False, "reason": "모델 없음(학습 전)",
                                 **{k: None for k in metrics(np.zeros(1), np.zeros(1))}})
                    continue
                if p is None:
                    # 룰 전담(MF.RULE_ONLY, 사용자 결정 2026-10-30) — ML 은 학습·판정하지 않는다. 화면은 "룰 전담"으로, 평균에서 뺀다.
                    ro = {"rule_only": True} if (c in MF.RULE_ONLY or info[c].get("rule_only")) else {}
                    rows.append({**base, "trained": False, **ro,
                                 "reason": info[c].get("reason", "학습 불가"),
                                 "n_true": int(act.sum()), **{k: None for k in (
                                     "n_pred", "tp", "fp", "fn", "tn", "accuracy",
                                     "precision", "recall", "f1")}})
                    continue
                # 버전 G 는 hold 포함이 기본, 버전 R 은 hold 제외가 기본 — 다른 쪽 값을 나란히 둔다
                rec = {**base, "trained": True, **both(np.asarray(p), act_all, c, "exclude" if v == "R" else "include")}
                if c in STRUCTURAL_UNTRAINED:
                    # 코디네이터 2026-10-09 저녁: 학습 양성 배가 구조적 상한(정식 국 1곳 = 배 1척)이라 ML 은 '학습 불가(구조적)' —
                    # 값은 참고('외운 것')로 남기되 평균·90 이상 집계에서 뺀다. 룰만 정식.
                    rec.update(structural_untrained=True, structural_note=STRUCTURAL_UNTRAINED[c])
                rows.append(rec)
                if v == "R":
                    fm = metrics(np.asarray(p)[km], E[f"y_rule__{c}"].to_numpy()[km])
                    fidelity.append({"version": v, "model": model, "code": c,
                                     "f1_vs_rule": fm["f1"],
                                     "agree_rate": (fm["tp"] + fm["tn"]) / int(km.sum()) if km.any() else None,
                                     "n_rule": fm["n_true"], "n_pred": fm["n_pred"]})

    # 알려진 라벨 결함을 뺀 SPOOF_TELEPORT (참고)
    known_bad = None
    kb = known_bad_mask(E, a.known_bad_run)
    if kb is not None:
        keep = ~kb & PRIMARY
        c = KB_CODE
        act = E.loc[keep, f"y_truth__{c}"].to_numpy()
        kbr = {"run": a.known_bad_run, "rows_in_eval": int(kb.sum()), "code": c, "scores": []}
        kbr["scores"].append({"model": "rule", "version": "-",
                              **metrics(E.loc[keep, f"y_rule__{c}"].to_numpy(), act)})
        for (model, v), p in sorted(tele.items(), key=lambda x: (x[0][1], x[0][0])):
            kbr["scores"].append({"model": model, "version": v, **metrics(p[keep], act)})
        known_bad = kbr

    def tmeta(p: Path):
        m = p.with_suffix(".meta.json")
        return json.loads(m.read_text(encoding="utf-8")) if m.exists() else None

    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                                    cwd=ROOT, capture_output=True, text=True).stdout.strip())
    except OSError:
        commit, dirty = "", None
    tm, em = tmeta(a.train_table), tmeta(a.eval_table)
    doc = {
        "meta": {
            "created": datetime.datetime.now().isoformat(timespec="seconds"),
            "commit": commit, "dirty": dirty,
            "train": {"table": a.train_table.name,
                      "since": tm and tm.get("since"), "until": tm and tm.get("until"),
                      "truth": tm and tm.get("truth"), "groups": tm and tm.get("groups_kept")},
            "eval": {"table": a.eval_table.name, "rows": int(PRIMARY.sum()), "rows_in_table": int(len(E)),
                     "since": em and em.get("since"), "until": em and em.get("until"),
                     "truth": em and em.get("truth"), "groups": sorted(eval_groups) if eval_groups else (em and em.get("groups_kept")),
                     "groups_in_table": sorted(set(E_full.grp.unique())) if "grp" in E_full.columns else None,
                     "ships": int(E_full.loc[PRIMARY, "mmsi"].nunique()), "ships_in_table": int(E_full.mmsi.nunique()),
                     "group_unit": em and em.get("group_unit"), "group_eval_share": em and em.get("group_eval_share"),
                     "positives_ships_primary": {c: int(E_full.loc[PRIMARY & (E_full[f"y_truth__{c}"] > 0), "mmsi"].nunique()) for c in codes},
                     "all_ships_note": ("정식 = 평가 무리(" + "+".join(sorted(eval_groups)) + ") · all_ships = 같은 예측을 전체 배로 집계(학습쪽 가족 포함, 참고)") if eval_groups else None},
            "train_ships": tm and tm.get("ships_by_split"),
            "criterion": "생성기 정답(y_truth__) · 메시지 단위 · 수신소 1 VDM 행 · 룰베이스 코드는 hold 행 제외",
            "codes": codes, "threat_codes": [c for c in codes if c in cfg.get("threat_codes", codes)],
            "rule_codes": [c for c in codes if c in cfg.get("rule_codes", [])],
            "hold_excluded": {c: int((~KEEP[c]).sum()) for c in codes if (~KEEP[c]).any()},
            "hold_policy": "룰·버전 R = hold 제외(primary) · 버전 G = hold 포함(primary); 다른 쪽 값은 행의 hold_included/hold_excluded",
            "feature_selection": (cfg.get("selection") or {}).get("meta"),
            "accuracy_note": "정확도는 참고용 — 위반 행이 드물어 늘 높다. 비교는 F1 로.",
            "versions": versions_meta,
        },
        "rows": rows, "fidelity": fidelity, "known_bad": known_bad,
        # 속성(kind)별 F1 — 참고 표(정식은 코드별). 정식 무리(PRIMARY)에서 집계
        "kind_rows": kind_rows(E, codes, preds_by, PRIMARY),
    }
    # 시험지 채점 횟수 — 평가 벌마다 append-only 원장(ds_011 은 한 번만 채점한다는 규칙의 증거, 2026-10-08 A2 §0)
    log = OUT / "eval_scoring_log.jsonl"
    truth_name = (em and em.get("truth")) or a.eval_table.stem
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"created": doc["meta"]["created"], "eval_truth": truth_name, "eval_table": a.eval_table.name,
                             "train_table": a.train_table.name, "commit": commit, "out": a.out.name,
                             **({"note": a.note} if a.note else {})}, ensure_ascii=False) + "\n")
    n_scored = sum(1 for line in log.read_text(encoding="utf-8").splitlines() if line.strip()
                   and json.loads(line).get("eval_truth") == truth_name)
    doc["meta"]["eval_scorings"] = {"eval_truth": truth_name, "count": n_scored, "log": log.name}
    a.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")

    def pct(x):
        return f"{x * 100:5.1f}" if x is not None else "    —"
    print(f"\n{'코드':28s} {'정답':>7s} │ {'룰 F1':>6s} │ {'G xgb':>6s} {'G knn':>6s} │ {'R xgb':>6s} {'R knn':>6s}")
    by = {(r["version"], r["model"], r["code"]): r for r in rows}
    doc["meta"]["structural_untrained"] = {c: n for c, n in STRUCTURAL_UNTRAINED.items() if c in codes and c not in MF.RULE_ONLY}
    doc["meta"]["rule_only"] = {c: n for c, n in MF.RULE_ONLY.items() if c in codes}
    avg = {}
    for key in (("-", "rule"), ("G", "xgb"), ("G", "knn"), ("R", "xgb"), ("R", "knn")):
        vals = [(rule_rows[c] if key[1] == "rule" else by[(key[0], key[1], c)]) for c in codes]
        vals = [r["f1"] for r in vals if r.get("f1") is not None and r.get("trained", True) and not (key[1] != "rule" and r.get("structural_untrained"))]
        avg[f"{key[0]}_{key[1]}" if key[0] != "-" else "rule"] = {"mean_f1": float(np.mean(vals)) if vals else None, "n": len(vals), "n_ge90": int(sum(1 for x in vals if x >= 0.9))}
    doc["meta"]["averages"] = avg
    a.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in codes:
        extra = ""
        if eval_groups is not None:
            aa = lambda r: pct((r.get("all_ships") or {}).get("f1"))
            extra = f"   전체배 {aa(rule_rows[c])}/{aa(by[('G', 'xgb', c)])}/{aa(by[('G', 'knn', c)])}/{aa(by[('R', 'xgb', c)])}/{aa(by[('R', 'knn', c)])}"
        print(f"{c:28s} {rule_rows[c]['n_true']:>7,} │ {pct(rule_rows[c]['f1']):>6s} │ "
              f"{pct(by[('G', 'xgb', c)]['f1']):>6s} {pct(by[('G', 'knn', c)]['f1']):>6s} │ "
              f"{pct(by[('R', 'xgb', c)]['f1']):>6s} {pct(by[('R', 'knn', c)]['f1']):>6s}{extra}")
    print("평균 F1(학습 불가·구조적 제외) · 90 이상 수: " + " · ".join(f"{k} {pct(v['mean_f1'])} ({v['n_ge90']}/{v['n']})" for k, v in avg.items()))
    if B_ONLY is not None:
        print(f"가짜 주체 배(F) 제외 집계(b_only, 참고) = 평가 가족 B 만 {int((PRIMARY & B_ONLY).sum()):,}행")
    if eval_groups is not None:
        print(f"\n정식 채점 = 평가 무리 {sorted(eval_groups)} {int(PRIMARY.sum()):,}행 · 전체배 = 같은 예측을 표 전체 {len(E):,}행으로 집계(참고, 룰/Gx/Gk/Rx/Rk)")
    if fidelity:
        print("\n버전 R — 룰 판정 따라 하기 (예측 vs 룰 판정 F1)")
        for f in fidelity:
            if f["n_rule"]:
                print(f"  {f['model']:4s} {f['code']:28s} 룰 {f['n_rule']:>7,} 예측 {f['n_pred']:>7,} "
                      f"F1 {pct(f['f1_vs_rule'])}")
    if doc["kind_rows"]:
        print("\n속성(kind)별 F1 — 참고 (룰 / G xgb / G knn / R xgb / R knn)")
        kb = {}
        for r in doc["kind_rows"]:
            kb.setdefault((r["code"], r["attr"], r["kind"]), {})[(r["version"], r["model"])] = r
        for (c, at, kd), d in kb.items():
            first = next(iter(d.values()))

            def g(k):
                return pct(d[k]["f1"]) if k in d else "    —"
            print(f"  {c:26s} {at + '=' + kd:34s} 정답 {first['n_true']:>7,} │ {g(('-', 'rule'))} │ {g(('G', 'xgb'))} {g(('G', 'knn'))} │ {g(('R', 'xgb'))} {g(('R', 'knn'))}"
                  + ("  (위반 아님 — kind 열끼리)" if first["nonviolation"] else ""))
    if known_bad:
        print(f"\n알려진 라벨 결함 {known_bad['rows_in_eval']}행 뺀 SPOOF_TELEPORT (참고)")
        for s in known_bad["scores"]:
            print(f"  {s['model']:4s} {s['version']} F1 {pct(s['f1'])} (정답 {s['n_true']})")
    print(f"\n저장 {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
