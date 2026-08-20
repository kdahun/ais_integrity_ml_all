"""M3 실행기 — 창고 적재 + 서류철 생성."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import pandas as pd  # noqa: E402

from aisint.core import config                 # noqa: E402
from aisint.engines.knn.classify import Engine        # noqa: E402
from aisint.engines.knn.cluster import build_dossiers, fill_warehouse  # noqa: E402

if __name__ == "__main__":
    table = pd.read_parquet(config.DATA / "table.parquet")
    bucket = pd.read_parquet(config.ARTIFACTS / "buckets.parquet")["bucket"]
    eng = Engine()
    store = fill_warehouse(table, bucket, eng)
    build_dossiers(table, store, eng)
