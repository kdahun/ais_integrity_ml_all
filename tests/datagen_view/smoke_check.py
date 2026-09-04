"""생성 데이터 슬롯 뷰어 스모크 테스트 — **서버를 띄우지 않고** 확인한다.

    set PYTHONPATH=<repo>\\src
    venv\\Scripts\\python.exe tests\\datagen_view\\smoke_check.py [--site 1]

무엇을 확인하나
  ① DB 에 실제로 붙는가 (읽기 전용 SELECT 만)
  ② 장소·벌·시간 범위 조회가 도는가
  ③ 한 프레임의 원문 행을 뽑아 요약·중복 점유 계산이 맞는가
  ④ AIS / ASM 링크 구분과 토글이 도는가, VDO 가 슬롯에서 빠지는가
  ⑤ 정답지 오버레이 — 파일이 없어도 화면이 살아 있는가 (합성 정답지로 로직 검증)
  ⑥ 정답지 없이 잡히는 물리적 모순 (다점유 MMSI · 슬롯↔시각 불일치)
  ⑦ 슬롯맵 그림이 만들어지는가 (plotly trace 수·점 개수)

화면(app.py)은 streamlit 위젯만 담당하고 조회·계산은 전부 data.py 에 있으므로,
여기서 통과하면 화면도 같은 숫자를 본다.

DB 에 쓰기는 하지 않는다. `src/aisint/data_cache/` 도 건드리지 않는다.
**정답지 파일을 만들지 않는다** — ⑤ 의 합성 정답지는 메모리 안에서만 만들고
디스크에 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from aisint.apps.datagen_view import charts, data  # noqa: E402


def _hr(title: str) -> None:
    print("\n" + "=" * 74)
    print(title)
    print("=" * 74)


def _inventory_section(site_id: int) -> None:
    """③-2 정답지 재고 조사 — 스캔 · 대조표 · 두 묶음 나누기 · 자동 연결.

    **정답지 파일을 만들지 않는다.** '정답지 있음' 경로는 파일을 위조하는 대신
    같은 스키마의 합성 재고표(메모리 전용)로 검증한다 — 화면이 쓰는 함수와
    갈라내는 식이 정확히 같으므로 결과가 같다.
    """
    _hr("③-2 정답지 스캔 — 어디를 보는가")
    for d in data.truth_scan_dirs():
        mark = "✔ 있음" if d.exists() else "✘ 없음"
        print(f"  {mark}  {d}")
    print("")
    print(f"환경변수 — {data.TRUTH_SCAN_ENV}: "
          f"{os.getenv(data.TRUTH_SCAN_ENV) or '(없음)'}")
    print(f"           AISINT_TRUTH: {data.truth_path_from_env() or '(없음)'}")
    print(f"           {data.GENERATOR_OUT_ENV}: "
          f"{os.getenv(data.GENERATOR_OUT_ENV) or '(없음)'}")
    print(f"           {data.GENERATOR_ROOT_ENV}: "
          f"{os.getenv(data.GENERATOR_ROOT_ENV) or '(없음)'}")
    print(f"생성기 out 추정 자리: {data.generator_out_dir()}")

    # 환경변수로 스캔 경로를 갈아끼울 수 있는지 (파일 없이 경로만 확인)
    saved = os.environ.get(data.TRUTH_SCAN_ENV)
    os.environ[data.TRUTH_SCAN_ENV] = os.pathsep.join([r"D:	ruth_a", r"D:	ruth_b"])
    got = [str(x) for x in data.truth_scan_dirs()]
    print("")
    print(f"[{data.TRUTH_SCAN_ENV} 로 덮어쓰기] → {got}")
    assert got == [r"D:	ruth_a", r"D:	ruth_b"], "환경변수 덮어쓰기가 안 먹는다"
    if saved is None:
        del os.environ[data.TRUTH_SCAN_ENV]
    else:
        os.environ[data.TRUTH_SCAN_ENV] = saved
    print("  → 기본 경로를 통째로 대체한다 ✓ (원복 완료)")
    extra = [str(x) for x in data.truth_scan_dirs(["E:/extra_truth"])]
    print(f"[인자로 경로 추가] 첫 항목 = {extra[0]}")
    assert Path(extra[0]) == Path("E:/extra_truth")

    files = data.scan_truth_files()
    print("")
    print(f"찾은 정답지 파일: {len(files)}개")
    if len(files):
        print(files.to_string(index=False))

    print("")
    print("[파일명 → RUN_ID 규칙]")
    for name in ("fix_v5.parquet", "fix_v5.manifest.jsonl",
                 "asm_v6.manifest.jsonl.gz", "ds_001.jsonl"):
        print(f"  {name:28s} → {data._run_id_of(Path(name))}")
    assert data._run_id_of(Path("asm_v6.manifest.jsonl.gz")) == "asm_v6"
    assert data._run_id_of(Path("fix_v5.parquet")) == "fix_v5"

    _hr("③-3 적재 벌 × 정답지 대조표 (실제 상태)")
    inv = data.run_inventory(site_id)
    print(data.inventory_table(inv).to_string(index=False))
    print("")
    print("[원본 컬럼]")
    print(inv[["run_id", "in_db", "has_truth", "n_msgs", "n_ais", "n_asm",
               "truth_path", "truth_rows"]].to_string(index=False))
    assert set(inv.columns) == set(data.INVENTORY_COLS)

    n_has = int(inv["has_truth"].fillna(False).sum())
    n_db = int(inv["in_db"].fillna(False).sum())
    print("")
    print(f"정답지 있는 벌 {n_has}개 / 적재된 벌 {n_db}개")

    _hr("③-4 벌 선택을 두 묶음으로 — 지금 상태에서 화면이 어떻게 보이는가")
    _show_grouping(inv, "실제 (정답지 0개)")
    if n_has == 0:
        first = str(inv.iloc[0]["run_id"])
        print("  → 정답지가 하나도 없으므로 **상단 안내 + 전체 벌 표시**가 기본 동작이다.")
        print(f"  → 자동 연결 경로({first}): {data.truth_for_run(inv, first)}"
              "  (None = 오버레이 꺼짐)")
        assert data.truth_for_run(inv, first) is None

    _hr("③-5 정답지가 있을 때 — 합성 재고표로 검증 (파일 생성 없음)")
    synth = inv.copy()
    run0 = str(synth.loc[0, "run_id"])
    synth.loc[0, "has_truth"] = True
    synth.loc[0, "truth_kind"] = "parquet"
    synth.loc[0, "truth_path"] = (
        "C:/Develop/integrity_program/ais_integrity_ml_all/output/datagen/truth/"
        + run0 + ".parquet")
    synth.loc[0, "truth_size_bytes"] = 12_345_678
    synth.loc[0, "truth_rows"] = 1_260_585
    synth.loc[0, "truth_note"] = ""

    # DB 에 없는 정답지(적재 누락) 한 줄도 넣어 고아 경고를 확인한다
    orphan = {c: pd.NA for c in data.INVENTORY_COLS}
    orphan.update({"run_id": "ds_009", "in_db": False, "has_truth": True,
                   "truth_kind": "manifest",
                   "truth_path": "~/dev/integrity_msg_generator_datagen/out/"
                                 "ds_009.manifest.jsonl.gz",
                   "truth_size_bytes": 84_000_000, "truth_rows": pd.NA,
                   "truth_note": "세지 않음 (84MB > 32MB)"})
    synth = pd.concat([synth, pd.DataFrame([orphan])], ignore_index=True)

    print(data.inventory_table(synth).to_string(index=False))
    _show_grouping(synth, "합성 (정답지 1개 + 고아 1개)")
    auto = data.truth_for_run(synth, run0)
    run1 = str(synth.loc[1, "run_id"])
    print("")
    print(f"  자동 연결 경로 ({run0}): {auto}")
    print(f"  자동 연결 경로 ({run1}): {data.truth_for_run(synth, run1)}")
    assert auto is not None, "정답지 있는 벌인데 경로가 안 잡혔다"
    assert data.truth_for_run(synth, run1) is None
    print("  → 정답지 있는 벌은 경로가 자동으로 잡히고, 없는 벌은 None ✓")
    print("  → 사용자가 경로를 손으로 입력할 필요가 없다 ✓")


def _show_grouping(inv, title: str) -> None:
    """app._truth_banner / _run_choice 와 **같은 식**으로 갈라 본다."""
    in_db = inv[inv["in_db"].fillna(False)]
    has = in_db[in_db["has_truth"].fillna(False)]
    no = in_db[~in_db["has_truth"].fillna(False)]
    orphan = inv[~inv["in_db"].fillna(False)]
    print("")
    print(f"[{title}]")
    print(f"  정답지 있음 {len(has)}개: {list(has['run_id'])}")
    print(f"  정답지 없음 {len(no)}개: {list(no['run_id'])}")
    print(f"  DB 에 없음(고아) {len(orphan)}개: {list(orphan['run_id'])}")

    default_all = has.empty          # 정답지가 하나도 없으면 전체를 보여준다
    modes = (True,) if default_all else (False, True)
    for show_all in modes:
        pool = in_db if show_all else has
        opts = list(pool["run_id"])
        if show_all and len(opts) > 1:
            opts = ["(전체)"] + opts
        tag = "토글 켬(없는 벌도)" if show_all else "기본(있는 벌만)"
        marks = ["(전체)" if o == "(전체)" else
                 ("✅ " + o if o in set(has["run_id"]) else "▫️ " + o) for o in opts]
        print(f"  선택 상자 — {tag}: {marks}")
        if not show_all:
            assert set(opts) == set(has["run_id"])
    if has.empty:
        print("  상단 안내: '정답지 없음 — 전체 벌을 보여줍니다' (ℹ️)")
    else:
        print(f"  상단 안내: '정답지 있는 벌 {len(has)}개 — 고르면 자동 연결' (✅)")
    if len(orphan):
        print(f"  경고: '정답지만 있고 DB 에 없는 벌 {len(orphan)}개' (⚠)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", type=int, default=None)
    ap.add_argument("--hours", type=float, default=1.0)
    ap.add_argument("--truth", default=None, help="정답지 경로(있으면 실제로 붙여 본다)")
    args = ap.parse_args()

    c = data.dsn()
    _hr(f"① 접속 — {c['user']}@{c['host']}:{c['port']}/{c['dbname']}")
    assert c["dbname"] != data.REAL_SEA_DB, "실해역 DB 에 붙으려 했다"
    print("실해역 DB 아님 ✓")

    _hr("② 수신 장소 (AIS·ASM 건수 분리)")
    sites = data.list_sites()
    print(sites.to_string(index=False))
    assert not sites.empty, "rx_sites 가 비었다"
    site_id = args.site or int(sites.sort_values("n_ais").iloc[-1]["site_id"])
    print(f"\n선택한 장소: site_id={site_id}")

    _hr(f"③ 적재 벌(RUN_ID) — site {site_id}")
    runs = data.list_runs(site_id)
    print(runs.to_string(index=False))
    print("\n[전체 장소 기준]")
    print(data.list_runs().to_string(index=False))
    lo, hi = data.time_bounds(site_id)
    print(f"\n수신 시각 범위: {lo} ~ {hi}")

    _inventory_section(site_id)

    # ── AIS 프레임 ────────────────────────────────────────────
    start = pd.Timestamp(lo).floor("min")
    end = start + pd.Timedelta(hours=args.hours)
    _hr(f"④ 프레임 목록 (AIS+ASM) — {start:%Y-%m-%d %H:%M} ~ {end:%H:%M}")
    frames = data.list_frames(site_id, start.to_pydatetime(), end.to_pydatetime())
    print(f"프레임 {len(frames):,}개")
    print(frames.head(3).to_string(index=False))
    assert not frames.empty, "프레임이 하나도 없다"

    top = frames.sort_values("n_msgs", ascending=False).iloc[0]
    frame = pd.Timestamp(top["frame"])
    _hr(f"⑤ 한 프레임 원문 — {frame:%Y-%m-%d %H:%M} (가장 붐비는 프레임)")
    rows = data.frame_rows(site_id, frame)
    print(f"행 {len(rows):,}개 · 컬럼 {list(rows.columns)}")
    assert not rows.empty
    for col in data.ROW_COLS:
        assert col in rows.columns, f"컬럼 누락: {col}"
    assert (rows["site_id"] == site_id).all(), "다른 장소 행이 섞였다"
    print("요구 컬럼 전부 존재 ✓ · 장소 필터가 SQL 단계에서 걸림 ✓")
    print("\n[샘플 5행]")
    print(rows[["link", "mmsi", "msg_type", "vsi_time", "vsi_slot", "channel",
                "vsi_rssi", "sentence_type"]].head(5).to_string(index=False))
    r0 = rows.iloc[0]
    print(f"\n[원문 1건]  {r0['ais_raw']}\n            {r0['vsi_raw']}"
          f"\n            {r0['src_file']} · lon/lat {r0['lon']}, {r0['lat']}")

    # ── 가. 링크 구분 ─────────────────────────────────────────
    _hr("⑥ 가. AIS / ASM 링크 구분")
    print("이 프레임의 링크 구성:", rows["link"].value_counts().to_dict())
    print("문장 종류:", rows["sentence_type"].value_counts().to_dict())
    lc = data.frame_link_counts(site_id, frame)
    print("\n[링크·문장별 개수 — VDO 포함]")
    print(lc.to_string(index=False))
    vdo = lc[lc["sentence_type"] == "VDO"]
    if len(vdo):
        assert int(vdo["n_with_slot"].sum()) == 0, "VDO 에 슬롯이 있다?"
        print(f"\nVDO {int(vdo['n'].sum()):,}건 · 슬롯 있는 것 0건 ✓ "
              "→ 슬롯맵에 그리지 않는 것이 맞다 (유선 사본이라 VSI 짝이 없다)")
    assert "VDO" not in set(rows["sentence_type"]), "VDO 가 슬롯 행에 섞였다"
    print("슬롯 행에 VDO 없음 ✓")

    # 링크 토글이 SQL 단계에서 먹는지
    only_ais = data.frame_rows(site_id, frame, links=("AIS",))
    only_asm = data.frame_rows(site_id, frame, links=("ASM",))
    print(f"\n토글 — AIS 만 {len(only_ais):,}행 · ASM 만 {len(only_asm):,}행 "
          f"· 둘 다 {len(rows):,}행")
    assert len(only_ais) + len(only_asm) == len(rows), "토글 합이 전체와 다르다"
    assert set(only_ais["link"]) <= {"AIS"} and set(only_asm["link"]) <= {"ASM"}
    print("링크 토글이 SQL 단계에서 걸림 ✓")

    # ASM 이 없는 프레임이면 ASM 이 있는 프레임을 하나 더 찾아 본다
    asm_rows = only_asm
    if asm_rows.empty:
        f2 = data.list_frames(site_id, start.to_pydatetime(),
                              (start + pd.Timedelta(days=20)).to_pydatetime(),
                              links=("ASM",))
        if len(f2):
            af = pd.Timestamp(f2.sort_values("n_msgs", ascending=False).iloc[0]["frame"])
            asm_rows = data.frame_rows(site_id, af, links=("ASM",))
            print(f"\n[ASM 프레임 따로 확인 — {af:%Y-%m-%d %H:%M}] {len(asm_rows):,}행")
            print(asm_rows[["link", "mmsi", "msg_type", "vsi_slot", "channel",
                            "num_slots", "sentence_type"]].head(5).to_string(index=False))
            print("  Msg 구성:", asm_rows["msg_type"].value_counts().sort_index().to_dict())
            print("  점유 슬롯 수 구성:",
                  asm_rows["num_slots"].value_counts().sort_index().to_dict())

            # 두 링크가 한 프레임에 같이 있는 경우 — 화면이 실제로 갈라 그리는 상황
            both = data.frame_rows(site_id, af)
            print(f"\n[같은 프레임을 두 링크로] {len(both):,}행 · "
                  f"{both['link'].value_counts().to_dict()}")
            print("  (링크,채널) 구성:",
                  both.groupby(["link", "channel"]).size().to_dict())
            d_link = data.duplicate_slots(both)
            d_nolink = both.groupby(["channel", "vsi_slot"]).size()
            n_nolink = int((d_nolink > 1).sum())
            print(f"  중복 점유 — (링크,채널,슬롯) 기준 {len(d_link)}칸 · "
                  f"링크를 빼면 {n_nolink}칸")
            print("  → 링크를 키에서 빼면 AIS 와 ASM 이 서로를 침범한 것처럼 "
                  f"{n_nolink - len(d_link)}칸이 가짜로 늘어난다")
            fig_mix = charts.slot_map(both, dup_cells=d_link)
            print("  두 링크 겹쳐 그린 trace:",
                  [t.name for t in fig_mix.data])

    _hr("⑦ 프레임 요약")
    s = data.frame_summary(rows)
    for k, v in s.items():
        print(f"  {k:20s} {v}")
    assert s["n_slots"] + s["n_empty"] == data.SLOTS_PER_FRAME * 2
    assert s["n_A"] + s["n_B"] == s["n_msgs"]
    print("칸 수·채널 합 검산 통과 ✓")

    _hr("⑧ 중복 점유 — (링크, 채널, 슬롯) 기준")
    dup = data.duplicate_slots(rows)
    print(f"중복 칸 {len(dup)}개")
    if len(dup):
        print(dup.head(10).to_string(index=False))

    # ── 다. 정답지 없이 잡히는 모순 ────────────────────────────
    _hr("⑨ 다. 물리적 모순 ①  한 MMSI 의 슬롯 다점유")
    load = data.mmsi_slot_load(rows)
    print(load.to_string(index=False))
    print(f"\n참고선: ITU-R M.1371 Class A 최속 2초 → 1분 최대 "
          f"{data.CLASS_A_MAX_BURSTS_PER_MIN}버스트. 초과 "
          f"{int(load['over_limit'].sum())}건")

    _hr("⑩ 다. 물리적 모순 ②  슬롯 번호 ↔ VSI 시각")
    bad = data.slot_time_mismatch(rows)
    print(f"슬롯 k 의 시작 시각 = k × {data.SLOT_SEC * 1000:.4f}ms · "
          f"허용오차 {data.SLOT_TIME_TOL_SEC * 1000:.0f}ms")
    print(f"어긋난 행 {len(bad):,} / {len(rows):,} "
          f"({len(bad) / len(rows) * 100:.2f}%)")
    if len(bad):
        print(bad.head(8).to_string(index=False))

    n_no_vsi = int(rows["vsi_raw"].isna().sum())
    print(f"\nVSI 원문 없는 행: {n_no_vsi}건 "
          f"({'정상' if n_no_vsi == 0 else '짝짓기 확인 필요'})")

    # ── 나. 정답지 오버레이 ────────────────────────────────────
    _hr("⑪ 나. 정답지 오버레이")
    found = data.find_truth(args.truth)
    print(f"기본 탐색 경로: {data.default_truth_dir()}")
    print(f"환경변수 AISINT_TRUTH: {data.truth_path_from_env() or '(없음)'}")
    print(f"찾은 정답지 파일: {len(found)}개")
    print(f"조인 키 다섯: {data.JOIN_KEYS}")
    print(f"시각 보정 기본값: +{data.TRUTH_UTC_TO_KST_HOURS}h (정답지 UTC → DB KST)")

    if found:
        truth = data.load_truth(found)
        merged, st_ = data.attach_truth(rows, truth, frame=frame)
        print("실제 정답지로 조인:", st_)
    else:
        print("\n정답지 없음 → ① 없어도 화면이 도는지 ② 붙으면 제대로 갈리는지 둘 다 확인한다")
        # ① 없을 때
        merged, st_ = data.attach_truth(rows, pd.DataFrame())
        assert (merged["truth_state"] == data.TRUTH_MISSING).all()
        assert st_["match_pct"] == 0.0
        print(f"  ① 정답지 없음 → 전 행 '{data.TRUTH_MISSING}', 매칭률 0% · "
              "예외 없이 통과 ✓")

        # ② 합성 정답지 (메모리 전용 — 디스크에 쓰지 않는다).
        #    실제 파일 스키마(to_txt.TRUTH_COLS)와 같은 모양으로 만들고,
        #    DB(KST) → 정답지(UTC) 로 9시간 되돌려 실제 상황을 재현한다.
        head = rows.head(10).copy()
        synth = pd.DataFrame({
            "mmsi": head["mmsi"].to_numpy(),
            "frame": pd.Timestamp(frame) - pd.Timedelta(hours=9),
            "vsi_slot": head["vsi_slot"].to_numpy(),
            "channel": head["channel"].to_numpy(),
            "sentence_type": head["sentence_type"].to_numpy(),
            "anomaly_types": ["SLOT_FLOOD"] * 3 + [""] * 7,
            "vessel_labels": ["flood"] * 3 + [""] * 7,
        })
        for c2 in data.TRUTH_COLS:
            if c2 not in synth:
                synth[c2] = pd.NA
        synth["vsi_time"] = pd.Timestamp(frame) - pd.Timedelta(hours=9)
        t2 = data.load_truth.__wrapped__(synth) if hasattr(data.load_truth, "__wrapped__") \
            else None
        # load_truth 는 파일을 받으므로, 여기서는 같은 정규화를 직접 적용한다
        t2 = data._norm_keys(synth)
        t2["frame"] = t2["frame"] + pd.Timedelta(hours=data.TRUTH_UTC_TO_KST_HOURS)
        merged2, st2 = data.attach_truth(rows, t2, frame=frame)
        print(f"  ② 합성 정답지 10행(주입 3 + 정상 7) 조인 → {st2}")
        print("     상태 구성:", merged2["truth_state"].value_counts().to_dict())
        assert st2["injected"] == 3 and st2["clean"] == 7, "세 갈래 분류가 틀렸다"
        assert st2["matched"] == 10
        print(f"     주입 3 · 정상 7 · 나머지 {data.TRUTH_MISSING} ✓ "
              "(9시간 보정이 실제로 먹었다는 뜻)")
        print("     슬롯 상세용 컬럼:",
              [c3 for c3 in ("truth_state", "anomaly_types", "vessel_labels")
               if c3 in merged2.columns])

        # ③ 시각 보정이 틀렸을 때 매칭률이 무너지는지 (그 자체가 신호)
        t3 = data._norm_keys(synth)          # 보정 없이 (UTC 그대로)
        _, st3 = data.attach_truth(rows, t3, frame=frame)
        print(f"  ③ 보정을 빼면 → 매칭률 {st3['match_pct']}% · "
              f"이 프레임의 정답지 행 {st3['truth_rows_in_frame']}개 "
              "→ 시각 축이 어긋나면 즉시 드러난다 ✓")
        assert st3["matched"] == 0
        merged = merged2

    # ── 그림 ──────────────────────────────────────────────────
    _hr("⑫ 슬롯맵 그림 (서버 없이 생성)")
    for mode in ("link", "truth"):
        fig = charts.slot_map(merged, dup_cells=dup, color_mode=mode,
                              selected_slot=int(rows.iloc[0]["vsi_slot"]))
        print(f"\n[color_mode={mode}]")
        for t in fig.data:
            print(f"  trace {t.name!r:34s} 점 {len(t.x):,}개")
        assert len(fig.data[0].x) == data.SLOTS_PER_FRAME, "바탕 격자가 2,250칸이 아니다"
    print("\n바탕 2,250칸(빈 슬롯 표시) ✓ · 두 색 기준 모두 생성 ✓")

    _hr("결과")
    print("스모크 테스트 전 항목 통과. 서버는 띄우지 않았고 파일도 만들지 않았다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
