"""用现有万相台只读报表做运营日检、浪费排查与单品检查。"""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from math import isfinite
from typing import Any

from ...core.errors import ApiFailed, EmptyResult, TbError
from ...core.export import add_table_options, rows_from, write_json, write_tables
from . import cli as api

NATURAL_NOTE = "自然流量通常延迟到 T-2，最近两天缺失或为零时，等补齐再判断。"
WINDOW_NOTE = "单日的归因成交可能继续回填。比较日期时用同一归因窗口，优先看近 7 天及已成熟日期。"
ACTIONS = {
    "low_roi_campaigns": "先核对高花费计划的归因成熟度和保本投产比，再在网页逐个检查预算、出价与素材。",
    "zero_conversion_keywords": "先看关键词的实际搜索词和商品相关性。确认归因已成熟后，再决定是否在网页调低出价或停投。",
    "zombie_units": "在网页确认商品已下架或删除。仍开着的单元优先人工关闭，保留正常在售商品。",
}
CATEGORY_LABELS = {
    "low_roi_campaigns": "高花费低投产计划",
    "zero_conversion_keywords": "高花费零转化关键词",
    "zombie_units": "疑似僵尸单元",
}


def number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        value = float(value)
    except (ValueError, OverflowError):
        return None
    return value if isfinite(value) else None


def _ratio(numerator, denominator):
    return numerator / denominator if numerator is not None and denominator else None


def _date(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("日期须使用 YYYY-MM-DD。") from None
    if parsed.isoformat() != value:
        raise ValueError("日期须使用 YYYY-MM-DD。")
    return parsed


def period(args, days):
    end = _date(args.end_date) if args.end_date else date.today() - timedelta(days=1)
    start = _date(args.date) if args.date else end - timedelta(days=days - 1)
    if start > end:
        raise ValueError("开始日期须早于或等于结束日期。")
    return {"start_date": start.isoformat(), "end_date": end.isoformat(), "window": args.window}


def _data(response):
    if not isinstance(response, dict) or "data" not in response:
        raise ValueError("平台响应缺少数据区。")
    if response["data"] is None:
        return {}
    if not isinstance(response["data"], dict):
        raise ValueError("平台的数据格式暂无法识别。")
    return response["data"]


def _rows(data):
    rows = data.get("list")
    if rows is None and not number(data.get("count")):
        return []
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("平台返回的明细列表不完整。")
    return rows


def _total(data):
    total = data.get("totalData")
    if isinstance(total, list):
        total = total[0] if total else None
    return total if isinstance(total, dict) else {}


def _collect(warnings, label, fetch):
    try:
        return fetch()
    except (ApiFailed, EmptyResult, ValueError, TimeoutError) as exc:
        warnings.append({"source": label, "message": str(exc).splitlines()[0]})
    except TbError as exc:
        # 会话、换号、店铺和风控错误必须立即结束，避免继续取数或混店。
        if type(exc) is not TbError or exc.stage not in {"发送请求", "浏览器插件"}:
            raise
        warnings.append({"source": label, "message": "连接失败或超时，可以稍后补查。"})
    return None


def _report(scope, range_, *, item=None, min_charge=None):
    rows, total, previous = [], {}, None
    limit = 100
    for page in range(1, 10001):
        data = _data(api.fetch_report(rpt_type=scope, dimension=api.REPORT_TYPES[scope]["list_domain"],
                                      start_date=range_["start_date"], end_date=range_["end_date"],
                                      effect_window=range_["window"], offset=len(rows), page_size=limit,
                                      item_search=item))
        batch = _rows(data)
        if page == 1:
            total = _total(data)
        if not batch:
            if (number(data.get("count")) or 0) > len(rows):
                raise ValueError("报表明细分页提前结束，请缩短日期后补查。")
            return rows, total
        if batch == previous:
            raise ValueError("平台返回了重复分页，请缩短日期后补查。")
        rows.extend(batch)
        previous = batch
        count = number(data.get("count"))
        if (count is not None and len(rows) >= count) or (count is None and len(batch) < limit):
            return rows, total
        if min_charge is not None:
            charges = [number(row.get("charge")) for row in batch]
            if None not in charges and charges == sorted(charges, reverse=True) and charges[-1] < min_charge:
                return rows, total
    raise ValueError("报表超过分页上限，请缩短日期后补查。")


def _metric_row(row):
    result = {field: number(row.get(field)) for field in api.REPORT_METRICS}
    calculations = {"roi": ("alipayInshopAmt", "charge"), "ctr": ("click", "adPv"),
                    "cvr": ("alipayInshopNum", "click")}
    for field, (numerator, denominator) in calculations.items():
        if result[field] is None:
            result[field] = _ratio(result[numerator], result[denominator])
    return result


def _sum_plan_totals(rows, totals):
    if totals or not rows:
        return totals
    result = {}
    for field in ("charge", "alipayInshopAmt", "adPv", "click", "alipayInshopNum"):
        values = [number(row.get(field)) for row in rows]
        if None not in values:
            result[field] = sum(values)
    return result


def _campaign(row):
    return {"campaignId": row.get("campaignId") or row.get("promotionId"),
            "name": row.get("promotionName") or row.get("campaignName") or row.get("name"),
            **_metric_row(row)}


def _balance():
    payload = api._api_call(api.LIST_PRESETS["account-balance"]["path"], {})
    data = payload.get("data") if isinstance(payload, dict) else None
    if (amount := number(data)) is not None:
        return amount
    if isinstance(data, dict):
        for key in ("realBalance", "availableBalance", "balance", "totalBalance", "accountBalance", "balanceAmount"):
            if (amount := number(data.get(key))) is not None:
                return amount
    raise ValueError("平台没有返回可识别的余额字段，请在万相台余额页核对。")


def _trend(range_, days, warnings):
    end = date.fromisoformat(range_["end_date"])
    start = end - timedelta(days=days - 1)
    per_day = {}
    for code, label in api.PROMO_BIZ_CODES.values():
        def fetch():
            response = api.fetch_scene_daily(code, start.isoformat(), end.isoformat(), effect_window=range_["window"])
            dates = {}
            for row in _rows(_data(response)):
                day = str(row.get("thedate") or row.get("dateStr") or row.get("date") or "")
                if len(day) == 8 and day.isascii() and day.isdecimal():
                    day = f"{day[:4]}-{day[4:6]}-{day[6:]}"
                parsed_day = _date(day)
                if parsed_day < start or parsed_day > end or day in dates:
                    raise ValueError("平台返回了范围外日期或重复日期。")
                dates[day] = row
            return dates
        daily = _collect(warnings, f"{label}分日趋势", fetch)
        if not daily:
            if daily is not None:
                warnings.append({"source": f"{label}分日趋势", "message": "该区间没有返回明细。"})
            continue
        if len(daily) != days:
            warnings.append({"source": f"{label}分日趋势", "message": f"{days - len(daily)} 天没有返回明细。"})
        for day, row in daily.items():
            per_day.setdefault(day, []).append(row)
    points = []
    for i in range(days):
        day = (start + timedelta(days=i)).isoformat()
        rows = per_day.get(day, [])
        paired = [(number(row.get("charge")), number(row.get("alipayInshopAmt"))) for row in rows]
        charges = [c for c, _ in paired if c is not None]
        roi_rows = [(c, a) for c, a in paired if c is not None and a is not None]
        points.append({"date": day, "charge": sum(charges) if charges else None,
                       "roi": _ratio(sum(a for _, a in roi_rows), sum(c for c, _ in roi_rows)),
                       "scenes": len(rows), "partial": len(charges) < len(api.PROMO_BIZ_CODES) or len(roi_rows) < len(rows)})
    return points


def daily_brief(range_, trend_days=7):
    if not 1 <= trend_days <= 100:
        raise ValueError("趋势天数须在 1 至 100 之间。")
    warnings = []
    balance = _collect(warnings, "实时账户余额", _balance)
    charge_data = _collect(warnings, "场景花费汇总", lambda: _data(api.fetch_charge_summary(
        start_date=range_["start_date"], end_date=range_["end_date"], effect_window=range_["window"])))
    charge_data = charge_data or {}
    scenes = [{"name": label, "charge": number(charge_data.get(key))} for key, label in api.CHARGE_SCENE_FIELDS.items()]
    if not any(scene["charge"] is not None for scene in scenes) and not any(w["source"] == "场景花费汇总" for w in warnings):
        warnings.append({"source": "场景花费汇总", "message": "该区间没有返回场景花费明细。"})
    trend = _trend(range_, trend_days, warnings)
    plans = _collect(warnings, "计划报表", lambda: _report("campaign", range_))
    plan_rows, totals = plans if plans is not None else ([], {})
    if plans is not None and not plan_rows:
        warnings.append({"source": "计划报表", "message": "该区间没有返回计划明细。"})
    kpis = _metric_row(_sum_plan_totals(plan_rows, totals))
    reported_charge = number(charge_data.get("totalCharge"))
    if kpis["charge"] is None:
        kpis["charge"] = reported_charge
        kpis["roi"] = _ratio(kpis["alipayInshopAmt"], reported_charge)
    elif reported_charge is not None and abs(kpis["charge"] - reported_charge) > 0.01:
        warnings.append({"source": "花费口径", "message": "场景汇总与计划合计不同，核心指标使用计划合计，场景占比使用场景汇总。"})
    kpis["balance"] = balance
    if reported_charge is not None and reported_charge > 0:
        for scene in scenes:
            scene["share"] = _ratio(scene["charge"], reported_charge)
    campaigns = [campaign for row in plan_rows if (campaign := _campaign(row))["roi"] is not None]
    paid = [row for row in campaigns if row["charge"] is not None and row["charge"] > 0]
    winners = [row for row in paid if row["roi"] >= 1 and (row["alipayInshopAmt"] or 0) > 0]
    low = [row for row in paid if row["roi"] < 1]
    return {"kind": "daily-brief", "period": range_, "kpis": kpis, "scenes": scenes, "trend": trend,
            "top_campaigns": sorted(winners, key=lambda row: (-row["alipayInshopAmt"], -row["roi"]))[:5],
            "bottom_campaigns": sorted(low, key=lambda row: (row["roi"], -row["charge"]))[:5],
            "warnings": warnings}


def _zero(row):
    values = [number(row.get(key)) for key in ("alipayInshopNum", "alipayInshopAmt")]
    observed = [value for value in values if value is not None]
    return bool(observed) and all(value == 0 for value in observed)


def _unit(row, label):
    unit = api._adgroup_unit(row)
    material = row.get("material") or {}
    unit["title"] = material.get("title") or material.get("itemTitle") or row.get("itemTitle")
    unit["on"] = number(unit["onlineStatus"]) == 1
    unit["scene"] = label
    return unit


def _zombie(unit):
    title = str(unit["title"] or "").strip()
    return unit["on"] and (not title or any(word in title for word in ("已删除", "已下架", "已被删除", "商品下架", "商品不存在")))


def waste_check(range_, min_charge=30.0, max_roi=1.0):
    if any(n is None or n < 0 for n in (number(min_charge), number(max_roi))):
        raise ValueError("花费与投产比门槛须为非负数字。")
    warnings = []
    plans = _collect(warnings, "计划报表", lambda: _report("campaign", range_, min_charge=min_charge))
    words = _collect(warnings, "关键词报表", lambda: _report("bidword", range_, min_charge=min_charge))
    low, zero, zombies = [], [], []
    plan_complete = plans is not None
    word_complete = words is not None
    if plans is not None:
        for entry in plans[0]:
            row = _campaign(entry)
            charge, roi = row["charge"], row["roi"]
            if charge is None or (charge >= min_charge and roi is None):
                plan_complete = False
            elif charge >= min_charge and roi < max_roi:
                low.append(row)
        if not plan_complete:
            warnings.append({"source": "计划报表", "message": "部分计划缺少花费或投产比，未纳入排查。"})
    if words is not None:
        for row in words[0]:
            word = next((row[key] for key in ("originalWord", "word", "bidword", "bidwordPkgName") if row.get(key)), None)
            charge = number(row.get("charge"))
            if word and (charge is None or (charge >= min_charge and all(number(row.get(key)) is None
                         for key in ("alipayInshopNum", "alipayInshopAmt")))):
                word_complete = False
            if word and charge is not None and charge >= min_charge and _zero(row):
                zero.append({"name": word, "campaignName": row.get("campaignName"), "keywordId": row.get("bidwordId"), **_metric_row(row)})
        if not word_complete:
            warnings.append({"source": "关键词报表", "message": "部分关键词缺少花费或成交数据，未纳入排查。"})
    unit_scenes = 0
    for code, label in api.PROMO_BIZ_CODES.values():
        rows = _collect(warnings, f"{label}单元", lambda: api.fetch_all_adgroups(code, status_list=["start"]))
        if rows is not None:
            unit_scenes += 1
            zombies.extend(unit for row in rows if _zombie(unit := _unit(row, label)))
    groups = {"low_roi_campaigns": sorted(low, key=lambda row: -row["charge"]),
              "zero_conversion_keywords": sorted(zero, key=lambda row: -row["charge"]), "zombie_units": zombies}
    coverage = {"low_roi_campaigns": plan_complete, "zero_conversion_keywords": word_complete,
                "zombie_units": unit_scenes == len(api.PROMO_BIZ_CODES)}
    actions = [ACTIONS[key] for key in groups if groups[key]]
    return {"kind": "waste-check", "period": range_, "thresholds": {"min_charge": min_charge, "max_roi": max_roi},
            **groups, "coverage": coverage, "warnings": warnings, "actions": actions}


def item_check(item, range_):
    warnings, units = [], []
    for code, label in api.PROMO_BIZ_CODES.values():
        rows = _collect(warnings, f"{label}单元", lambda: api.fetch_all_adgroups(code, item_id=item))
        if rows is not None:
            units.extend(unit for row in rows if (unit := _unit(row, label))["itemId"] == item)
    report = _collect(warnings, "宝贝历史投放", lambda: _report("item_promotion", range_, item=item))
    rows, totals = report if report is not None else ([], {})
    if any(str(row.get("itemId")) != item for row in rows if row.get("itemId") is not None):
        raise ValueError("商品报表返回了其他宝贝，已停止输出，请核对宝贝 ID。")
    if not totals and len(rows) == 1:
        totals = rows[0]
    if report is not None and (not totals and not rows):
        warnings.append({"source": "宝贝历史投放", "message": "该区间未返回宝贝的推广明细。"})
    return {"kind": "item-check", "itemId": item, "period": range_, "units": units,
            "metrics": _metric_row(totals), "report_rows": rows, "warnings": warnings}


def _show(value, fmt):
    return "未取得" if value is None else fmt.format(value)


def _print_daily(data):
    kpi = data["kpis"]
    print(f"总花费 {_show(kpi['charge'], '¥{:,.2f}')}  ·  归因成交 {_show(kpi['alipayInshopAmt'], '¥{:,.2f}')}"
          f"  ·  投产比 {_show(kpi['roi'], '{:.2f}')}  ·  实时余额 {_show(kpi['balance'], '¥{:,.2f}')}")
    print(f"点击率 {_show(kpi['ctr'], '{:.2%}')}  ·  转化率 {_show(kpi['cvr'], '{:.2%}')}")
    print("推广场景花费")
    for scene in data["scenes"]:
        if scene["charge"] is not None:
            print(f"  {scene['name']} {_show(scene['charge'], '¥{:,.2f}')}  {_show(scene.get('share'), '{:.1%}')}")
    print("分日趋势（花费 / 投产比）")
    for row in data["trend"]:
        flag = "（场景数据不全）" if row["partial"] else ""
        print(f"  {row['date']}  {_show(row['charge'], '¥{:,.2f}')} / {_show(row['roi'], '{:.2f}')} {flag}")
    for label, rows in (("高成交计划", data["top_campaigns"]), ("低投产计划", data["bottom_campaigns"])):
        print(label)
        if not rows:
            print("  当前数据没有可展示的计划")
        for row in rows:
            print(f"  {row['name'] or row['campaignId'] or '未返回计划名'}  "
                  f"归因成交 {_show(row['alipayInshopAmt'], '¥{:,.2f}')}  投产比 {_show(row['roi'], '{:.2f}')}")
    print("投产比是归因成交额除以广告花费，盈利还要看毛利、退款和其他成本。")


def _print_waste(data):
    t = data["thresholds"]
    print(f"花费门槛 ¥{t['min_charge']:.2f}  ·  低投产门槛 {t['max_roi']:.2f}")
    for key, label in CATEGORY_LABELS.items():
        rows = data[key]
        complete = "" if data["coverage"][key] else "（检查不全）"
        print(f"{label} {len(rows)} 条{complete}")
        for row in rows[:5]:
            if key == "zombie_units":
                print(f"  {row['campaignName'] or '未返回计划名'}  单元 {row['adgroupId'] or '未返回编号'}  {row['title'] or '商品标题为空'}")
            else:
                print(f"  {row['name'] or '未返回名称'}  花费 {_show(row['charge'], '¥{:,.2f}')}  投产比 {_show(row['roi'], '{:.2f}')}")
        if len(rows) > 5:
            print("  此处显示前五条，可导出全部明细。")
    for action in data["actions"]:
        print(f"• {action}")


def _print_item(data):
    print(f"宝贝 {data['itemId']}  ·  当前 {len(data['units'])} 个单元，{sum(u['on'] for u in data['units'])} 个开启")
    for unit in data["units"]:
        print(f"  {unit['scene']} / {unit['campaignName'] or '未返回计划名'}  单元 {unit['adgroupId'] or '未返回编号'}  "
              f"{'开' if unit['on'] else '关' if unit['onlineStatus'] is not None else '开关状态未返回'}")
    for key, label, fmt in (("charge", "花费", "¥{:,.2f}"), ("adPv", "展现", "{:,.0f}"), ("click", "点击", "{:,.0f}"),
                            ("cartInshopNum", "加购", "{:,.0f}"), ("alipayInshopNum", "成交笔数", "{:,.0f}"),
                            ("alipayInshopAmt", "成交额", "¥{:,.2f}"), ("roi", "投产比", "{:.2f}")):
        print(f"{label} {_show(data['metrics'][key], fmt)}")


def _output(data, args, summary):
    if args.out:
        write_json(args.out, data)
    if args.raw and not args.out and getattr(args, "csv", None) != "-":
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif not args.out and not args.raw and not (getattr(args, "csv", None) or getattr(args, "xlsx", None)):
        p = data["period"]
        print(f"{p['start_date']} 至 {p['end_date']}  ·  {p['window']} 天归因窗口")
        summary(data)
        for warning in data["warnings"]:
            print(f"⚠ {warning['source']}：{warning['message']}")
        print(f"{NATURAL_NOTE}\n{WINDOW_NOTE}")


def cmd_daily(args):
    _output(daily_brief(period(args, 1), args.trend_days), args, _print_daily)


def cmd_waste(args):
    data = waste_check(period(args, 7), args.min_charge, args.max_roi)
    if args.csv or args.xlsx:
        rows = (rows_from(data, args.rows) if args.rows else
                [{"category": label, **row} for key, label in CATEGORY_LABELS.items() for row in data[key]])
        names = {"category": "类型", "name": "名称", "campaignName": "计划名", "campaignId": "计划 ID",
                 "adgroupId": "单元 ID", "keywordId": "关键词 ID", "title": "商品标题", "itemId": "宝贝 ID",
                 "scene": "推广场景", "on": "单元开启", "onlineStatus": "投放状态"}
        write_tables(rows, args, lambda key: names.get(key, api.FIELDS_DICT.get(key, {}).get("cn", key)),
                     columns=("category", "name", "charge", "roi"))
    _output(data, args, _print_waste)


def cmd_item(args):
    if not args.item.isascii() or not args.item.isdecimal() or int(args.item) <= 0:
        raise ValueError("宝贝 ID 须为正整数。")
    _output(item_check(str(int(args.item)), period(args, 7)), args, _print_item)


def register(subparsers):
    for name, help_, func, default_days in (
        ("daily-brief", "昨日运营日检与近 7 天趋势", cmd_daily, 1),
        ("waste-check", "排查高花费低投产计划、零转化关键词和僵尸单元", cmd_waste, 7),
        ("item-check", "查看单品当前在投单元和历史投放表现", cmd_item, 7),
    ):
        sub = subparsers.add_parser(name, help=help_)
        sub.set_defaults(func=func)
        sub.add_argument("--date", help=f"开始日期 YYYY-MM-DD（默认取截至结束日的 {default_days} 天）")
        sub.add_argument("--end-date", help="结束日期 YYYY-MM-DD（默认昨天）")
        sub.add_argument("--window", type=int, choices=(1, 7, 15), default=15, help="归因窗口（默认 15 天）")
        sub.add_argument("--out", help="将完整分析保存为 JSON")
        sub.add_argument("--raw", action="store_true", help="输出完整分析 JSON")
        if name == "daily-brief":
            sub.add_argument("--trend-days", type=int, default=7, help="分日趋势天数，1 至 100（默认 7）")
        elif name == "waste-check":
            sub.add_argument("--min-charge", type=float, default=30.0, help="至少花费多少元（默认 30）")
            sub.add_argument("--max-roi", type=float, default=1.0, help="投产比低于多少（默认 1）")
            add_table_options(sub)
        else:
            sub.add_argument("--item", required=True, help="宝贝 ID")
