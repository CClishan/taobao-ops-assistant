"""报表文件输出。CSV 与 Excel 使用相同的列顺序和表头。"""
from __future__ import annotations

import csv
import json
import sys
import unicodedata
from pathlib import Path
from typing import Any


def rows_from(data: Any, key: str | None) -> list[dict]:
    if key:
        try:
            for part in key.split("."):
                data = data[int(part)] if isinstance(data, list) and part.isdecimal() else data[part]
        except (KeyError, IndexError, TypeError):
            raise ValueError(f"找不到列表路径 {key}，请检查 --rows。") from None
    else:
        queue = [data]
        for node in queue:
            if isinstance(node, list) and (not node or isinstance(node[0], dict)):
                data = node
                break
            if isinstance(node, dict):
                queue.extend(node.values())
    if not isinstance(data, list):
        raise ValueError("找不到列表，请用 --rows 指定路径，例如 data.list。")
    return [r if isinstance(r, dict) else {"value": r} for r in data]


def flatten(obj: dict, prefix: str = "") -> dict:
    row = {}
    for key, value in obj.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            row.update(flatten(value, name + "."))
        else:
            row[name] = json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value
    return row


def add_table_options(parser) -> None:
    parser.add_argument("--csv", help="导出 CSV（UTF-8 BOM）；用 - 表示标准输出")
    parser.add_argument("--xlsx", help="导出 Excel 文件")
    parser.add_argument("--rows", help="明细列表路径，例如 data.list")


def write_json(path: str, data: Any) -> None:
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已写入 {path}", file=sys.stderr)


def write_tables(rows, args, label=str, columns=()) -> None:
    rows = [flatten(row) for row in rows]
    keys = list(dict.fromkeys(k for row in rows for k in row)) or list(columns)
    names = [label(k) for k in keys]
    headers = [f"{name}（{key}）" if names.count(name) > 1 else name for key, name in zip(keys, names)]
    values = [[row.get(k) for k in keys] for row in rows]
    if args.csv:
        def write(stream):
            writer = csv.writer(stream)
            # Excel 打开 CSV 时，把以公式字符开头的文本当作数据。
            def safe(value):
                if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                    return "'" + value
                return value
            if keys:
                writer.writerow(map(safe, headers))
                writer.writerows([safe(value) for value in row] for row in values)
        if args.csv == "-":
            sys.stdout.write("\ufeff")
            write(sys.stdout)
        else:
            with open(args.csv, "w", encoding="utf-8-sig", newline="") as stream:
                stream.write("")  # 即使列表无字段也写入 BOM
                write(stream)
    if args.xlsx:
        from openpyxl import Workbook
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter

        book = Workbook()
        sheet = book.active
        if keys:
            for row in [headers, *values]:
                sheet.append(row)
                for cell in sheet[sheet.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
            for cell in sheet[1]:
                cell.font = Font(bold=True)
            for i, column in enumerate(sheet.columns, 1):
                width = max(sum(2 if unicodedata.east_asian_width(c) in "WF" else 1
                                for c in str(cell.value or "")) for cell in column)
                sheet.column_dimensions[get_column_letter(i)].width = min(64, max(10, width + 2))
        book.save(args.xlsx)
