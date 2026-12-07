"""保存与复用本机达摩盘查询模板。"""
from __future__ import annotations

import copy
import json
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qsl, urlencode

from ...core.bridge import BridgeLock
from ...core.paths import machine_root
from .platform import safe_headers, validate_request


def _file():
    return machine_root() / "dmp-recipes.json"


def list_recipes() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or any(not isinstance(recipe, dict) for recipe in data.values()):
        raise ValueError("本机达摩盘模板文件格式有误，请检查 dmp-recipes.json。")
    return data


def _change(name: str, recipe: dict | None) -> None:
    path = _file()
    lock = BridgeLock(path.with_suffix(".lock"), label="达摩盘模板文件")
    lock.acquire()
    try:
        all_recipes = list_recipes()
        if recipe is None:
            if name not in all_recipes:
                raise ValueError(f"找不到模板「{name}」。")
            del all_recipes[name]
        else:
            all_recipes[name] = recipe
        with NamedTemporaryFile(dir=path.parent, encoding="utf-8", mode="w", delete=False) as file:
            temp = Path(file.name)
            try:
                json.dump(all_recipes, file, ensure_ascii=False, indent=2)
                file.write("\n")
                file.close()
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
    finally:
        lock.release()


def save(name, method, path, headers=None, body=None, rows=None, note="") -> None:
    if not name.strip():
        raise ValueError("模板名不能为空。")
    validate_request(method, path)
    _change(name, dict(method=method, path=path, headers=safe_headers(headers or {}), body=body, rows=rows, note=note))


def get_recipe(name: str) -> dict:
    try:
        return list_recipes()[name]
    except KeyError:
        raise ValueError(f"找不到模板「{name}」。") from None


def delete_recipe(name: str) -> None:
    _change(name, None)


def _replace(container, parts: list[str], value) -> bool:
    for i, key in enumerate(parts):
        if isinstance(container, list) and key.isascii() and key.isdecimal() and int(key) < len(container):
            key = int(key)
        elif not isinstance(container, dict) or key not in container:
            return False
        if i == len(parts) - 1:
            container[key] = value
            return True
        container = container[key]
    return False


def apply_params(path, body, params):
    if not params:
        return path, body
    bare, _, query = path.partition("?")
    pairs = parse_qsl(query, keep_blank_values=True)
    body = copy.deepcopy(body)
    query_changed = False
    for param in params:
        key, sep, text = param.partition("=")
        if not sep or not key or any(not part for part in key.split(".")):
            raise ValueError(f"参数须为 key=val 或 a.b=val：{param}")
        try:
            value = json.loads(text)
        except ValueError:
            value = text
        if isinstance(value, (dict, list)) or (isinstance(value, float) and not isfinite(value)):
            value = text
        has_query = key in dict(pairs)
        if has_query:
            pairs = [(k, text if k == key else v) for k, v in pairs]
            query_changed = True
        if not _replace(body, key.split("."), value) and not has_query:
            raise ValueError(f"模板的查询参数和 JSON 正文里找不到「{key}」。")
    if query_changed:
        path = bare + "?" + urlencode(pairs)
    return path, body
