#!/usr/bin/env bash
# Run only for a qualifying unpublished issue. Private to this disposable runner.
set -euo pipefail
if ! python - <<'PY'
import sys
sys.path.insert(0,'innovation')
import topics as t
data=t.json.loads((t.ROOT/'catalog.json').read_bytes())
day=str(t.datetime.now(t.LOCAL).date())
if data.get('features') and data['features'][0]['day']>=day:sys.exit(1)
if data['checked']!=day or not t.candidates(data,day,t.json.loads((t.ROOT/'editorial.json').read_bytes())):sys.exit(1)
PY
then
  python innovation/topics.py
  exit 0
fi
dir="$RUNNER_TEMP/feature-editor"
mkdir -p "$dir"
fetch() {
  if ! echo "$2  $dir/$1" | sha256sum --check --status 2>/dev/null; then
    curl -fsSL --retry 2 --connect-timeout 15 --max-time 240 "$3" -o "$dir/$1.part"
    echo "$2  $dir/$1.part" | sha256sum --check
    mv "$dir/$1.part" "$dir/$1"
  fi
}
fetch engine.tar.gz cf51fc734d822337fd0c0518466a8f3fbdb6e3fb5be6f23d33a117b42bb72c93 \
  https://github.com/ggml-org/llama.cpp/releases/download/b13590/llama-b13590-bin-ubuntu-x64.tar.gz
fetch desk.gguf 7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5 \
  https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/bc640142c66e1fdd12af0bd68f40445458f3869b/Qwen3-4B-Q4_K_M.gguf
tar xzf "$dir/engine.tar.gz" -C "$dir"
server=$(find "$dir" -type f -name llama-server -print -quit)
test -n "$server"
LD_LIBRARY_PATH="$(dirname "$server")" "$server" --model "$dir/desk.gguf" --host 127.0.0.1 --port 8271 \
  --ctx-size 8192 --parallel 1 --reasoning off --chat-template-kwargs '{"enable_thinking":false}' \
  --threads "$(nproc)" >"$dir/server.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for i in {1..60}; do
  if curl -fs http://127.0.0.1:8271/health >/dev/null; then
    python innovation/topics.py
    exit 0
  fi
  kill -0 "$pid" || { head -3 "$dir/server.log"; exit 1; }
  sleep 1
done
exit 1
