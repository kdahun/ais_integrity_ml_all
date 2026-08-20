#!/usr/bin/env python3
"""골든 테스트 — 이사가 v8 판정을 바꾸지 않았는지 검사한다.

    ./venv/bin/python tests/golden/golden_check.py

동결본과 통합본에서 각각 `probe.py` 를 **그 저장소의 venv 로** 돌린 뒤
지문을 비교한다. 두 벌의 코드를 한 프로세스에 같이 import 할 수 없으므로
(패키지 이름이 다르고 sys.path 가 충돌한다) subprocess 로 분리했다.

이게 왜 성립하나 — 기존 세 저장소를 **동결**해 두었기 때문이다. 삭제했다면
비교 기준선이 사라져 이 검사 자체가 불가능하다.

이 검사는 **채점이 아니다.** test 원장(output/knn/test_eval_log.jsonl)에
아무것도 쓰지 않는다. 판정 출력만 대조하므로 재채점 금지 규율과 충돌하지
않는다.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LEGACY = Path("~/dev/ais_integrity_loop").expanduser()
PROBE = Path(__file__).resolve().parent / "probe.py"

# 비교에서 제외 — 저장소마다 당연히 다른 값들.
IGNORE = {"flavor", "repo"}


def run_probe(python: Path, repo: Path, flavor: str, out: Path) -> dict:
    cmd = [str(python), str(PROBE), "--repo", str(repo),
           "--flavor", flavor, "--out", str(out)]
    print(f"$ {' '.join(cmd)}")
    r = subprocess.run(cmd, capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    if r.returncode != 0:
        sys.stderr.write(r.stderr)
        raise SystemExit(f"프로브 실패 ({flavor}) — 위 오류를 먼저 해결할 것")
    return json.loads(out.read_text())


def main() -> None:
    legacy_py = LEGACY / "venv/bin/python"
    unified_py = REPO / "venv/bin/python"
    for p, what in ((legacy_py, "동결본"), (unified_py, "통합본")):
        if not p.exists():
            raise SystemExit(f"{what} venv 가 없다: {p}")

    with tempfile.TemporaryDirectory() as td:
        a = run_probe(legacy_py, LEGACY, "legacy", Path(td) / "legacy.json")
        b = run_probe(unified_py, REPO, "unified", Path(td) / "unified.json")

    keys = sorted((set(a) | set(b)) - IGNORE)
    diffs = [(k, a.get(k), b.get(k)) for k in keys if a.get(k) != b.get(k)]

    print("\n" + "─" * 62)
    if not diffs:
        print("✅ 통과 — 동결본과 통합본의 v8 판정이 완전히 같다.")
        print(f"   sha256 {a['sha256']}")
        print(f"   {a['n_rows']:,}행 · 위반 {a['n_violation']:,} · "
              f"Unknown {a['n_unknown']:,} · 정상 {a['n_normal']:,}")
        return

    print("❌ 실패 — 이사가 판정을 바꿨다. 아래 항목을 확인할 것.\n")
    for k, av, bv in diffs:
        print(f"  {k}")
        print(f"    동결본: {av}")
        print(f"    통합본: {bv}")
    print("\n먼저 볼 곳: core/ 로 올린 복사본 4종(features·codes·splits·labels)과")
    print("engines/knn/ 의 import 재작성. 이관 표는 scripts/migrate/ 에 있다.")
    raise SystemExit(1)


if __name__ == "__main__":
    main()
