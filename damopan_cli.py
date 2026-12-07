#!/usr/bin/env python3
"""damopan-cli - 达摩盘(dmp.taobao.com)只读数据抓取 CLI."""
from __future__ import annotations

import argparse
import csv
import json
import re
import shlex
import sys
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

API_HOST = "https://dmp.taobao.com"
REFERER = "https://dmp.taobao.com/index_new.html#!/home-new/index"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
RISK_KEYWORDS = ("滑块", "验证码", "操作过于频繁", "请重新登录", "登录", "风控")
WRITE_WORDS = re.compile(r"(?:^|/)(?:add|create|modify|update|delete|save|remove|batch)(?:/|$)", re.I)


class RiskTriggered(RuntimeError):
    pass


def load_cookies() -> dict[str, str]:
    import browser_cookie3

    cookies: dict[str, str] = {}
    for domain in ("dmp.taobao.com", "taobao.com", "alimama.com"):
        try:
            for c in browser_cookie3.chrome(domain_name=domain):
                cookies[c.name] = c.value
        except Exception:
            pass
    if not cookies:
        raise RuntimeError("未读到 Chrome 登录态。请先在 Chrome 登录 https://dmp.taobao.com")
    return cookies


def guard_path(path: str) -> None:
    if WRITE_WORDS.search(path):
        raise RuntimeError(f"拒绝疑似写接口: {path}")


def api_call(
    path: str,
    *,
    method: str = "POST",
    body: dict[str, Any] | list[Any] | None = None,
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
) -> Any:
    from curl_cffi import requests

    url = path if path.startswith("http") else f"{API_HOST}{path if path.startswith('/') else '/' + path}"
    parsed = urlparse(url)
    if parsed.netloc and parsed.netloc != "dmp.taobao.com":
        raise RuntimeError(f"只允许访问 dmp.taobao.com: {url}")
    guard_path(parsed.path)

    req_headers = {
        "User-Agent": USER_AGENT,
        "Referer": REFERER,
        "Origin": API_HOST,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "X-Requested-With": "XMLHttpRequest",
    }
    req_headers.update(headers or {})
    cookies = cookies or load_cookies()
    if "XSRF-TOKEN" in cookies:
        req_headers.setdefault("X-XSRF-TOKEN", cookies["XSRF-TOKEN"])

    if method.upper() == "GET":
        resp = requests.get(
            url,
            params=body if isinstance(body, dict) else None,
            cookies=cookies,
            headers=req_headers,
            impersonate="chrome120",
            timeout=20,
        )
    else:
        req_headers.setdefault("Content-Type", "application/json")
        resp = requests.post(
            url,
            json=body or {},
            cookies=cookies,
            headers=req_headers,
            impersonate="chrome120",
            timeout=20,
        )

    text = resp.text
    for kw in RISK_KEYWORDS:
        if kw in text:
            raise RiskTriggered(f"响应含 '{kw}'，停止")
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}: {text[:300]}")
    try:
        return resp.json()
    except Exception:
        return text


def rows_from(data: Any, key: str | None) -> list[dict[str, Any]]:
    if key:
        cur = data
        for part in key.split("."):
            cur = cur[int(part)] if isinstance(cur, list) else cur[part]
        data = cur
    else:
        stack = [data]
        data = None
        while stack:
            cur = stack.pop(0)
            if isinstance(cur, list) and (not cur or isinstance(cur[0], dict)):
                data = cur
                break
            if isinstance(cur, dict):
                stack.extend(cur.values())
    if not isinstance(data, list):
        raise RuntimeError("未找到列表数据；用 --rows 指定路径，如 data.list")
    return [r if isinstance(r, dict) else {"value": r} for r in data]


def flatten(obj: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in obj.items():
        name = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            out.update(flatten(v, name))
        elif isinstance(v, list):
            out[name] = json.dumps(v, ensure_ascii=False)
        else:
            out[name] = v
    return out


def write_output(data: Any, args: argparse.Namespace) -> None:
    if args.csv:
        rows = [flatten(r) for r in rows_from(data, args.rows)]
        fields = sorted({k for r in rows for k in r})
        fp = open(args.csv, "w", newline="", encoding="utf-8-sig") if args.csv != "-" else sys.stdout
        try:
            writer = csv.DictWriter(fp, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        finally:
            if fp is not sys.stdout:
                fp.close()
        return

    text = json.dumps(data, ensure_ascii=False, indent=2) if not isinstance(data, str) else data
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        print(text)


def parse_curl(raw: str) -> tuple[str, str, dict[str, str], Any]:
    tokens = shlex.split(raw.replace("\\\n", " "))
    if tokens and tokens[0] == "curl":
        tokens = tokens[1:]
    method = "GET"
    headers: dict[str, str] = {}
    data: str | None = None
    url = ""
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in ("-X", "--request"):
            i += 1
            method = tokens[i].upper()
        elif t in ("-H", "--header"):
            i += 1
            k, _, v = tokens[i].partition(":")
            if k.lower() != "cookie":
                headers[k.strip()] = v.strip()
        elif t in ("-b", "--cookie"):
            i += 1
            c = SimpleCookie(tokens[i])
            headers["Cookie"] = "; ".join(f"{k}={m.value}" for k, m in c.items())
        elif t in ("--data", "--data-raw", "--data-binary", "-d"):
            i += 1
            data = tokens[i]
            method = "POST"
        elif not t.startswith("-"):
            url = t
        i += 1
    if not url:
        raise RuntimeError("curl 里没有 URL")
    parsed = urlparse(url)
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    try:
        body = json.loads(data) if data else {}
    except json.JSONDecodeError:
        body = data or {}
    return method, path, headers, body


def cmd_doctor(_: argparse.Namespace) -> None:
    cookies = load_cookies()
    required = ("_tb_token_", "cookie2", "cna", "tracknick", "XSRF-TOKEN", "JSESSIONID")
    print("Chrome cookie: ok")
    for k in required:
        if k in cookies:
            print(f"{k}=<present>")
    data = api_call("/cdn/version/v2?bizCode=dmp&tag=dmp-new", method="GET", cookies=cookies)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_api(args: argparse.Namespace) -> None:
    body: Any = json.loads(args.body) if args.body else {}
    data = api_call(args.path, method=args.method, body=body)
    write_output(data, args)


def cmd_from_curl(args: argparse.Namespace) -> None:
    raw = Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read()
    method, path, headers, body = parse_curl(raw)
    if args.print_cmd:
        body_text = json.dumps(body, ensure_ascii=False)
        print(f"damopan.sh api {shlex.quote(path)} --method {method} --body {shlex.quote(body_text)}")
        return
    safe_headers = {k: v for k, v in headers.items() if k.lower() != "cookie"}
    data = api_call(path, method=method, body=body, headers=safe_headers)
    write_output(data, args)


def self_check() -> None:
    curl = """curl 'https://dmp.taobao.com/a/b.json?x=1' -H 'accept: application/json' --data-raw '{"a":1}'"""
    method, path, headers, body = parse_curl(curl)
    assert method == "POST"
    assert path == "/a/b.json?x=1"
    assert headers["accept"] == "application/json"
    assert body == {"a": 1}
    assert flatten({"a": {"b": 1}, "c": [2]}) == {"a.b": 1, "c": "[2]"}
    assert rows_from({"data": {"list": [{"x": 1}]}}, None) == [{"x": 1}]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="damopan-cli", description=__doc__)
    sp = p.add_subparsers(dest="cmd", required=True)

    d = sp.add_parser("doctor", help="检查 Chrome cookie 和达摩盘入口")
    d.set_defaults(func=cmd_doctor)

    ap = sp.add_parser("api", help="调用只读接口")
    ap.add_argument("path", help="/xxx 或 https://dmp.taobao.com/xxx")
    ap.add_argument("--method", choices=["GET", "POST"], default="POST")
    ap.add_argument("--body", help="JSON body")
    ap.add_argument("--out")
    ap.add_argument("--csv", help="输出 CSV 文件；用 - 表示 stdout")
    ap.add_argument("--rows", help="列表路径，如 data.list。不填则自动找第一个列表")
    ap.set_defaults(func=cmd_api)

    fc = sp.add_parser("from-curl", help="从 DevTools 复制的 curl 复跑请求")
    fc.add_argument("file", nargs="?", help="curl 文本文件；不填读 stdin")
    fc.add_argument("--print-cmd", action="store_true", help="只打印等价 api 命令")
    fc.add_argument("--out")
    fc.add_argument("--csv", help="输出 CSV 文件；用 - 表示 stdout")
    fc.add_argument("--rows", help="列表路径，如 data.list")
    fc.set_defaults(func=cmd_from_curl)

    return p


def main() -> None:
    if len(sys.argv) == 2 and sys.argv[1] == "self-check":
        self_check()
        return
    args = build_parser().parse_args()
    try:
        args.func(args)
    except RiskTriggered as e:
        print(f"风险信号触发: {e}", file=sys.stderr)
        sys.exit(2)
    except Exception as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
