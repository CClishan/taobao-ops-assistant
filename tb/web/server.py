"""只监听回环地址的运营控制台。平台取数交给现有的只读命令。"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import webbrowser
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Lock
from urllib.parse import parse_qsl, quote, unquote, urlsplit

from .. import mcp_install
from ..core import extension, guides, modules, runlog
from ..core.errors import TbError, WriteBlocked
from ..core.export import flatten, rows_from
from ..core.paths import machine_root, state_root
from ..platforms.dmp import recipes
from ..platforms.dmp.cli import parse_curl
from ..platforms.dmp.platform import validate_request
from .prompts import PROMPTS

ROOT = Path(__file__).resolve().parents[2]
INDEX = Path(__file__).parent / "static" / "index.html"
TIMEOUT = 240
MAX_BODY = 1024 * 1024
MCP_LOCK = Lock()
REPORT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".json": "application/json; charset=utf-8",
}
REPORT_CSP = "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'"
PLATFORMS = {"sycm": "生意参谋", "alimama": "万相台", "dmp": "达摩盘"}
PRIVATE_FIELD = re.compile(
    r"(?:set[-_])?cookies?|cookie2|unb|cna|sgcookie|_l_g_|_tb_token_|_m_h5_tk(?:_enc)?|"
    r"csrf[-_]?id|x[-_]?(?:xsrf|csrf)[-_]?token|xsrf[-_]?token|access[-_]?token|refresh[-_]?token|authorization|"
    r"token|session[-_]?id|pass(?:word|wd)",
    re.I,
)
PRIVATE_TEXT = re.compile(r"(?:^|[\s;?&\"'（(])(?:" + PRIVATE_FIELD.pattern + r")[\"']?\s*[:=]", re.I)


class WebError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _str(values, key, label, *, default="", limit=200, strip=True):
    value = values.get(key, default)
    if not isinstance(value, str) or len(value) > limit or "\0" in value:
        raise WebError(400, f"请检查「{label}」的内容和长度。")
    return value.strip() if strip else value


def _bool(values, key, default=False):
    value = values.get(key, default)
    if type(value) is not bool:
        raise WebError(400, "请检查勾选项后重试。")
    return value


def _folder(path, create=False):
    resolved = path.resolve()
    if path.is_symlink() or resolved != path.parent.resolve() / path.name:
        raise WebError(403, "保存文件夹指向另一个位置，请检查本机文件夹。")
    if create:
        resolved.mkdir(mode=0o700, parents=True, exist_ok=True)
    return resolved


def _safe_file(folder, name, suffixes):
    if (not name or name != name.strip() or ".." in name or name.startswith(".") or
            re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', name) or Path(name).suffix not in suffixes or
            re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]", name.split(".")[0].rstrip(), re.I)):
        raise WebError(400, "文件名不符合要求，请使用不带目录的文件名。")
    candidate = folder / name
    if candidate.is_symlink() or candidate.resolve().parent != folder:
        raise WebError(403, "不能读取或覆盖指向其他位置的文件。")
    return candidate


def _reports_dir(create=False):
    return _folder(state_root() / "reports", create)


def _guides_dir():
    path = _folder(guides.company_folder())
    _safe_file(path, guides.NOTE_FILE, (".txt",))
    return guides.company_folder(create=True).resolve()


def _guide_files(folder):
    return sorted(path.name for path in folder.glob("*.md") if not path.is_symlink() and path.is_file())


def _builtin_guides():
    return {f"{name}.md": (name, "\n\n".join(filter(None, sections)))
            for name, sections in {**guides.package_topics(), **guides.faq_topics()}.items()}


def list_guides():
    folder = _guides_dir()
    return {"guides_dir": str(folder), "files": _guide_files(folder),
            "topics": [{"name": name, "filename": filename} for filename, (name, _) in _builtin_guides().items()]}


def read_guide(name, builtin=False):
    path = _safe_file(_guides_dir(), name, (".md",))
    if not builtin and path.is_file():
        return {"filename": name, "builtin": False, "content": path.read_text(encoding="utf-8-sig")}
    if (entry := _builtin_guides().get(name)) is not None:
        return {"filename": name, "builtin": True, "content": entry[1]}
    packaged = _safe_file(guides.PACKAGE.resolve(), name, (".md",))
    if packaged.is_file():
        return {"filename": name, "builtin": True, "content": packaged.read_text(encoding="utf-8-sig")}
    raise WebError(404, "找不到这份分析模板，请刷新列表后再选。")


def save_guide(values):
    name = _str(values, "filename", "文件名")
    content = _str(values, "content", "分析要求", limit=200_000, strip=False)
    if not content.strip():
        raise WebError(400, "请写下团队的分析要求后再保存。")
    path = _safe_file(_guides_dir(), name, (".md",))
    with NamedTemporaryFile(dir=path.parent, encoding="utf-8", mode="w", delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(content)
            file.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return {"filename": name, "saved": True}


def _mcp_status():
    home = Path.home()
    result = []
    for client in mcp_install.CLIENTS:
        entry = {"client": client, "detected": mcp_install.detected(client, home), "configured": False}
        try:
            entry["configured"] = mcp_install.configured(client, home)
        except (OSError, ValueError, TypeError, AttributeError):
            entry["note"] = "暂时读不到配置。请打开 AI 助手的设置检查。"
        result.append(entry)
    return result


def status():
    found = extension.find_installed()
    usable, note = extension.status(found)
    folder = _guides_dir()
    return {
        "platforms": modules.enabled(),
        "extension": {"installed": [{"browser": x.browser, "profile": x.profile, "version": x.version, "enabled": x.enabled}
                                    for x in found], "usable": usable, "note": note,
                      "path": str((ROOT / "extension" / "unpacked").resolve())},
        "mcp": _mcp_status(), "dmp_recipe_count": len(recipes.list_recipes()),
        "guides_dir": str(folder), "custom_guide_count": len(_guide_files(folder)), "reports_dir": str(_reports_dir()),
    }


def _run(*args, text=None, cwd=ROOT, timeout=TIMEOUT):
    argv = [sys.executable, "-m", "tb", *args]
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", runlog.WEB_LOG_ENV: "1"}
    env.pop("TB_ACCOUNT", None)  # 控制台只读取当前登录，避免体检时切换浏览器账号。
    if cwd != ROOT:
        env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(ROOT), env.get("PYTHONPATH"))))
        env["TB_STATE_ROOT"] = str(state_root().resolve())
        env["TB_MACHINE_ROOT"] = str(machine_root().resolve())
    source = {"stdin": subprocess.DEVNULL} if text is None else {"input": text}
    try:
        return subprocess.run(argv, cwd=cwd, env=env, timeout=timeout, capture_output=True,
                              encoding="utf-8", errors="replace", **source)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 124, "", "")


def _advice(result, platform):
    text = result.stdout + "\n" + result.stderr
    label = PLATFORMS[platform]
    if result.returncode == 124:
        return "等待取数超时。请确认 Chrome 仍开着，或缩短日期范围后重试。"
    if result.returncode == 3 or any(word in text for word in ("滑块", "验证码", "风控", "操作过于频繁", "排队页")):
        return f"平台暂停了取数。请回 Chrome 打开{label}，完成验证并稍等再试。"
    if "插件未登记" in text or "插件拒绝" in text:
        return "取数桥没有登记这个报表。请选择支持的报表，或直接在达摩盘网页导出。"
    if "找不到列表" in text or "找不到模板" in text:
        return "找不到报表明细或模板。请核对复制的请求、明细位置和模板名称。"
    if "连接插件" in text or "没连上浏览器插件" in text or "取数桥插件太旧" in text:
        return "取数桥连接失败。请保持 Chrome 打开，在扩展程序里确认取数桥已开启且加载的是当前版本。"
    if platform == "sycm" and ("命中" in text and "请用 --item-id" in text or "没搜到商品：" in text):
        return "用关键词没能找到唯一宝贝。请核对货号或标题，也可以从商品链接复制宝贝 ID。"
    if result.returncode == 2 or any(word in text for word in ("登录", "钥匙串", "csrfId")):
        return f"还没读到有效登录。请在 Chrome 打开{label}确认已登录，再回到连接体检。"
    if "模块还没打开" in text or "模块文件" in text:
        return f"当前工具包未启用{label}。请确认使用完整的运营助手工具包。"
    return f"这次没能取得{label}数据。请先做连接体检，在原后台确认能打开同一张报表，再缩短范围重试。"


def _checked(platform, command, *args, **kwargs):
    result = _run(platform, command, *args, **kwargs)
    if result.returncode:
        raise WebError(504 if result.returncode == 124 else 502, _advice(result, platform))
    return result


def doctor(values):
    selected = values.get("platform", "all")
    if selected not in ("all", *PLATFORMS):
        raise WebError(400, "请选择生意参谋、万相台、达摩盘或全部检查。")
    results = []
    for platform in PLATFORMS if selected == "all" else (selected,):
        result = _run(platform, "doctor", timeout=120)
        method, detail = None, []
        for line in result.stdout.splitlines():
            if line.startswith(("取数方式：Chrome 取数桥插件", "✓ 通过浏览器插件取数")):
                method = "extension"
            elif line.startswith("取数方式：Chrome Cookie 直连") or re.fullmatch(r"✓ 读到 \d+ 个 (?:alimama/)?taobao 域 cookie", line):
                method = "cookies"
            elif platform == "sycm" and line == "✓ _tb_token_ = <present>":
                detail.append("已识别 Chrome 中的生意参谋登录。")
            elif platform == "sycm" and line.startswith("✓ sale-shop-list probe = ok"):
                detail.append("店铺接口探测正常。")
            elif line.startswith(("登录：已识别浏览器里的淘宝账号", "✓ checkAccess 通过")):
                detail.append("已识别 Chrome 中的淘宝登录。")
            elif line.startswith("探测：达摩盘版本接口返回正常"):
                detail.append("达摩盘已响应。每张报表仍需对应的查看权限。")
        ok = result.returncode == 0
        advice = "连接正常，可以开始取数。" if ok else _advice(result, platform)
        if not ok or not detail:
            detail.append("读取检查通过。" if ok else "这次未通过读取检查。")
        results.append({"platform": platform, "ok": ok, "method": method, "detail": "\n".join(detail), "advice": advice})
    return {"ok": all(row["ok"] for row in results), "results": results}


def install_mcp(values):
    clients = values.get("clients")
    home = Path.home()
    if clients is None:
        clients = [c for c in mcp_install.CLIENTS if mcp_install.detected(c, home)]
    if not isinstance(clients, list) or any(c not in mcp_install.CLIENTS for c in clients):
        raise WebError(400, "请选择支持的 AI 助手。")
    if not clients:
        raise WebError(400, "暂时找不到 AI 助手。请安装并打开 Codex、Claude 或 Cursor 后再试。")
    with MCP_LOCK:
        check = _run("mcp", "--check", timeout=120)
        if check.returncode:
            raise WebError(502, "AI 连接服务未准备好。请关掉运营助手，重新双击启动后再试。")
        try:
            script = mcp_install.launcher()
        except SystemExit:
            raise WebError(500, "工具包缺少 AI 启动文件。请完整解压工具包后再试。") from None
        results = []
        for client in dict.fromkeys(clients):
            try:
                changes = mcp_install.install([client], home, script)
                ok = bool(changes) and all("没加上" not in line for line in changes) and mcp_install.configured(client, home)
            except (OSError, ValueError, TypeError, AttributeError):
                ok = False
            results.append({"client": client, "ok": ok,
                            "message": "已接入" if ok else "接入失败。请打开该 AI 助手，检查设置是否可写后重试。"})
    return {"results": results, "note": "请完全退出并重启 AI 助手，然后在它的工具列表里查看店铺数据。"}


def _period_args(values):
    raw = [_str(values, key, label, limit=10) for key, label in (("date", "开始日期"), ("end_date", "结束日期"))]
    try:
        start, end = [date.fromisoformat(day) if day else None for day in raw]
    except ValueError:
        raise WebError(400, "请选择有效的开始和结束日期。") from None
    if any(value and value.isoformat() != day for value, day in zip((start, end), raw)):
        raise WebError(400, "日期格式应为 YYYY-MM-DD。")
    if start and start > (end or date.today() - timedelta(days=1)):
        raise WebError(400, "开始日期应在结束日期当天或更早。")
    window = values.get("window", 15)
    if type(window) is not int or window not in (1, 7, 15):
        raise WebError(400, "归因窗口请选择 1、7 或 15 天。")
    args = ["--window", str(window)]
    for option, value in zip(("--date", "--end-date"), raw):
        if value:
            args.extend([option, value])
    return args


@contextmanager
def _workspace(prefix):
    root = _reports_dir(create=True)
    stem = f"{prefix}-{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(8)}"
    with TemporaryDirectory(dir=root, prefix=".run-") as folder:
        yield root, Path(folder) / stem


def _private(value):
    if isinstance(value, dict):
        return any(PRIVATE_FIELD.fullmatch(key) or _private(key) or _private(item) for key, item in value.items())
    if isinstance(value, list):
        return any(map(_private, value))
    return isinstance(value, str) and PRIVATE_TEXT.search(value) is not None


def _read_data(path):
    path = _safe_file(path.parent, path.name, (".json",))
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if _private(data):
        raise WebError(502, "报表中含登录字段，已停止导出。请从后台选择不含登录信息的报表。")
    return data


def _publish(root, paths):
    published = []
    try:
        for path in paths.values():
            target = root / path.name
            path.replace(target)
            published.append(target)
    except OSError:
        for path in published:
            path.unlink(missing_ok=True)
        raise
    return {key: "/reports/" + quote(path.name) for key, path in paths.items()}


def _tables(stem):
    return {kind: stem.with_suffix("." + kind) for kind in ("json", "csv", "xlsx")}


def _output_args(paths):
    return [f"--{'out' if kind == 'json' else kind}={path}" for kind, path in paths.items()]


def _report_date(values, key, label, default):
    raw = _str(values, key, label, limit=10)
    if not raw:
        return default
    try:
        day = date.fromisoformat(raw)
        if day.isoformat() == raw:
            return day
    except ValueError:
        pass
    raise WebError(400, f"「{label}」请选择有效日期，格式应为 YYYY-MM-DD。")


def _sycm_number(row, key):
    value = row.get(key) if isinstance(row, dict) else None
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return None
    return value if type(value) is int or (type(value) is float and isfinite(value)) else None


def sycm_overview(values):
    today = date.today()
    start = _report_date(values, "date", "开始日期", today - timedelta(days=6))
    end = _report_date(values, "end_date", "结束日期", today - timedelta(days=1))
    if start > end:
        raise WebError(400, "开始日期应在结束日期当天或更早。")
    include_alarm = _bool(values, "include_alarm", True)
    period = {"start_date": start.isoformat(), "end_date": end.isoformat()}
    with _workspace("sycm-overview") as (root, stem):
        raw = stem.with_suffix(".json")
        _checked("sycm", "home-table", "--date", str(start), "--end-date", str(end), "--raw", "--out", str(raw))
        home = _read_data(raw)
        table = home.get("data") if isinstance(home, dict) else None
        if not isinstance(table, dict):
            raise WebError(502, "生意参谋未返回可读取的经营概览。请回后台查看同一日期范围。")
        rows = [row for day, row in table.items() if str(start) <= day <= str(end)]
        expected_days = (end - start).days + 1
        summary, missing = {}, []
        for code, label in (("payAmt", "支付金额"), ("netPaymentAmount", "净支付金额"),
                            ("uv", "日均访客"), ("rfdSucAmt", "完结退款金额")):
            numbers = [_sycm_number(row, code) for row in rows]
            key = "average_uv" if code == "uv" else code
            if len(numbers) != expected_days or None in numbers:
                summary[key] = None
                missing.append(f"所选日期的{label}数据不全。")
                continue
            total = sum(numbers)
            summary[key] = round(total / expected_days, 2) if code == "uv" else round(total, 2)
        summary["payRate"] = _sycm_number(table.get(str(end)), "payRate")
        if summary["payRate"] is None:
            missing.append("截止日的支付转化率未取得。")

        paths = {"json": raw}
        alarms, alarm_count = None, None
        if include_alarm:
            from ..platforms.sycm.item import ALARM_COUNTS

            alarm = stem.with_name(stem.name + "-alarms.json")
            try:
                _checked("sycm", "problem-alarm", "--raw", "--out", str(alarm))
            except WebError as error:
                missing.append(f"问题预警未取得。{error}")
            else:
                try:
                    raw_alarms = _read_data(alarm)
                except (OSError, ValueError):
                    missing.append("问题预警未返回可读取的数据。")
                else:
                    stats = raw_alarms.get("statistics") if isinstance(raw_alarms, dict) else None
                    counts = stats.get("data") if isinstance(stats, dict) else None
                    alarms = {}
                    for code, label in ALARM_COUNTS:
                        number = _sycm_number(counts, code)
                        alarms[code] = int(number) if number is not None and number >= 0 and int(number) == number else None
                        if alarms[code] is None:
                            missing.append(f"{label}计数未取得。")
                    if None not in alarms.values():
                        alarm_count = sum(alarms.values())
                    paths["alarm_json"] = alarm

        prompt = (f"请用生意参谋数据做全店经营日检或周复盘，区间为 {start} 至 {end}。"
                  "先用 guide 查「日体检」或「周复盘」，优先采用团队分析模板。"
                  f"读取本机经营概览文件「{root / raw.name}」。"
                  + (f"本次还有实时问题预警「{root / paths['alarm_json'].name}」。" if "alarm_json" in paths else "")
                  + "文件打不开时，请让我附上数据。先用一句大白话说经营结论，再列支付、访客、退款与优先复核动作。"
                  "周复盘按分析方法补齐前一周期和商品排行。写明数据缺项，区分完结退款与支付口径，预警按实时快照解读。")
        return {"period": period, "summary": summary, "alarms": alarms, "alarm_count": alarm_count,
                "missing": missing, "downloads": _publish(root, paths), "prompt": prompt}


def sycm_item_report(values):
    item_id = _str(values, "item_id", "宝贝 ID", limit=40)
    search = _str(values, "search", "货号或标题关键词")
    if bool(item_id) == bool(search):
        raise WebError(400, "宝贝 ID 和关键词任选一项填写。")
    if item_id and (not re.fullmatch(r"[0-9]+", item_id) or not int(item_id)):
        raise WebError(400, "请输入纯数字的宝贝 ID。")
    if _private(search):
        raise WebError(400, "关键词含登录字段。请只填写货号或标题关键词。")
    days = values.get("days", 7)
    if type(days) is not int or days not in (7, 15, 30):
        raise WebError(400, "诊断周期请选择前后各 7、15 或 30 天。")
    today = date.today()
    end = _report_date(values, "end", "截止日期", today - timedelta(days=1))
    if end >= today:
        raise WebError(400, "截止日期须早于今天。")

    with _workspace("sycm") as (root, stem):
        item = f"--item-id={item_id}" if item_id else f"--search={search}"
        _checked("sycm", "item-report", item, "--days", str(days), "--end", str(end), "--out", str(stem.parent),
                 cwd=stem.parent, timeout=540)
        files = list(stem.parent.glob("*.data.json"))
        if len(files) != 1:
            raise WebError(502, "未取得单品数据文件。请核对宝贝和日期后重试。")
        source, = files
        data = _read_data(source)
        meta = data.get("meta") if isinstance(data, dict) else None
        found = meta.get("item_id") if isinstance(meta, dict) else None
        if not isinstance(found, str) or not re.fullmatch(r"[0-9]{1,40}", found) or (item_id and item_id != found):
            raise WebError(502, "单品数据中的宝贝 ID 无法确认。请核对宝贝后重试。")
        missing = data.get("errors")
        if not isinstance(missing, list):
            raise WebError(502, "单品数据未包含采集状态。请重新取数。")
        filename = f"{stem.name}-item-{found}-{end}-{days}d.data.json"
        path = source.rename(stem.with_name(filename))
        data_path = str(root / filename)
        prompt = (f"请先用 guide 查「单品诊断报告」的分析方法，优先采用团队模板。读取本机数据文件「{data_path}」"
                  "（打不开时请让我附上文件）。根据数据写同名 .analysis.json，并用生意参谋 item-report 的 --analysis "
                  "生成七页诊断网页和执行跟踪表。需要时用 --data 指定上面的文件。请用大白话说明结论和采集缺项。"
                  "对外分享可加 --mask，打开成品核对后再分享。")
        return {"item_id": found, "filename": filename, "data_path": data_path, "missing_count": len(missing),
                "downloads": _publish(root, {"json": path}), "prompt": prompt}


def brief(values):
    args = _period_args(values)
    days = values.get("trend_days", 7)
    if type(days) is not int or not 1 <= days <= 100:
        raise WebError(400, "趋势天数须在 1 至 100 之间。")
    mask = _bool(values, "mask")
    include_waste = _bool(values, "include_waste")
    with _workspace("万相台战报") as (root, stem):
        raw, html = stem.with_suffix(".json"), stem.with_suffix(".html")
        _checked("alimama", "daily-brief", *args, "--trend-days", str(days), "--out", str(raw))
        data = _read_data(raw)
        render = ["--input", raw.name, "--out", html.name]
        paths = {"html": html, "json": raw}
        if include_waste:
            waste = stem.with_name(stem.name + "-亏损排查.json")
            _checked("alimama", "waste-check", *args, "--out", str(waste))
            _read_data(waste)
            render.extend(["--input", waste.name])
            paths["waste_json"] = waste
        if mask:
            render.append("--mask")
        _checked("alimama", "report-html", *render, cwd=stem.parent, timeout=120)
        links = _publish(root, paths)
        prompt = (f"请解读本机文件「{root / html.name}」（若无法打开，请让我附上这份战报）。"
                  "先给一句经营结论，再说明花费、归因成交、投产和趋势，列出三项优先复核动作。"
                  "标注日期、归因窗口、可能回填的成交和数据缺项。"
                  + ("这是一份脱敏战报，请使用趋势和比率，保留匿名名称，不推算真实金额。" if mask else ""))
        return {"preview_url": links["html"], "downloads": links, "kpis": data["kpis"], "period": data["period"],
                "warning_count": len(data["warnings"]), "masked": mask, "prompt": prompt}


def waste(values):
    args = _period_args(values)
    with _workspace("万相台亏损排查") as (root, stem):
        paths = _tables(stem)
        _checked("alimama", "waste-check", *args, *_output_args(paths))
        data = _read_data(paths["json"])
        keys = ("low_roi_campaigns", "zero_conversion_keywords", "zombie_units")
        groups = {key: {"count": len(data[key]), "rows": data[key][:10], "complete": data["coverage"][key]} for key in keys}
        return {"groups": groups, "period": data["period"], "actions": data["actions"], "warning_count": len(data["warnings"]),
                "downloads": _publish(root, paths)}


def item_check(values):
    item = _str(values, "item", "宝贝 ID", limit=40)
    if not re.fullmatch(r"[0-9]+", item) or not int(item):
        raise WebError(400, "请输入纯数字的宝贝 ID。")
    args = _period_args(values)
    with _workspace("万相台单品") as (root, stem):
        path = stem.with_suffix(".json")
        _checked("alimama", "item-check", *args, "--item", item, "--out", str(path))
        data = _read_data(path)
        return {"itemId": data["itemId"], "period": data["period"], "units": data["units"], "metrics": data["metrics"],
                "warning_count": len(data["warnings"]), "downloads": _publish(root, {"json": path})}


def list_recipes():
    return {"recipes": [{"name": name, "note": recipe.get("note") or ""} for name, recipe in sorted(recipes.list_recipes().items())]}


def _check_dmp(method, url, body):
    validate_request(method, url)
    parts = parse_qsl(urlsplit(url).query, keep_blank_values=True)
    if any(PRIVATE_FIELD.fullmatch(key) or _private(value) for key, value in parts) or _private(body):
        raise WebError(400, "这条请求的查询条件含登录字段。请重新复制报表的取数请求。")


def _dmp_preview(path, key):
    rows = rows_from(_read_data(path), key)
    return {"rows": [flatten(row) for row in rows[:20]], "row_count": len(rows)}


def from_curl(values):
    text = _str(values, "curl", "Chrome 复制的请求", limit=MAX_BODY).lstrip("\ufeff")
    key = _str(values, "rows", "表格明细位置") or None
    save_name = _str(values, "save_name", "模板名称", limit=100)
    if save_name in (".", ".."):
        raise WebError(400, "请为模板取个容易识别的名称。")
    note = _str(values, "note", "模板说明", limit=500)
    try:
        method, url, headers, body = parse_curl(text)
        _check_dmp(method, url, body)
    except WriteBlocked:
        raise WebError(400, "只支持达摩盘和达摩盘广告网关的只读请求。请确认复制的是查看报表的请求。") from None
    except (ValueError, TypeError, OverflowError):
        raise WebError(400, "没有认出这条请求。请在 Chrome 里选「复制为 cURL (bash)」后完整粘贴。") from None
    with _workspace("达摩盘取数") as (root, stem):
        paths = _tables(stem)
        args = [f"--rows={key}"] if key else []
        _checked("dmp", "from-curl", *args, *_output_args(paths), text=text)
        result = _dmp_preview(paths["json"], key)
        if save_name:
            recipes.save(save_name, method, url, headers, body, key, note)
        return {**result, "downloads": _publish(root, paths), "saved_name": save_name or None}


def run_recipe(name, values):
    try:
        recipe = recipes.get_recipe(name)
    except ValueError:
        raise WebError(404, "找不到这份达摩盘模板，请刷新列表后再选。") from None
    params = values.get("params", [])
    if (not isinstance(params, list) or len(params) > 50 or
            any(not isinstance(param, str) or len(param) > 1000 or "\0" in param for param in params)):
        raise WebError(400, "每行填写一个报表参数，例如 startDate=2026-12-01。")
    try:
        path, body = recipes.apply_params(recipe["path"], recipe.get("body"), params)
        _check_dmp(recipe["method"], path, body)
    except (ValueError, KeyError, TbError):
        raise WebError(400, "无法使用这份模板或日期条件。请核对参数名和填写格式，必要时重新复制报表请求。") from None
    with _workspace("达摩盘复跑") as (root, stem):
        paths = _tables(stem)
        options = [f"--param={param}" for param in params]
        _checked("dmp", "recipe", "run", *_output_args(paths), *options, "--", name)
        return {**_dmp_preview(paths["json"], recipe.get("rows")), "downloads": _publish(root, paths)}


def delete_recipe(name):
    try:
        recipes.delete_recipe(name)
    except ValueError:
        raise WebError(404, "找不到这份达摩盘模板，请刷新列表。") from None
    return {"deleted": True}


def logs():
    return {"runs": [{key: row[key] for key in ("t", "argv", "code", "requests")}
                     for row in reversed(runlog.runs(runlog.web_rows())[-20:])]}


def export_logs(_values):
    desktop = runlog._desktop()
    if desktop == Path.cwd():
        desktop = Path.home() / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=desktop, prefix=".shopdata-") as folder:
        result = _run("log", "export", "--out", folder, timeout=120)
        paths = list(Path(folder).glob("*.zip"))
        if result.returncode or len(paths) != 1:
            raise WebError(502, "排障日志没有导出。请确认桌面可以保存文件，稍后再试。")
        path = paths[0]
        target = desktop / f"{path.stem}-{secrets.token_hex(4)}.zip"
        path.replace(target)
    return {"path": str(target.resolve())}


GET = {"/api/status": status, "/api/prompts": lambda: {"prompts": PROMPTS}, "/api/dmp/recipes": list_recipes,
       "/api/guides": list_guides, "/api/logs": logs}
POST = {"/api/doctor": doctor, "/api/mcp/install": install_mcp, "/api/alimama/brief": brief, "/api/alimama/waste": waste,
        "/api/alimama/item-check": item_check, "/api/dmp/from-curl": from_curl, "/api/guides": save_guide,
        "/api/sycm/overview": sycm_overview, "/api/sycm/item-report": sycm_item_report,
        "/api/logs/export": export_logs}


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *_args):
        pass  # URL、请求头和粘贴内容均不写访问日志。

    def parse_request(self):
        if not super().parse_request():
            return False
        if self.request_version == "HTTP/0.9":
            self.request_version = "HTTP/1.0"
        port = self.server.server_port
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0].lower() not in ("127.0.0.1", f"127.0.0.1:{port}", "localhost", f"localhost:{port}"):
            self._json(403, {"error": "请使用启动窗口显示的本机地址打开运营助手。"})
            return False
        path = self.path.partition("?")[0]
        if self.command in ("POST", "PUT", "DELETE") and path.startswith("/api/"):
            tokens = self.headers.get_all("X-Local-Token", [])
            if len(tokens) != 1 or not hmac.compare_digest(tokens[0].encode("utf-8"), self.server.token.encode("ascii")):
                self._json(403, {"error": "网页连接已失效。请刷新运营助手后再操作。"})
                return False
        return True

    def send_error(self, code, message=None, explain=None):
        self._json(code, {"error": "暂时无法处理这个请求，请刷新页面再试。"})

    def _headers(self, code, kind, size, *, csp=None, download=None):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if csp:
            self.send_header("Content-Security-Policy", csp)
        if download:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(download))
        self.end_headers()

    def _send(self, code, kind, data, **kwargs):
        self._headers(code, kind, len(data), **kwargs)
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, code, data):
        self._send(code, REPORT_TYPES[".json"], json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"))

    def _body(self):
        sizes = self.headers.get_all("Content-Length", [])
        if self.headers.get("Transfer-Encoding") or len(sizes) > 1 or (sizes and not re.fullmatch(r"[0-9]{1,10}", sizes[0])):
            raise WebError(400, "提交的数据格式无法读取，请刷新后再试。")
        size = int(sizes[0]) if sizes else 0
        if not size:
            return {}
        if size > MAX_BODY:
            raise WebError(413, "一次提交的内容太长，请缩短后再试。")
        if self.headers.get_content_type() != "application/json":
            raise WebError(415, "请从运营助手网页提交内容。")
        try:
            data = json.loads(self.rfile.read(size).decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError):
            raise WebError(400, "提交的数据格式无法读取，请刷新后再试。") from None
        if not isinstance(data, dict):
            raise WebError(400, "提交的数据格式无法读取，请刷新后再试。")
        return data

    def _report(self, name):
        path = _safe_file(_reports_dir(), name, REPORT_TYPES)
        if not path.is_file():
            raise WebError(404, "找不到这份报表，请重新生成。")
        html = path.suffix == ".html"
        with path.open("rb") as source:
            self._headers(200, REPORT_TYPES[path.suffix], os.fstat(source.fileno()).st_size,
                          csp=REPORT_CSP if html else None, download=None if html else name)
            shutil.copyfileobj(source, self.wfile)

    def _dispatch(self):
        path, _, query = self.path.partition("?")
        if self.command == "GET":
            if path == "/":
                token = self.server.token
                html = INDEX.read_text(encoding="utf-8").replace("__LOCAL_TOKEN_VALUE__", token).encode("utf-8")
                csp = (f"default-src 'none'; script-src 'nonce-{token}'; style-src 'unsafe-inline'; connect-src 'self'; "
                       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
                self._send(200, REPORT_TYPES[".html"], html, csp=csp)
                return
            if path.startswith("/reports/"):
                return self._report(unquote(path.removeprefix("/reports/"), errors="strict"))
            if path in GET:
                return self._json(200, GET[path]())
            if path.startswith("/api/guides/"):
                name = unquote(path.removeprefix("/api/guides/"), errors="strict")
                builtin = ("source", "builtin") in parse_qsl(query)
                return self._json(200, read_guide(name, builtin))
        if self.command == "POST" and path in POST:
            return self._json(200, POST[path](self._body()))
        match = re.fullmatch(r"/api/dmp/recipes/([^/]+)(/run)?", path)
        if match:
            name = unquote(match[1], errors="strict")
            if self.command == "POST" and match[2]:
                return self._json(200, run_recipe(name, self._body()))
            if self.command == "DELETE" and not match[2]:
                return self._json(200, delete_recipe(name))
        raise WebError(404, "找不到这个页面或功能，请返回运营助手首页。")

    def _handle(self):
        try:
            self._dispatch()
        except (BrokenPipeError, ConnectionResetError):
            return
        except WebError as exc:
            self._json(exc.status, {"error": str(exc)})
        except UnicodeError:
            self._json(400, {"error": "文件名或文字无法读取，请检查后再试。"})
        except TimeoutError:
            self._json(408, {"error": "等待页面提交超时，请刷新后再试。"})
        except Exception:
            self._json(500, {"error": "这次操作未完成。请检查本机文件权限，或到「团队模板与排障」导出日志。"})

    do_GET = do_POST = do_PUT = do_DELETE = _handle


class WebServer(ThreadingHTTPServer):
    def __init__(self, port=0):
        self.token = secrets.token_urlsafe(24)
        super().__init__(("127.0.0.1", port), Handler)

    def handle_error(self, request, client_address):
        print("本机网页连接已中断，请刷新运营助手。", file=sys.stderr)


def _stop(_signum, _frame):
    raise KeyboardInterrupt


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tb web", description="打开只在本机运行的运营助手。")
    parser.add_argument("--port", type=int, default=0, help="本机端口，默认 0（自动选择空闲端口）")
    parser.add_argument("--no-open", action="store_true", help="只显示网址，不自动打开浏览器")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("端口应在 0 至 65535 之间。")
    try:
        server = WebServer(args.port)
    except OSError:
        print("无法启动运营助手。请关闭占用此端口的程序，或使用自动端口再试。", file=sys.stderr)
        return 1
    previous = signal.signal(signal.SIGTERM, _stop)
    try:
        with server:
            url = f"http://127.0.0.1:{server.server_port}/"
            print(f"运营助手已启动，访问 {url}。关闭此窗口可停止。", flush=True)
            print(f"TB_WEB_URL={url}", flush=True)
            if not args.no_open and not webbrowser.open(url):
                print("请将上方网址复制到浏览器打开。", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        print("运营助手已关闭。", flush=True)
    finally:
        signal.signal(signal.SIGTERM, previous)
    return 0
