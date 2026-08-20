#!/bin/zsh
# 뷰 실행기 — 세 화면을 한 명령으로 띄운다.
#
#   ./run.sh              세 뷰 전부
#   ./run.sh console      무결성 판정 콘솔만        (FastAPI  :8765)
#   ./run.sh rules        규칙 판정 대시보드만      (Streamlit :8501)
#   ./run.sh signal       신호·메시지 분석만        (Streamlit :8502)
#
# 종료는 Ctrl+C — 이 스크립트가 띄운 것은 전부 같이 내려간다.
# **백그라운드에 아무것도 남기지 않는다.** 남는 게 있으면 그건 버그다.
#
# 이전에 띄운 우리 서버가 포트를 잡고 있으면 내리고 재시작하지만, 우리 것이
# 아닌 프로세스는 절대 죽이지 않고 멈춰서 알려준다.
set -e
cd "$(dirname "$0")"

PY=./venv/bin/python
if [ ! -x "$PY" ]; then
  echo "[run] venv 가 없습니다. 먼저:"
  echo "      python3.12 -m venv venv && ./venv/bin/pip install -r requirements.txt"
  exit 1
fi
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"

WHICH="${1:-all}"

# 우리 서버인지 판별하는 지문 — 포트별로 다르다.
free_port() {   # free_port <포트> <명령줄에 들어있어야 할 문자열> <이름>
  local port="$1" mark="$2" label="$3"
  local pids cmd
  pids=$(lsof -ti "tcp:$port" -sTCP:LISTEN 2>/dev/null || true)
  for pid in ${(f)pids}; do
    cmd=$(ps -p "$pid" -o command= 2>/dev/null || true)
    if [[ "$cmd" == *"$mark"* ]]; then
      echo "[run] 이전 $label (PID $pid) 종료 후 재시작합니다"
      kill "$pid"
    else
      echo "[run] ⚠ 포트 $port 를 다른 프로그램이 사용 중입니다 (PID $pid):"
      echo "        $cmd"
      echo "        우리 서버가 아니라 자동 종료하지 않습니다. 직접 확인하세요."
      exit 1
    fi
  done
  [ -n "$pids" ] && sleep 1 || true
}

PIDS=()
cleanup() {
  echo ""
  echo "[run] 종료합니다..."
  for p in $PIDS; do kill "$p" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

start_console() {
  free_port 8765 "aisint.apps.console" "판정 콘솔"
  echo "[run] 무결성 판정 콘솔   http://localhost:8765"
  ./venv/bin/uvicorn aisint.apps.console.app:app --app-dir src --port 8765 &
  PIDS+=($!)
}

start_rules() {
  free_port 8501 "rules_view/app.py" "규칙 판정 대시보드"
  echo "[run] 규칙 판정 대시보드 http://localhost:8501"
  ./venv/bin/streamlit run src/aisint/apps/rules_view/app.py \
    --server.port 8501 --server.headless true &
  PIDS+=($!)
}

start_signal() {
  free_port 8502 "signal_view/app.py" "신호·메시지 분석"
  echo "[run] 신호·메시지 분석   http://localhost:8502"
  ./venv/bin/streamlit run src/aisint/apps/signal_view/app.py \
    --server.port 8502 --server.headless true &
  PIDS+=($!)
}

case "$WHICH" in
  all)     start_console; start_rules; start_signal ;;
  console) start_console ;;
  rules)   start_rules ;;
  signal)  start_signal ;;
  *) echo "[run] 알 수 없는 대상: $WHICH  (all|console|rules|signal)"; exit 1 ;;
esac

echo "[run] 종료하려면 Ctrl+C"
wait
