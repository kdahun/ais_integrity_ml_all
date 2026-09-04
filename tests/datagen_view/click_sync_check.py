"""클릭 ↔ '슬롯 번호로 바로 가기' 입력칸 연동 검사 — **DB 도 서버도 필요 없다.**

    set PYTHONPATH=<repo>\\src
    venv\\Scripts\\python.exe tests\\datagen_view\\click_sync_check.py

## 무엇을 확인하나

`app.py` 에 실제로 들어 있는 선택 상태 코드(`_select_cell` · `_apply_click` ·
`_selector_widgets` · 콜백 둘)를 **원본에서 그대로 잘라 실행**한다. 복사본을 두면
화면 코드가 바뀌었을 때 검사가 거짓말을 하므로, 소스에서 잘라 온다.

streamlit 을 흉내 내되 **실제 규칙을 강제**한다.

  · 같은 key 의 위젯이 이미 있으면 `value=` 를 무시하고 저장된 값을 쓴다
    → 옛 코드가 깨졌던 바로 그 규칙이다
  · 위젯이 만들어진 뒤 그 key 를 대입하면 예외 (streamlit 과 같다)
  · `st.rerun()` 은 그 run 을 버린다

그 위에서 실제 사용 흐름을 돌려 상태가 어떻게 흘러가는지 본다. 무한 rerun 이
생기면 run 상한에 걸려 실패한다.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
APP = ROOT / "src" / "aisint" / "apps" / "datagen_view" / "app.py"

MAX_RUNS = 12          # 이 안에 안정되지 않으면 무한 rerun 으로 본다


# ── streamlit 흉내 ───────────────────────────────────────────
class Rerun(Exception):
    """st.rerun() — 이 run 을 버린다."""


class WidgetAfterSet(Exception):
    """위젯이 만들어진 뒤 그 key 를 건드렸다 (streamlit 은 예외를 던진다)."""


class FakeState(dict):
    def __init__(self):
        super().__init__()
        self.made: set[str] = set()          # 이번 run 에 만들어진 위젯 key

    def __setitem__(self, k, v):
        if k in self.made:
            raise WidgetAfterSet(
                f"위젯 '{k}' 가 이미 만들어졌는데 그 뒤에 대입했다 — "
                "streamlit 이라면 StreamlitAPIException 이다")
        super().__setitem__(k, v)

    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError as e:
            raise AttributeError(k) from e

    def __setattr__(self, k, v):
        if k == "made":
            object.__setattr__(self, k, v)
        else:
            self[k] = v


class _Col:
    def __init__(self, st):
        self._st = st

    def number_input(self, *a, **kw):
        return self._st.number_input(*a, **kw)

    def radio(self, *a, **kw):
        return self._st.radio(*a, **kw)


class FakeSt:
    """검사에 필요한 것만. 위젯 규칙은 실제와 같게 강제한다."""

    def __init__(self):
        self.session_state = FakeState()
        self.pending_callbacks: list = []

    # -- 위젯 --------------------------------------------------
    def _widget(self, key, value, on_change):
        ss = self.session_state
        if key in ss:
            cur = ss[key]                    # ← 이미 있으면 value= 를 무시한다
        else:
            cur = value
            dict.__setitem__(ss, key, cur)
        ss.made.add(key)
        return cur

    def number_input(self, label, min_value=None, max_value=None, step=None,
                     value=None, key=None, on_change=None, help=None):
        return self._widget(key, value, on_change)

    def radio(self, label, options, index=0, key=None, on_change=None,
              horizontal=False, **kw):
        return self._widget(key, options[index], on_change)

    def columns(self, spec):
        n = len(spec) if isinstance(spec, (list, tuple)) else int(spec)
        return [_Col(self) for _ in range(n)]

    # -- 흐름 --------------------------------------------------
    def rerun(self):
        raise Rerun()


class FakeData:
    SLOTS_PER_FRAME = 2250


class FakeCharts:
    """실제 charts 와 같은 격자 규약(100열 × 23행, 채널은 별도 격자)."""

    @staticmethod
    def xy_to_cell(x, y, channel="A"):
        xi, yi = int(round(x)), int(round(y))
        return min(2249, yi * 100 + xi), ("B" if str(channel).upper() == "B" else "A")


# ── app.py 에서 선택 상태 코드를 잘라 온다 ────────────────────
def load_selection_code() -> tuple[dict, str]:
    src = APP.read_text(encoding="utf-8")
    i = src.index('_SLOT_KEY = "dv_slot"')
    j = src.index("def _map_and_detail(")
    block = src[i:j]

    k = src.index("def _click_target(ev):")
    m = src.index("_CELL_COLS = [")
    block += "\n\n" + src[k:m]

    st = FakeSt()
    ns = {"st": st, "data": FakeData, "charts": FakeCharts}
    exec(compile(block, str(APP), "exec"), ns)
    ns["_st"] = st
    return ns, block


# ── 한 run 을 흉내 낸다 ───────────────────────────────────────
def run_once(ns, ev, typed=None):
    """스크립트 한 번. 반환 (rerun 났는가, 화면에 그려진 슬롯/채널).

    실제 화면 순서와 같게 부른다 — 왼쪽(격자·클릭 처리)이 먼저고 오른쪽(입력칸)이
    나중이다. 그래서 `_apply_click` 은 위젯이 만들어지기 **전에** 돈다.
    """
    st = ns["_st"]
    st.session_state.made = set()

    # ① 위젯 콜백은 스크립트보다 먼저 돈다 (streamlit 과 같다)
    if typed is not None:
        key, val, cb = typed
        dict.__setitem__(st.session_state, key, val)
        ns[cb]()

    ns["_sel_init"]()
    try:
        ns["_apply_click"](ev)               # 왼쪽 컬럼
    except Rerun:
        return True, None, None
    ns["_selector_widgets"]()                # 오른쪽 컬럼
    n = st.session_state[_nonce(ns)]
    shown_slot = st.session_state[f"dv_slot_w{n}"]
    shown_ch = st.session_state[f"dv_ch_w{n}"]
    return False, shown_slot, shown_ch


def _nonce(ns):
    return ns["_NONCE_KEY"]


def settle(ns, ev, typed=None, label=""):
    """rerun 이 멈출 때까지 돌린다. 상한을 넘으면 무한 rerun 이다."""
    runs = 0
    first = typed
    while True:
        runs += 1
        assert runs <= MAX_RUNS, f"무한 rerun — {label} 에서 {runs}회를 넘겼다"
        again, slot, ch = run_once(ns, ev, typed=first)
        first = None                          # 콜백은 첫 run 에서만
        if not again:
            ss = ns["_st"].session_state
            print(f"  run {runs}회 · 정본 slot={ss['dv_slot']} ch={ss['dv_ch']} "
                  f"· 입력칸 표시 slot={slot} ch={ch} "
                  f"· nonce={ss['dv_sel_nonce']}")
            return runs, slot, ch


def click(slot, ch):
    """차트 선택 이벤트 한 건 (customdata 경로)."""
    return {"selection": {"points": [{"customdata": [slot, ch],
                                      "curve_number": 1,
                                      "point_index": [0, 0]}]}}


def click_xy(x, y):
    """customdata 가 없는 경우 — 축 좌표로 온다."""
    return {"selection": {"points": [{"x": x, "y": y,
                                      "curve_number": 0, "point_index": [0, 0]}]}}


NO_SEL = {"selection": {"points": []}}


def hr(t):
    print("\n" + "=" * 72 + f"\n{t}\n" + "=" * 72)


def main() -> int:
    ns, block = load_selection_code()
    ss = ns["_st"].session_state
    print(f"app.py 에서 잘라 온 선택 상태 코드: {len(block.splitlines())}줄")
    print(f"정본 키: {ns['_SLOT_KEY']} / {ns['_CH_KEY']} · "
          f"nonce: {ns['_NONCE_KEY']} · 지문: {ns['_SIG_KEY']}")
    assert ns["_SLOT_KEY"] not in ("dv_slot_w0",), "정본이 위젯 key 와 같다"

    hr("① 첫 화면 — 슬롯 0 · 채널 A")
    runs, slot, ch = settle(ns, NO_SEL, label="초기")
    assert (slot, ch) == (0, "A")
    assert runs == 1

    hr("② 칸 클릭 → 입력칸이 따라오는가 (이 과제의 본론)")
    ev = click(1234, "B")
    runs, slot, ch = settle(ns, ev, label="클릭")
    print(f"  클릭한 칸 = 슬롯 1234 채널 B")
    assert ss["dv_slot"] == 1234 and ss["dv_ch"] == "B", "정본이 안 바뀌었다"
    assert (slot, ch) == (1234, "B"), f"입력칸이 안 따라왔다 — {slot}/{ch}"
    assert runs == 2, "클릭 반영에 rerun 한 번이면 된다"
    print("  ★ 입력칸 값이 1234 · 채널 B 로 갱신됐다 ✓")

    hr("③ 같은 선택이 남아 있어도 다시 적용하지 않는다 (무한 rerun 방지)")
    for i in range(3):
        runs, slot, ch = settle(ns, ev, label="같은 선택 반복")
        assert runs == 1, "선택이 그대로인데 rerun 이 났다 → 고리가 생긴다"
    print("  같은 선택으로 세 번 더 돌려도 rerun 0회 · 값 그대로 ✓")

    hr("④ 입력칸에 손으로 치면 그쪽이 이긴다 (남은 클릭이 덮어쓰지 않는다)")
    n = ss["dv_sel_nonce"]
    runs, slot, ch = settle(ns, ev, typed=(f"dv_slot_w{n}", 77, "_on_slot_typed"),
                            label="타이핑")
    assert ss["dv_slot"] == 77, f"타이핑한 값이 정본에 안 들어갔다 — {ss['dv_slot']}"
    assert slot == 77, f"입력칸이 되돌아갔다 — {slot}"
    assert ss["dv_ch"] == "B", "채널이 엉뚱하게 바뀌었다"
    print("  슬롯 77 을 쳤고, 차트에 남아 있던 클릭(1234/B)이 덮어쓰지 않았다 ✓")

    hr("⑤ 그 뒤 rerun 이 몇 번 나도 타이핑한 값이 유지된다")
    for _ in range(3):
        runs, slot, ch = settle(ns, ev, label="타이핑 뒤 반복")
        assert runs == 1 and slot == 77
    print("  세 번 더 돌려도 77 그대로 · rerun 0회 ✓")

    hr("⑥ 다른 칸을 클릭하면 다시 따라온다")
    ev2 = click(5, "A")
    runs, slot, ch = settle(ns, ev2, label="두 번째 클릭")
    assert (ss["dv_slot"], ss["dv_ch"]) == (5, "A")
    assert (slot, ch) == (5, "A"), f"입력칸이 안 따라왔다 — {slot}/{ch}"
    print("  슬롯 5 · 채널 A 로 정본과 입력칸이 함께 갔다 ✓")

    hr("⑦ 채널 라디오로 바꿔도 정본이 따라온다")
    n = ss["dv_sel_nonce"]
    runs, slot, ch = settle(ns, ev2, typed=(f"dv_ch_w{n}", "B", "_on_ch_typed"),
                            label="채널 변경")
    assert ss["dv_ch"] == "B" and ch == "B"
    assert ss["dv_slot"] == 5, "슬롯이 같이 흔들렸다"
    print("  채널만 B 로 · 슬롯 5 유지 ✓")

    hr("⑧ customdata 없이 축 좌표로 오는 클릭도 같은 경로를 탄다")
    ev3 = click_xy(x=3, y=10)                # 100열 격자 → 슬롯 10*100 + 3 = 1003
    want = FakeCharts.xy_to_cell(3, 10)
    runs, slot, ch = settle(ns, ev3, label="좌표 클릭")
    print(f"  (x=3, y=10) → {want}")
    assert (ss["dv_slot"], ss["dv_ch"]) == want
    assert (slot, ch) == want, f"입력칸이 안 따라왔다 — {slot}/{ch}"
    print("  빈 칸(바탕 heatmap)을 눌러도 슬롯이 잡힌다 ✓")

    hr("⑨ 범위 밖 값은 잘라 넣는다")
    ns["_select_cell"](999999, "Z")
    print(f"  _select_cell(999999, 'Z') → slot={ss['dv_slot']} ch={ss['dv_ch']}")
    assert ss["dv_slot"] == FakeData.SLOTS_PER_FRAME - 1
    assert ss["dv_ch"] == "A"

    hr("⑩ 위젯이 만들어진 뒤 그 key 를 건드리지 않는가")
    # 실제 코드가 위젯 key 를 뒤늦게 대입하면 FakeState 가 예외를 던진다.
    # ①~⑨ 가 예외 없이 통과했다는 것이 곧 그 증거다.
    made = sorted(ns["_st"].session_state.made)
    print(f"  마지막 run 에 만들어진 위젯 key: {made}")
    print("  전 구간에서 WidgetAfterSet 예외 없음 ✓")

    hr("⑪ nonce 규약 — 클릭에만 오르고 타이핑에는 안 오른다")
    before = ss["dv_sel_nonce"]
    settle(ns, ev3, typed=(f"dv_slot_w{before}", 1000, "_on_slot_typed"),
           label="nonce 확인")
    assert ss["dv_sel_nonce"] == before, "타이핑에 nonce 가 올랐다 (위젯이 재생성된다)"
    print(f"  타이핑 뒤 nonce 그대로: {before} ✓ (커서·포커스가 유지된다)")
    ns["_select_cell"](2000, "B")
    assert ss["dv_sel_nonce"] == before + 1
    print(f"  클릭으로 값이 바뀌면 nonce {before} → {ss['dv_sel_nonce']} ✓")

    hr("⑫ uirevision 규약이 그대로인가 (확대·이동 유지)")
    app_src = APP.read_text(encoding="utf-8")
    m = re.search(r'uirevision=f"frame-\{pd\.Timestamp\(frame\):%Y%m%d%H%M\}"',
                  app_src)
    print(f"  app.py 의 uirevision 인자: {'그대로' if m else '바뀜!'}")
    assert m, "uirevision 규약이 바뀌었다 — 확대 상태가 초기화된다"
    assert 'key="dv_grid"' in app_src, "차트 key 가 바뀌면 확대가 초기화된다"
    print('  차트 key 는 "dv_grid" 로 고정 · uirevision 은 프레임 기준 ✓')

    hr("결과")
    print("클릭 ↔ 입력칸 연동 전 항목 통과. 무한 rerun 없음. DB·서버 사용 안 함.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
