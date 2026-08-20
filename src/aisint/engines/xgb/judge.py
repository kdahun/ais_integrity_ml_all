"""통합 판정 래퍼 — 호출 1번에 전체 판정 (재설계 §6·§9, ML_RATIONALE.md).

관제 프로그램이 보는 유일한 인터페이스. 내부의 모델 9개·캘리브레이션·임계·
등급은 전부 이 뒤에 숨는다 (1단계 구조 — 2단계 단일 모델화 시에도 이
인터페이스는 유지).

  judge = IntegrityJudge.load()
  msg  = judge.judge_messages(rows)         # 행별: 보정 확률·판정·유효 등급
  ship = judge.judge_vessels(rows, msg)     # 선박별: 위험 점수·verdict

신뢰도 등급이 승격의 문지기다: 위험 점수 = Σ 초과율×W(치명도)×C(등급 계수),
C 는 A=1.0 / B=0.3 / C=0.0. 보류(hold) 행의 판정은 그 규칙군 코드에 한해
등급을 B 로 강등한다 — 검증 전 추정이라는 뜻 (§7 채점 통과 전까지).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = ROOT / "output" / "model_a"

TIER_ORDER = {"A": 0, "B": 1, "C": 2}


class IntegrityJudge:
    def __init__(self, models: dict, cfg: dict):
        self.models = models
        self.cfg = cfg
        self.codes = list(cfg["codes"])

    @classmethod
    def load(cls, model_dir: Path = MODEL_DIR) -> "IntegrityJudge":
        cfg = json.loads((model_dir / "judge_config.json").read_text())
        models = {}
        for code in cfg["codes"]:
            m = XGBClassifier()
            m.load_model(model_dir / f"xgb_{code}.json")
            models[code] = m
        return cls(models, cfg)

    # ── 메시지 단위 ────────────────────────────────────────────────
    def judge_messages(self, rows: pd.DataFrame,
                       require_hold: bool = True) -> pd.DataFrame:
        """rows: feature 컬럼 + hold_R1-* 불리언 (+ mmsi 등 메타).

        hold 컬럼은 등급 강등의 재료라 기본 필수다 — 빠지면 보류 행이 A 등급
        그대로 승격에 들어가는 침묵 사고가 나므로 에러를 낸다 (리뷰 0016).
        강등 없이 판정하려면 require_hold=False 를 명시적으로 줄 것.

        반환 — 코드별 3컬럼:
          prob_{code} : 캘리브레이션된 확률 (0~1, 절대값으로 해석 가능)
          over_{code} : Fβ 임계 초과 여부
          tier_{code} : 이 행에서의 유효 등급 (보류 행이면 A→B 강등)
        """
        out = pd.DataFrame(index=rows.index)
        for code, c in self.cfg["codes"].items():
            # 코드별 feature 목록 (ablation 코드는 37개 — 변경기록 0019)
            cols = c.get("feature_cols", self.cfg["feature_cols"])
            F = rows[cols].astype("float32")
            p_raw = self.models[code].predict_proba(F)[:, 1]
            cal = c["calibration"]
            p = np.interp(p_raw, cal["x"], cal["y"])
            out[f"prob_{code}"] = p.astype("float32")
            out[f"over_{code}"] = p >= c["threshold"]

            tier = c["tier"]
            hold_col = f"hold_{c['group']}"
            if hold_col in rows:
                held = rows[hold_col].to_numpy(dtype=bool)
                worse = "B" if TIER_ORDER[tier] < TIER_ORDER["B"] else tier
                out[f"tier_{code}"] = np.where(held, worse, tier)
            elif require_hold:
                raise ValueError(
                    f"{hold_col} 컬럼이 없다 — 보류 강등 없이 판정하려면 "
                    "require_hold=False 를 명시하라")
            else:
                out[f"tier_{code}"] = tier
        return out

    # ── 선박 단위 ─────────────────────────────────────────────────
    def judge_vessels(self, rows: pd.DataFrame, msg: pd.DataFrame) -> pd.DataFrame:
        """rows(mmsi 포함) + judge_messages 결과 → 선박별 위험 점수·verdict.

        위험 점수 = Σ_코드 초과율 × W(치명도) × C(신뢰도 계수).
        C 는 행별 유효 등급 기준 — 보류 행의 초과는 B 계수로 감쇠되어
        승격을 못 일으키고 관찰에만 기여한다.
        """
        cfg = self.cfg
        coef = cfg["tier_coef"]
        v = cfg["verdict"]
        msg = msg.loc[rows.index]        # 행 순서 강제 일치 — 누락 시 KeyError
        g = pd.DataFrame({"mmsi": rows["mmsi"].to_numpy()}, index=rows.index)

        per = g.groupby("mmsi").size().to_frame("n_msgs")
        score = pd.Series(0.0, index=per.index)
        for code, c in cfg["codes"].items():
            over = msg[f"over_{code}"].to_numpy()
            tc = pd.Series(msg[f"tier_{code}"]).map(coef).to_numpy()
            contrib = pd.Series(over * tc, index=rows.index)          # 행별 기여
            rate_w = contrib.groupby(g["mmsi"]).mean() * c["weight"]  # 초과율×W×C
            per[f"rate_{code}"] = pd.Series(over, index=rows.index) \
                .groupby(g["mmsi"]).mean()
            score = score.add(rate_w, fill_value=0.0)
        per["risk_score"] = score

        def verdict(r) -> str:
            if r.n_msgs < v["v_min_msgs"]:
                return "표본부족"
            if r.risk_score >= v["score_promote"]:
                return "위반"
            if r.risk_score >= v["score_observe"] or \
               any(getattr(r, f"rate_{c}") > 0 for c in cfg["codes"]):
                return "관찰"
            return "정상"

        per["verdict"] = [verdict(r) for r in per.itertuples()]
        return per.reset_index()
