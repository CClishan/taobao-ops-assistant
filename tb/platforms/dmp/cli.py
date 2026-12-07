"""达摩盘只读取数、报表模板和导出。"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path
from urllib.parse import parse_qsl, unquote

from ...core import transport
from ...core.auth import NotLoggedIn
from ...core.bridge import BridgeError
from ...core.errors import LoginExpired, TbError
from ...core.export import add_table_options, rows_from, write_json, write_tables
from . import recipes
from .platform import DMP, GET_PREFIXES, safe_headers, validate_request

CURL_QUOTES = re.compile(r'''(?P<ansi>\$'(?:\\.|[^'\\])*')|'[^']*'|"(?:\\.|[^"\\])*"|\\.''', re.S)
CURL_ESCAPES = re.compile(rb"\\(x[\da-fA-F]{1,2}|u[\da-fA-F]{1,4}|U[\da-fA-F]{1,8}|[0-7]{1,3}|.)", re.S)


def _curl_quote(match):
    ansi = match.group("ansi")
    if ansi is None:
        return match[0]
    escapes = {b"a": b"\a", b"b": b"\b", b"e": b"\x1b", b"f": b"\f", b"n": b"\n", b"r": b"\r",
               b"t": b"\t", b"v": b"\v", b"\\": b"\\", b"'": b"'", b'"': b'"', b"?": b"?"}

    def decode(escape):
        token = escape[1]
        if len(token) > 1 and token[:1] in b"xuU":
            value = int(token[1:], 16)
            return bytes([value]) if token.startswith(b"x") else chr(value).encode("utf-8")
        if token[:1] in b"01234567":
            return bytes([int(token, 8) % 256])
        return escapes.get(token, escape[0])

    value = CURL_ESCAPES.sub(decode, ansi[2:-1].encode("utf-8")).decode("utf-8")
    return shlex.quote(value)


def parse_curl(text):
    text = text.replace("\\\r\n", " ").replace("\\\n", " ")
    tokens = iter(shlex.split(CURL_QUOTES.sub(_curl_quote, text)))
    method, url, headers, parts = None, None, {}, []
    for token in tokens:
        flag, eq, supplied = token.partition("=") if token.startswith("--") else (token, "", "")
        if flag in ("curl", "curl.exe", "--compressed", "--globoff", "-g", "-s", "--silent", "-L", "--location"):
            continue
        if flag in ("-X", "--request", "-H", "--header", "-b", "--cookie", "--url",
                    "-d", "--data", "--data-raw", "--data-binary", "--data-ascii"):
            value = supplied if eq else next(tokens, None)
            if value is None:
                raise ValueError(f"curl 的 {flag} 缺少参数。")
            if flag in ("-X", "--request"):
                method = value.upper()
            elif flag in ("-H", "--header"):
                name, sep, content = value.partition(":")
                if not sep:
                    raise ValueError("curl 请求头缺少冒号。")
                headers.update(safe_headers({name: content.strip()}))
            elif flag == "--url":
                if url is not None:
                    raise ValueError("请一次复制一条报表请求。")
                url = value
            elif flag not in ("-b", "--cookie"):
                if value.startswith("@") and flag != "--data-raw":
                    raise ValueError("请复制带请求正文的 curl。")
                parts.append(value)
        elif token.startswith("-"):
            raise ValueError(f"暂不支持 curl 参数 {flag}，请从 Chrome 复制 cURL (bash)。")
        elif url is None:
            url = token
        else:
            raise ValueError("请一次复制一条报表请求。")
    if not url:
        raise ValueError("curl 里没有接口地址。")
    method = method or ("POST" if parts else "GET")
    validate_request(method, url)
    body = "&".join(parts) if parts else None
    if body is not None and "form-urlencoded" not in headers.get("content-type", "").lower():
        try:
            body = json.loads(body)
        except ValueError:
            pass  # 普通正文原样交给直连通道。
    return method, url, headers, body


def _check_bridge_path(method, host, bare):
    registered = bare.startswith(GET_PREFIXES[host])
    if method == "POST":
        registered = DMP.bridge_post_allowed(bare) and (host == "main" or registered)
    if not registered:
        raise TbError("浏览器插件未登记这个达摩盘只读接口。", endpoint=bare, stage="浏览器插件",
                      hint="在 Mac 上可用 scripts/dmp.sh --mode cookies 重试已确认只读的接口；也可以在达摩盘网页导出。")


def _query(method, path, headers=None, body=None, *, client=None):
    host, relative = validate_request(method, path)
    bare = relative.split("?", 1)[0]
    headers = {k.title(): v for k, v in safe_headers(headers or {}).items()}
    if any("\n" in value or "\r" in value for value in headers.values()):
        raise ValueError("请求头不能包含换行。")
    if method == "GET" and body is not None and not isinstance(body, dict):
        raise ValueError("GET 正文须为参数对象，或直接写在链接的查询串里。")
    if client is None and transport.mode(DMP) == "extension":
        _check_bridge_path(method, host, bare)
    client = client or transport.make_client(DMP)
    try:
        bridge = getattr(client.session, "read_only", False)
        raw_body = isinstance(body, str)
        if bridge:
            _check_bridge_path(method, host, bare)
            if raw_body and host == "gateway" and "form-urlencoded" in headers.get("Content-Type", "").lower():
                pairs = parse_qsl(body, keep_blank_values=True, strict_parsing=True)
                body = dict(pairs)
                if len(body) != len(pairs):
                    raise ValueError("插件桥无法保留表单中的重复字段，请在 Mac 上使用 Cookie 直连。")
                raw_body = False
            if raw_body or (method == "POST" and host == "gateway" and body is not None and not isinstance(body, dict)):
                raise ValueError("插件桥需要 JSON 查询对象或广告网关表单，请在 Mac 上使用 Cookie 直连发送原始正文。")
        else:
            client.session.allow_redirects = False
            headers.update({"Origin": DMP.hosts["main"], "X-Requested-With": "XMLHttpRequest"})
            if xsrf := client.cookie("XSRF-TOKEN"):
                headers["X-XSRF-TOKEN"] = unquote(xsrf)
        if method == "POST":
            return client.post(host, relative, body, raw=True, headers=headers, raw_body=raw_body)
        return client.get(host, relative, body, raw=True, headers=headers)
    finally:
        if server := getattr(client, "_bridge_server", None):
            server.stop()


def _output(data, args, recipe_rows=None):
    if args.csv or args.xlsx:
        rows = rows_from(data, args.rows or recipe_rows)
        write_tables(rows, args)
    if args.out:
        write_json(args.out, data)
    elif not (args.csv or args.xlsx):
        print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_doctor(args):
    client = transport.make_client(DMP)
    bridge = getattr(client.session, "read_only", False)
    print("取数方式：" + ("Chrome 取数桥插件" if bridge else "Chrome Cookie 直连"))
    _query("GET", "/cdn/version/v2?bizCode=dmp&tag=dmp-new", client=client)
    if not client.login_uid():
        raise LoginExpired("浏览器未检测到淘宝登录账号。", hint=client.login_hint)
    print("登录：已识别浏览器里的淘宝账号")
    print("探测：达摩盘版本接口返回正常（报表权限由对应页面决定）")


def _body_and_headers(args):
    headers = {}
    for value in args.header or []:
        name, sep, content = value.partition(":")
        if not sep:
            raise ValueError("--header 格式为 '名称: 内容'。")
        headers[name] = content.strip()
    return (json.loads(args.body) if args.body is not None else args.data), headers


def cmd_api(args):
    body, headers = _body_and_headers(args)
    _output(_query(args.method, args.path, headers, body), args)


def cmd_from_curl(args):
    method, path, headers, body = parse_curl(Path(args.file).read_text(encoding="utf-8-sig") if args.file else sys.stdin.read())
    if args.save_recipe:
        recipes.save(args.save_recipe, method, path, headers, body, args.rows, args.note)
        print(f"已保存模板「{args.save_recipe}」。")
    if args.print_cmd:
        argv = ["scripts/dmp.sh", "api", path, "--method", method]
        for name, value in headers.items():
            argv.extend(("--header", f"{name}: {value}"))
        if body is not None:
            argv.extend(("--data", body) if isinstance(body, str)
                        else ("--body", json.dumps(body, ensure_ascii=False)))
        for key in ("out", "csv", "xlsx", "rows"):
            if value := getattr(args, key):
                argv.extend(("--" + key, value))
        print(shlex.join(argv))
    if not (args.save_recipe or args.print_cmd):
        _output(_query(method, path, headers, body), args)


def cmd_recipe(args):
    if args.action == "list":
        entries = recipes.list_recipes()
        if not entries:
            print("还没有达摩盘报表模板。")
        for name, recipe in sorted(entries.items()):
            print(f"{name}" + (f"  {recipe['note']}" if recipe.get("note") else ""))
    elif args.action == "delete":
        recipes.delete_recipe(args.name)
        print(f"已删除模板「{args.name}」。")
    elif args.action == "save":
        if args.file:
            method, path, headers, body = parse_curl(Path(args.file).read_text(encoding="utf-8-sig"))
        else:
            body, headers = _body_and_headers(args)
            method, path = args.method, args.path
        recipes.save(args.name, method, path, headers, body, args.rows, args.note)
        print(f"已保存模板「{args.name}」。")
    else:
        recipe = recipes.get_recipe(args.name)
        path, body = recipes.apply_params(recipe["path"], recipe.get("body"), args.param)
        _output(_query(recipe["method"], path, recipe.get("headers"), body), args, recipe.get("rows"))


def _request_options(parser):
    parser.add_argument("--method", choices=("GET", "POST"), default="POST")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--body", help="JSON 请求正文")
    group.add_argument("--data", help="原始请求正文，用于 Cookie 直连或网关表单")
    parser.add_argument("--header", action="append", help="报表请求头，可重复；登录头由工具处理")


def _export_options(parser):
    parser.add_argument("--out", help="保存原始 JSON")
    add_table_options(parser)


def build_parser():
    parser = argparse.ArgumentParser(prog="tb dmp", description=__doc__)
    parser.add_argument("--mode", choices=("auto", "extension", "cookies"), help="取数方式（默认自动选择）")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="检查浏览器登录与达摩盘连接").set_defaults(func=cmd_doctor)
    api = sub.add_parser("api", help="运行只读接口")
    api.add_argument("path", help="达摩盘 HTTPS 链接或站内接口路径")
    _request_options(api)
    _export_options(api)
    api.set_defaults(func=cmd_api)
    curl = sub.add_parser("from-curl", help="复用 Chrome 复制的 cURL 请求")
    curl.add_argument("file", nargs="?", help="cURL (bash) 文本文件；不填则从标准输入读")
    curl.add_argument("--print-cmd", action="store_true", help="显示等价用法，不发请求")
    curl.add_argument("--save-recipe", metavar="模板名", help="保存到本机模板，不发请求")
    curl.add_argument("--note", default="", help="模板用途说明")
    _export_options(curl)
    curl.set_defaults(func=cmd_from_curl)
    recipe = sub.add_parser("recipe", help="保存和复用常用报表模板")
    recipe.set_defaults(func=cmd_recipe)
    actions = recipe.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="查看已保存的模板")
    save = actions.add_parser("save", help="由 cURL 文件或只读接口保存模板")
    save.add_argument("name")
    source = save.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", help="cURL (bash) 文本文件")
    source.add_argument("--path", help="达摩盘 HTTPS 链接或站内接口路径")
    _request_options(save)
    save.add_argument("--rows", help="明细列表路径，例如 data.list")
    save.add_argument("--note", default="", help="模板用途说明")
    run = actions.add_parser("run", help="运行已保存的模板")
    run.add_argument("name")
    run.add_argument("--param", metavar="key=val", action="append", help="覆盖查询参数或 JSON 字段，可重复")
    _export_options(run)
    actions.add_parser("delete", help="删除本机模板").add_argument("name")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.mode:
        os.environ["DMP_MODE"] = args.mode
    try:
        args.func(args)
    except NotLoggedIn as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2
    except TbError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return exc.exit_code
    except (BridgeError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1
    return 0
