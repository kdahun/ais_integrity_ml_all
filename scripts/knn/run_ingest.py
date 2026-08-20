"""M1 실행기 — DB(기본) 또는 parquet 우회로 특징 테이블 생성."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from aisint.core.ingest import run  # noqa: E402

if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["db", "parquet"], default="db")
    run(source=ap.parse_args().source)
