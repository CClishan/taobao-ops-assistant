"""把万相台日检与浪费排查渲染成单文件离线战报。"""
from __future__ import annotations

import json
import secrets
from datetime import date, timedelta
from math import floor, log10
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import operations as ops

KPI_FIELDS = (
    ("charge", "总花费", "money"), ("alipayInshopAmt", "归因成交额", "money"),
    ("roi", "综合投产比", "number"), ("ctr", "点击率", "percent"),
    ("cvr", "转化率", "percent"), ("balance", "实时账户余额", "money"),
)
BUY_FIELDS = (("top_campaigns", "高成交计划"), ("bottom_campaigns", "低投产计划"))


def _read(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} 的 JSON 无法读取（第 {exc.lineno} 行）。") from None
    if not isinstance(data, dict):
        raise ValueError(f"{path} 应保存一个 JSON 对象。")
    return data


def _inputs(files):
    reports = {}
    for path in (part.strip() for value in files for part in value.split(",")):
        if not path:
            raise ValueError("--input 需要有效的 JSON 文件路径。")
        data = _read(path)
        kind = data.get("kind")
        if kind is None:
            if "kpis" in data:
                kind = "daily-brief"
            elif any(key in data for key in ops.CATEGORY_LABELS):
                kind = "waste-check"
        if kind not in ("daily-brief", "waste-check"):
            raise ValueError(f"{path} 需要使用 daily-brief 或 waste-check 导出的 JSON。")
        if kind in reports:
            raise ValueError(f"传入了两份 {kind}，请选择要展示的那一份。")
        reports[kind] = data
    return reports


def _object(data, key):
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"战报的 {key} 须为 JSON 对象。")
    return value


def _rows(data, key):
    value = data.get(key, [])
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError(f"战报的 {key} 须为对象列表。")
    return value


def _period(data):
    if not data:
        return None
    p = _object(data, "period")
    return {"start_date": _report_date(p.get("start_date")), "end_date": _report_date(p.get("end_date")),
            "window": p.get("window") if p.get("window") in (1, 7, 15) else None}


def _report_date(value):
    if not isinstance(value, str):
        return ""
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return ""


def _format(value, fmt):
    return "—" if value is None else fmt.format(value)


def _money(value, factor):
    amount = ops.number(value)
    if amount is None or factor is None:
        return amount
    scaled = amount * factor
    return round(scaled, 1 - floor(log10(abs(scaled)))) if scaled else 0.0


def _chart(trend):
    # 相同的横坐标对应同一天，花费用左轴，ROI 用右轴。缺失值在折线中留空。
    count = len(trend)
    charges = [point["charge"] for point in trend if point["charge"] is not None]
    rois = [point["roi"] for point in trend if point["roi"] is not None]
    if not charges and not rois:
        return None
    max_charge = max([1, *charges])
    max_roi = max([1, *rois])
    span = 668 / count
    segments, points = [], []
    for index, point in enumerate(trend):
        x = round(46 + (index + 0.5) * span, 2)
        height = round(142 * max(point["charge"] or 0, 0) / max_charge, 2)
        y = round(166 - 142 * max(point["roi"] or 0, 0) / max_roi, 2)
        points.append({**point, "x": x, "height": height, "y": y, "tick": index % max(1, (count + 5) // 6) == 0 or index == count - 1})
        if point["roi"] is not None:
            if index == 0 or trend[index - 1]["roi"] is None:
                segments.append([])
            segments[-1].append(f"{x},{y}")
    return {"points": points, "segments": [" ".join(segment) for segment in segments],
            "bar_width": round(min(42, 0.6 * span), 2), "max_charge": max_charge, "max_roi": max_roi}


def _analysis(data):
    summary = data.get("summary", data.get("conclusion", ""))
    if not isinstance(summary, str):
        raise ValueError("诊断结论 summary 须为文字。")
    result = {"summary": summary}
    for key in ("findings", "actions"):
        values = data.get(key, [])
        if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
            raise ValueError(f"Agent 诊断的 {key} 须为文字列表。")
        result[key] = values
    if not any(result.values()):
        raise ValueError("Agent 诊断文件至少需要 summary、findings 或 actions 中的一项。")
    return result


def render(reports, analysis=None, mask=False):
    brief = reports.get("daily-brief", {})
    waste = reports.get("waste-check", {})
    factor = (310 + secrets.randbelow(340)) / 1000 if mask else None
    aliases = {}

    def label(kind, value, identifier=None):
        if not value and not identifier:
            return ""
        if mask:
            key = kind, str(identifier or value)
            if key not in aliases:
                aliases[key] = f"{kind} {1 + sum(k[0] == kind for k in aliases):02d}"
            return aliases[key]
        return str(value or "")

    def funds(value):
        return _format(_money(value, factor), "约 {:,.2f}" if mask else "¥{:,.2f}")

    raw_kpis = _object(brief, "kpis")
    kpis = []
    for key, title, style in KPI_FIELDS:
        value = raw_kpis.get(key)
        shown = funds(value) if style == "money" else _format(ops.number(value), "{:.2%}" if style == "percent" else "{:.2f}")
        kpis.append((title, shown))
    scenes = []
    scene_labels = set(ops.api.CHARGE_SCENE_FIELDS.values())
    promo_labels = {label for _, label in ops.api.PROMO_BIZ_CODES.values()}
    for scene in _rows(brief, "scenes"):
        name = str(scene.get("name") or "推广场景")
        if mask and name not in scene_labels:
            name = label("推广场景", name)
        charge = ops.number(scene.get("charge"))
        share = ops.number(scene.get("share"))
        scenes.append({"name": name, "charge": funds(charge), "share": share,
                       "width": round(100 * min(max(share or 0, 0), 1), 2)})
    trend = [{"date": day, "charge": _money(row.get("charge"), factor), "roi": ops.number(row.get("roi")),
              "partial": bool(row.get("partial"))}
             for row in _rows(brief, "trend") if (day := _report_date(row.get("date")))]
    chart = _chart(sorted(trend, key=lambda row: row["date"]))
    coverage = _object(waste, "coverage")
    tables = []
    for key, title in (*BUY_FIELDS, *ops.CATEGORY_LABELS.items()):
        data = brief if key in dict(BUY_FIELDS) else waste
        table = {"key": key, "title": title, "rows": [], "present": key in data, "complete": coverage.get(key, True)}
        for row in _rows(data, key):
            keyword = key == "zero_conversion_keywords"
            unit = key == "zombie_units"
            kind = "关键词" if keyword else "计划"
            identifier = row.get("keywordId" if keyword else "campaignId")
            name = row.get("campaignName" if unit else "name")
            detail = ""
            if unit:
                item = label("商品", row.get("title"), row.get("itemId")) or "商品标题为空"
                unit_label = label("单元", row.get("adgroupId"))
                scene = row.get("scene")
                if mask and scene not in promo_labels:
                    scene = label("推广场景", scene)
                item_id = str(row.get("itemId")) if row.get("itemId") and not mask else ""
                detail = " · ".join(str(v) for v in (scene, item, item_id, unit_label) if v)
            elif not mask:
                detail = " · ".join(str(v) for v in (identifier, row.get("campaignName") if keyword else "") if v)
            table["rows"].append({"name": label(kind, name, identifier) or "名称未返回", "detail": detail,
                                  "charge": _money(row.get("charge"), factor), "charge_label": funds(row.get("charge")),
                                  "sales": _money(row.get("alipayInshopAmt"), factor), "sales_label": funds(row.get("alipayInshopAmt")),
                                  "roi": ops.number(row.get("roi"))})
        tables.append(table)
    findings, actions = [], []
    for key, title in ops.CATEGORY_LABELS.items():
        rows = _rows(waste, key)
        if rows:
            findings.append(f"发现 {len(rows)} 条{title}，按下方动作复核。")
            actions.append(ops.ACTIONS[key])
        elif key in waste and coverage.get(key, True):
            findings.append(f"已取得的数据中未发现{title}。")
    if not all(coverage.values()):
        findings.append("浪费排查有缺项，待补齐后再判断整体情况。")
    if not findings:
        findings.append("当前输入尚未提供完整的浪费排查结果。")
    diagnostics = analysis if analysis and not mask else {"summary": "", "findings": findings, "actions": actions}
    warnings = []
    for name, report in (("运营日检", brief), ("浪费排查", waste)):
        issues = _rows(report, "warnings")
        if mask and issues:
            warnings.append(f"{name}有 {len(issues)} 条缺项或口径提示，具体内容已隐藏。")
        elif issues:
            warnings.extend(f"{issue.get('source', name)}：{issue.get('message', '数据不完整')}" for issue in issues)
    shop = brief.get("shop_name") or waste.get("shop_name") or brief.get("shopName") or waste.get("shopName")
    daily_period, waste_period = _period(brief), _period(waste)
    windows = sorted({p["window"] for p in (daily_period, waste_period) if p and p["window"]})
    environment = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=select_autoescape())
    return environment.get_template("report_template.html").render(
        shop=label("店铺", shop), masked=mask, masked_analysis=bool(mask and analysis), has_analysis=bool(analysis and not mask),
        daily_period=daily_period, waste_period=waste_period, windows=windows, kpis=kpis, scenes=scenes, chart=chart,
        tables=tables, warnings=warnings, diagnostics=diagnostics, natural_note=ops.NATURAL_NOTE, window_note=ops.WINDOW_NOTE,
    )


def cmd_html(args):
    analysis = _analysis(_read(args.analysis)) if args.analysis else None
    if args.input:
        reports = _inputs(args.input)
    else:
        yesterday = date.today() - timedelta(days=1)
        day = yesterday.isoformat()
        reports = {"daily-brief": ops.daily_brief({"start_date": day, "end_date": day, "window": 15}),
                   "waste-check": ops.waste_check({"start_date": (yesterday - timedelta(days=6)).isoformat(),
                                                   "end_date": day, "window": 15})}
    html = render(reports, analysis, args.mask)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"已生成离线 HTML 战报：{out.resolve()}")


def register(subparsers):
    parser = subparsers.add_parser("report-html", help="生成含趋势、排查榜单和诊断的离线 HTML 战报")
    parser.set_defaults(func=cmd_html)
    parser.add_argument("--input", action="append", help="日检或浪费排查 JSON，可重复或逗号分隔；省略时实时运行两项分析")
    parser.add_argument("--analysis", help="Agent 诊断 JSON（summary、findings、actions）")
    parser.add_argument("--out", required=True, help="输出 HTML 文件路径")
    parser.add_argument("--mask", action="store_true", help="匿名化标识和金额，保留趋势与比率，隐藏自由文本诊断")
