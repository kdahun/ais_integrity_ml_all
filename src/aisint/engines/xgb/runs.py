"""실행별 산출물 보관 폴더(output/runs/) 유틸."""
from __future__ import annotations

import shutil
from pathlib import Path


def latest_run_dir(output_dir: Path) -> Path | None:
    runs = output_dir / "runs"
    if not runs.exists():
        return None
    dirs = sorted(d for d in runs.iterdir() if d.is_dir())
    return dirs[-1] if dirs else None


def copy_into_latest_run(output_dir: Path, files: list[Path],
                         subdir: str = "") -> Path | None:
    """방금 만든 파일들을 최신 run 폴더에 복사한다 (그림·리포트 버전 보관용).

    학습 직후에 그림을 다시 만들면 그 그림은 최신 run 의 모델 기준이므로
    '만든 쪽이 복사'해야 버전 불일치가 없다.
    """
    run = latest_run_dir(output_dir)
    if run is None:
        return None
    dest = run / subdir if subdir else run
    dest.mkdir(exist_ok=True)
    for f in files:
        if Path(f).exists():
            shutil.copy2(f, dest / Path(f).name)
    return dest
