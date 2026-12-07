#!/bin/bash
if ! cd "$(dirname "$0")"; then
  printf '%s\n' '打不开运营助手文件夹。请把工具包完整解压后再双击。' >&2
  exit 1
fi

(exec ./scripts/tb.sh web "$@") || {
  status=$?
  printf '%s\n' '运营助手未能启动。请保留上方提示，确认已完整解压并准备好 Python 或 uv，再重试。' >&2
  exit "$status"
}
