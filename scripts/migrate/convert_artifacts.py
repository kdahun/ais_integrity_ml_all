#!/usr/bin/env python3
"""피클 산출물의 클래스 경로를 통합본 이름으로 갈아끼운다 (1회성).

    ./venv/bin/python scripts/migrate/convert_artifacts.py

## 왜 필요한가

`artifacts/*.joblib` 은 피클이라 **클래스가 어느 모듈에 살았는지가 파일
안에 문자열로 박혀 있다.** v8 을 학습할 당시 전처리기는
`loop.preprocess.Preprocessor` 였는데 통합본에서는
`aisint.core.preprocess.Preprocessor` 이므로, 그대로 두면 로딩이
`ModuleNotFoundError: No module named 'loop'` 로 죽는다.

이건 골든 테스트가 실제로 잡아낸 결함이다 — 이관 직후 첫 검사에서 걸렸다.

## 왜 런타임 호환 껍데기 대신 변환인가

`sys.modules["loop"]` 별칭을 심어두면 당장은 돌아간다. 하지만 그건 통합본
안에 옛 이름이 영원히 남는다는 뜻이고, 나중에 이 산출물이 어디서 왔는지
모르는 사람이 보면 이해할 수 없는 껍데기가 된다. 한 번 변환해서 산출물을
통합본 고유 형식으로 만들면 그런 부채가 남지 않는다.

별칭은 이 스크립트 안에서만, 읽는 순간에만 산다.

## 안전성

원본은 `동결본에 그대로 있다` — 이 스크립트는 통합본의 사본만 고친다.
변환이 잘못돼도 `--with-data` 로 다시 복사하면 원상복구된다. 변환 결과가
맞는지는 골든 테스트(`tests/golden/golden_check.py`)가 판정한다.
"""
from __future__ import annotations

import shutil
import sys
import types
from pathlib import Path

import joblib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

TARGETS = ["reference.joblib", "percode.joblib"]

# 피클 안에 실제로 박혀 있던 옛 모듈 이름 → 통합본에서의 위치.
# 파일 바이트를 훑어 확인한 결과 `loop.preprocess` 하나뿐이었다.
ALIASES = {"loop.preprocess": "aisint.core.preprocess"}


def install_aliases() -> None:
    """옛 이름으로 저장된 클래스를 찾을 수 있게 sys.modules 에 별칭을 심는다."""
    import importlib

    pkg = types.ModuleType("loop")
    pkg.__path__ = []                      # 패키지로 취급되게
    sys.modules.setdefault("loop", pkg)
    for old, new in ALIASES.items():
        mod = importlib.import_module(new)
        sys.modules[old] = mod
        setattr(pkg, old.split(".", 1)[1], mod)


def main() -> None:
    install_aliases()
    art = ROOT / "artifacts"
    if not art.exists():
        raise SystemExit(
            f"artifacts/ 가 없다: {art}\n"
            "먼저: python scripts/migrate/migrate_from_legacy.py --with-data")

    for name in TARGETS:
        path = art / name
        if not path.exists():
            print(f"  · {name} — 없음, 건너뜀")
            continue

        backup = path.with_suffix(path.suffix + ".legacy")
        if not backup.exists():
            shutil.copy2(path, backup)     # 첫 변환 때만 원본 사본을 남긴다

        obj = joblib.load(backup)          # 항상 원본에서 읽는다 (재실행 안전)
        joblib.dump(obj, path)

        before, after = backup.stat().st_size, path.stat().st_size
        print(f"  · {name}  {before/1e6:.1f}MB → {after/1e6:.1f}MB")

    # 변환이 끝났으면 옛 이름 없이도 읽혀야 한다. 별칭을 걷어내고 확인한다.
    for old in list(ALIASES) + ["loop"]:
        sys.modules.pop(old, None)
    for name in TARGETS:
        path = art / name
        if path.exists():
            joblib.load(path)
            print(f"  ✓ {name} — 별칭 없이 로딩 확인")

    print("\n완료. 이어서 골든 테스트로 판정이 같은지 확인할 것:")
    print("  ./venv/bin/python tests/golden/golden_check.py")


if __name__ == "__main__":
    main()
