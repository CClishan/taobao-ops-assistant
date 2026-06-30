#!/bin/bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if command -v uv >/dev/null 2>&1; then
  exec uv run --with browser-cookie3 --with curl-cffi python "$DIR/damopan_cli.py" "$@"
fi

python3 -c "import browser_cookie3, curl_cffi" 2>/dev/null || {
  echo "缺依赖。安装：pip install -r $DIR/requirements.txt" >&2
  exit 1
}
exec python3 "$DIR/damopan_cli.py" "$@"
